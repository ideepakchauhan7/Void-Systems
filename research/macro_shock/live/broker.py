"""Upstox brokerage for the macro-shock pipeline.

Three modes (config `live.mode`):

* paper   -- no broker call. Fills at the latest Upstox price (public candles)
             plus slippage, into a local ledger.
* sandbox -- every order, protective stop and cancel is ALSO sent to Upstox's
             sandbox (api-sandbox.upstox.com/v3, token UPSTOX_SANDBOX_ACCESS_TOKEN).
             The sandbox acknowledges but never fills, so fills stay paper; what
             you gain is Upstox's real accept/reject and ack latency.
* live    -- real orders to api-hft.upstox.com/v3 with UPSTOX_ACCESS_TOKEN. Refused
             unless ALL gates pass (see `live_gates`):
               1. config live.mode == "live"
               2. env MACRO_SHOCK_LIVE_CONFIRM == "I_ACCEPT_REAL_ORDERS"
               3. file runtime/macro_shock/LIVE_ENABLED exists
               4. no file runtime/macro_shock/KILL (touch it to stop new orders at once)
             plus pre-trade checks on every order: lots per order, open lots,
             orders per day, one order a second, market hours, and a marketable
             LIMIT price within `price_band_pct` of the last price.

These orders do not pass through the C++ engine's RiskGate; the pre-trade checks
here are this pipeline's own. Tokens are read from the environment and never
logged or written to disk.
"""
from __future__ import annotations

import gzip
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

from macro_shock import TZ

BASES = {"sandbox": "https://api-sandbox.upstox.com/v3", "live": "https://api-hft.upstox.com/v3"}
READ_BASE = "https://api.upstox.com/v2"
TOKENS = {"sandbox": "UPSTOX_SANDBOX_ACCESS_TOKEN", "live": "UPSTOX_ACCESS_TOKEN"}
INSTRUMENTS_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
CONFIRM = "I_ACCEPT_REAL_ORDERS"


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(tz=TZ)


def nifty_contracts(cfg: dict, refresh: bool = False) -> pd.DataFrame:
    """NIFTY index futures and options from Upstox's public instrument master, cached daily."""
    path = cfg["runtime"] / "cache" / f"upstox_nse_{_now():%Y%m%d}.json.gz"
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(urllib.request.urlopen(INSTRUMENTS_URL, timeout=60).read())
    rows = json.loads(gzip.decompress(path.read_bytes()))
    f = pd.DataFrame([r for r in rows if r.get("segment") == "NSE_FO" and r.get("underlying_symbol") == "NIFTY"
                      and r.get("instrument_type") in ("FUT", "CE", "PE")])
    f["expiry"] = pd.to_datetime(f["expiry"], unit="ms", utc=True).dt.tz_convert(TZ)
    f["strike_price"] = pd.to_numeric(f.get("strike_price", 0), errors="coerce").fillna(0.0)
    return f.sort_values("expiry")[["instrument_key", "trading_symbol", "instrument_type", "strike_price", "expiry",
                                    "lot_size", "tick_size"]]


def contract_for(contracts: pd.DataFrame, plan: dict, exit_due: pd.Timestamp) -> pd.Series | None:
    """Futures: the nearest contract expiring after the planned exit. Options: the
    planned strike and type on the first listed expiry on or after the planned one."""
    if plan["kind"] == "future":
        futs = contracts[contracts["instrument_type"] == "FUT"]
        later = futs[futs["expiry"] > exit_due + pd.Timedelta(days=1)]
        return (later if len(later) else futs).iloc[0]
    typ = "CE" if plan["cp"] > 0 else "PE"
    o = contracts[(contracts["instrument_type"] == typ) & (contracts["strike_price"] == plan["strike"])]
    o = o[o["expiry"].dt.tz_localize(None).dt.normalize() >= pd.Timestamp(plan["expiry"]).normalize()]
    return o.iloc[0] if len(o) else None


def last_price(cfg: dict, instrument_key: str) -> float:
    url = cfg["market"]["intraday_url"].format(key=urllib.request.quote(instrument_key, safe=""))
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Mozilla/5.0 macro-shock"})
    candles = json.load(urllib.request.urlopen(req, timeout=20))["data"]["candles"]
    return float(candles[0][4]) if candles else float("nan")   # newest first


def live_gates(cfg: dict) -> list[str]:
    failed = []
    if cfg["live"]["mode"] != "live":
        failed.append("config live.mode is not 'live'")
    if os.environ.get("MACRO_SHOCK_LIVE_CONFIRM") != CONFIRM:
        failed.append(f"env MACRO_SHOCK_LIVE_CONFIRM != {CONFIRM}")
    if not (cfg["runtime"] / "LIVE_ENABLED").exists():
        failed.append("runtime/macro_shock/LIVE_ENABLED missing")
    if (cfg["runtime"] / "KILL").exists():
        failed.append("runtime/macro_shock/KILL present")
    if not os.environ.get(TOKENS["live"]):
        failed.append(f"{TOKENS['live']} not set")
    return failed


class Upstox:
    """Thin REST client. Never logs the token or request headers."""

    def __init__(self, mode: str):
        self.mode = mode
        self.base = BASES[mode]
        self.token = os.environ.get(TOKENS[mode], "")
        if not self.token:
            raise RuntimeError(f"{TOKENS[mode]} is not set")

    def _call(self, method: str, url: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json",
                                              "Content-Type": "application/json"})
        try:
            return json.load(urllib.request.urlopen(req, timeout=10))
        except urllib.error.HTTPError as exc:
            return {"status": "error", "http_status": exc.code, "body": exc.read().decode(errors="replace")[:500]}
        except (urllib.error.URLError, TimeoutError) as exc:
            return {"status": "error", "http_status": None, "body": str(exc)[:200]}

    def place(self, instrument_key: str, qty: int, side: str, product: str, tag: str,
              order_type: str = "LIMIT", price: float = 0.0, trigger: float = 0.0) -> dict:
        body = {"quantity": int(qty), "product": product, "validity": "DAY", "price": round(price, 2), "tag": tag[:20],
                "instrument_token": instrument_key, "order_type": order_type, "transaction_type": side,
                "disclosed_quantity": 0, "trigger_price": round(trigger, 2), "is_amo": False, "slice": True,
                "market_protection": 0}
        return self._call("POST", f"{self.base}/order/place", body)

    def cancel(self, order_id: str) -> dict:
        return self._call("DELETE", f"{self.base}/order/cancel?order_id={order_id}")

    def orders(self) -> dict:
        root = "https://api-sandbox.upstox.com/v2" if self.mode == "sandbox" else READ_BASE
        return self._call("GET", f"{root}/order/retrieve-all")

    def positions(self) -> dict:
        return self._call("GET", f"{READ_BASE}/portfolio/short-term-positions")

    @staticmethod
    def order_id(resp: dict) -> str | None:
        data = resp.get("data") or {}
        ids = data.get("order_ids") or ([data["order_id"]] if data.get("order_id") else [])
        return ids[0] if ids else None


def tick_round(price: float, tick: float) -> float:
    return round(round(price / tick) * tick, 2)


class Broker:
    """Paper ledger, optionally mirrored to the Upstox sandbox, or live."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.mode = cfg["live"]["mode"]
        self.dir = cfg["runtime"] / "live"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "book.json"
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else \
            {"positions": [], "closed_pnl": 0.0, "orders_today": {}, "last_order_at": 0.0}
        self.client = None
        if self.mode in ("sandbox", "live"):
            self.client = Upstox(self.mode)

    # ------------------------------------------------------------ bookkeeping
    def save(self) -> None:
        self.state_path.write_text(json.dumps(self.state, indent=2, default=str))

    def log(self, name: str, record: dict) -> None:
        with open(self.dir / f"{name}.jsonl", "a") as f:
            f.write(json.dumps({"at": str(_now()), **record}, default=str) + "\n")

    # ------------------------------------------------------------ pre-trade checks
    def pre_trade(self, lots: int, price: float, last: float) -> str | None:
        lv = self.cfg["live"]
        now = _now()
        if not (now.replace(hour=9, minute=15) <= now <= now.replace(hour=15, minute=25)):
            return "outside market hours"
        if lots > lv["max_lots_per_order"]:
            return f"{lots} lots > max_lots_per_order"
        if len(self.state["positions"]) >= self.cfg["risk"]["max_positions"]:
            return "max positions"
        today = str(now.date())
        if self.state["orders_today"].get(today, 0) >= lv["max_orders_per_day"]:
            return "max_orders_per_day"
        if time.time() - self.state["last_order_at"] < 1.0:
            return "order rate"
        if abs(price / last - 1) * 100 > lv["price_band_pct"]:
            return "price outside band"
        if self.mode == "live" and (failed := live_gates(self.cfg)):
            return "live gates: " + "; ".join(failed)
        return None

    def _count_order(self) -> None:
        today = str(_now().date())
        self.state["orders_today"] = {today: self.state["orders_today"].get(today, 0) + 1}
        self.state["last_order_at"] = time.time()

    def _send(self, **kw) -> tuple[str | None, dict]:
        if self.client is None:
            return None, {"status": "paper"}
        resp = self.client.place(**kw)
        self._count_order()
        return Upstox.order_id(resp), resp

    # ------------------------------------------------------------ entries / exits
    def open(self, sig, plan: dict, contract: pd.Series, last: float, index_px: float, index_stop: float,
             index_target: float, exit_due: pd.Timestamp) -> dict | None:
        """Enter `plan` (strategy/fno.py) in `contract` at a marketable LIMIT, then
        place a protective SL-M at the broker: futures at the stop translated to the
        contract's price, options at the premium stop."""
        inst, lv, f = self.cfg["instrument"], self.cfg["live"], self.cfg["fno"]
        lots = min(plan["lots"], self.cfg["styles"][sig.style]["max_lots"])
        why = self.pre_trade(lots, last, last)
        if why:
            self.log("orders", {"event": "refused", "style": sig.style, "reason": why})
            return None
        option = plan["kind"] == "option"
        buy = True if option else sig.side > 0
        qty = lots * int(contract["lot_size"])
        tick = float(contract["tick_size"]) or 0.05
        limit = tick_round(last * (1 + (1 if buy else -1) * lv["limit_offset_pct"] / 100), tick)
        product = "I" if self.cfg["styles"][sig.style].get("intraday_only") else "D"
        oid, resp = self._send(instrument_key=contract["instrument_key"], qty=qty, side="BUY" if buy else "SELL",
                               product=product, tag=f"ms-{sig.style}", order_type="LIMIT", price=limit)
        self.log("orders", {"event": "entry", "mode": self.mode, "style": sig.style, "contract": contract["trading_symbol"],
                            "side": "BUY" if buy else "SELL", "qty": qty, "limit": limit, "order_id": oid,
                            "status": resp.get("status"), "http_status": resp.get("http_status")})
        if self.mode != "paper" and oid is None:
            return None
        slip = f["option_slippage_pct"] / 100 if option else inst["slippage_bps"] / 1e4
        fill = last * (1 + (1 if buy else -1) * slip)
        if self.mode == "live":
            fill = self._await_fill(oid) or fill
        # futures get a broker-side SL-M at the index stop translated to the contract;
        # options have none: the premium is the whole risk
        broker_stop, stop_oid = None, None
        if not option:
            broker_stop = last * index_stop / index_px
            stop_oid, _ = self._send(instrument_key=contract["instrument_key"], qty=qty, side="SELL" if buy else "BUY",
                                     product=product, tag="ms-stop", order_type="SL-M", trigger=tick_round(broker_stop, tick))
        pos = {"id": f"{sig.style}-{_now():%Y%m%d%H%M%S}", "style": sig.style, "horizon": sig.horizon,
               "kind": plan["kind"], "side": sig.side, "direction": 1 if option else sig.side, "lots": lots, "qty": qty,
               "instrument_key": contract["instrument_key"], "symbol": contract["trading_symbol"], "product": product,
               "entry_px": fill, "entry_at": str(_now()), "index_entry": index_px, "index_stop": index_stop,
               "index_target": index_target, "broker_stop": broker_stop, "exit_due": str(exit_due), "order_id": oid,
               "stop_order_id": stop_oid, "theme": sig.theme, "risk_inr": plan["risk_inr"] * lots / plan["lots"]}
        self.state["positions"].append(pos)
        self.save()
        self.log("fills", {"event": "entry", **pos})
        return pos

    def _await_fill(self, oid: str, wait_s: float = 10.0) -> float | None:
        end = time.time() + wait_s
        while time.time() < end:
            for o in (self.client.orders().get("data") or []):
                if o.get("order_id") == oid and o.get("status") == "complete":
                    return float(o.get("average_price") or 0) or None
            time.sleep(1.0)
        return None

    def _order(self, oid: str | None) -> dict:
        if not oid or self.client is None:
            return {}
        return next((o for o in (self.client.orders().get("data") or []) if o.get("order_id") == oid), {})

    def close(self, pos: dict, last: float, reason: str) -> float:
        """Exits are never refused by the entry gates: a KILL file or a failed
        gate must not strand an open position. In live mode the broker-side stop
        is checked first, so a stop that already filled is never doubled."""
        inst = self.cfg["instrument"]
        fill, oid, resp = None, None, {"status": "stop order filled"}
        if self.client is not None and pos.get("stop_order_id"):
            self.client.cancel(pos["stop_order_id"])
            stop_order = self._order(pos["stop_order_id"]) if self.mode == "live" else {}
            if stop_order.get("status") == "complete":
                fill = float(stop_order.get("average_price") or pos["stop"])
        if fill is None:
            side = "SELL" if pos["direction"] > 0 else "BUY"
            limit = tick_round(last * (1 - pos["direction"] * self.cfg["live"]["limit_offset_pct"] / 100), 0.05)
            oid, resp = self._send(instrument_key=pos["instrument_key"], qty=pos["qty"], side=side,
                                   product=pos["product"], tag="ms-exit", order_type="LIMIT", price=limit)
            slip = self.cfg["fno"]["option_slippage_pct"] / 100 if pos["kind"] == "option" else inst["slippage_bps"] / 1e4
            fill = last * (1 - pos["direction"] * slip)
            if self.mode == "live":
                fill = self._await_fill(oid) or fill
        from data.research.india_costs import InstrumentClass, one_side
        cls = InstrumentClass.EQUITY_OPTIONS if pos["kind"] == "option" else InstrumentClass.EQUITY_FUTURES
        costs = one_side(pos["qty"] * pos["entry_px"], pos["direction"] < 0, cls).total + \
            one_side(pos["qty"] * fill, pos["direction"] > 0, cls).total
        pnl = pos["direction"] * pos["qty"] * (fill - pos["entry_px"]) - costs
        self.state["positions"] = [p for p in self.state["positions"] if p["id"] != pos["id"]]
        self.state["closed_pnl"] += pnl
        self.save()
        self.log("fills", {"event": "exit", "id": pos["id"], "style": pos["style"], "reason": reason, "exit_px": fill,
                           "net_inr": pnl, "cost_inr": costs, "order_id": oid, "status": resp.get("status")})
        return pnl

    def manage(self, prices: dict[str, float], index_px: float) -> list[dict]:
        """Exit futures on the index stop; everything on the index target, the time
        exit, or the intraday square-off. `prices` are the contracts' last prices."""
        closed = []
        for pos in list(self.state["positions"]):
            last = prices.get(pos["instrument_key"])
            if last is None or last != last:
                continue
            up = pos["side"] > 0
            reason = None
            if pos["kind"] == "future" and ((up and index_px <= pos["index_stop"]) or (not up and index_px >= pos["index_stop"])):
                reason = "stop"
            elif (up and index_px >= pos["index_target"]) or (not up and index_px <= pos["index_target"]):
                reason = "target"
            elif pos["kind"] == "option" and self.cfg["fno"].get("option_take_profit_pct") and \
                    last >= pos["entry_px"] * (1 + self.cfg["fno"]["option_take_profit_pct"] / 100):
                reason = "take profit"
            elif _now() >= pd.Timestamp(pos["exit_due"]):
                reason = "time"
            elif pos["product"] == "I" and _now().hour * 60 + _now().minute >= 15 * 60 + 15:
                reason = "intraday square-off"
            if reason:
                closed.append({"id": pos["id"], "reason": reason, "pnl": self.close(pos, last, reason)})
        return closed

    def unrealised(self, prices: dict[str, float]) -> float:
        return sum(p["direction"] * p["qty"] * (prices.get(p["instrument_key"], p["entry_px"]) - p["entry_px"])
                   for p in self.state["positions"])
