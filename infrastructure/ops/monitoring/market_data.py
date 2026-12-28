"""Option order-book data for the desk terminal (MFT-225). READ-ONLY.

The terminal's SECOND poller. It reads ClickHouse void_md (written by the MFT-223
recorder) and never touches the engine, so a slow query can never age the engine
snapshot that the risk views judge as STALE. It never opens a market-data
WebSocket (the recorder owns that budget) and never imports the recorder: only
stdlib urllib, against the read-only, quota-capped ClickHouse user `terminal`
(infrastructure/ops/clickhouse/users.yaml).

Contract (same as DashboardDataFetcher): `refresh_sync()` builds a new dict and
swaps `self.data` in one assignment; the last good value of every item survives a
failed query; all arithmetic happens here, so the render loop only formats.

Queries read `book_ticks` and `subscriptions` with an instrument-key list and a
time bound, never the `book_moneyness`/`book_clean` views (their ASOF and
correction joins scan the day) except `spread_daily`, the recorder's tiny
once-a-day summary.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
sys.path.append(str(ROOT / "research"))
from data.research.book_math import (  # noqa: E402
    fill_cost_bps, half_spread_bps, imbalance, mid_price, sell_cost_bps)

IST = ZoneInfo("Asia/Kolkata")
CLICKHOUSE = os.environ.get("VOID_MD_URL", "http://127.0.0.1:8123/")
DB = os.environ.get("VOID_MD_DB", "void_md")
HEARTBEAT = ROOT / "runtime/quote_recorder/status.json"
INDEX_SETS = ("nifty_weekly", "nifty_monthly", "banknifty_monthly")
CHAIN_WIDTH = 5
FILL_LOTS = (1, 2, 3, 5, 8, 13, 20, 30)
ASSUMED_HALF_SPREAD_BPS = 102.7    # what every option study so far assumed (log 42/43)
SPARK = "▁▂▃▄▅▆▇█"
HEARTBEAT_STALE_S = 15.0
Query = Callable[[str, dict[str, Any]], tuple[list[str], list[list[Any]]]]


def _param(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "[" + ",".join("'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'" for v in value) + "]"
    return str(value)


def http_query(sql: str, params: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    """One read-only query as ClickHouse user `terminal`; JSONCompact named in the SQL
    (a readonly=1 profile refuses format settings in the URL)."""
    url = CLICKHOUSE + "?" + urllib.parse.urlencode({f"param_{k}": _param(v) for k, v in params.items()})
    request = urllib.request.Request(url, data=(sql + " FORMAT JSONCompact").encode(),
                                     headers={"X-ClickHouse-User": "terminal"})
    with urllib.request.urlopen(request, timeout=1.5) as response:
        payload = json.loads(response.read())
    return [m["name"] for m in payload["meta"]], payload["data"]


# ── queries (every one bounded by a key list or a time, never a view scan) ──
S_SUBS = (f"SELECT instrument_key, underlying, set_name, toString(expiry), strike, option_type, lot_size, mode,"
          f" strike_step, toString(day) FROM {DB}.subscriptions FINAL"
          f" WHERE day = (SELECT max(day) FROM {DB}.subscriptions)")
Q_HEALTH = (f"SELECT uniqExact(instrument_key), countIf(exch_ts > now64(3) - INTERVAL 10 SECOND) / 10,"
            f" toString(max(exch_ts)) FROM {DB}.book_ticks WHERE exch_ts > now64(3) - INTERVAL 60 SECOND")
Q_LAST = (f"SELECT instrument_key, toString(max(exch_ts)),"
          f" argMax(tuple(ltp, bid_px, bid_qty, ask_px, ask_qty, iv, delta, oi, volume, lot_size, mode),"
          f" (exch_ts, recv_ts)) FROM {DB}.book_ticks"
          " WHERE instrument_key IN {keys:Array(String)} AND exch_ts >= toDateTime({day:Date}, 'Asia/Kolkata')"
          " GROUP BY instrument_key")
Q_OI_OPEN = (f"SELECT instrument_key, argMin(oi, exch_ts) FROM {DB}.book_ticks"
             " WHERE instrument_key IN {keys:Array(String)} AND exch_ts >= toDateTime({day:Date}, 'Asia/Kolkata')"
             " AND oi > 0 GROUP BY instrument_key")
Q_SPARK = (f"SELECT toString(toStartOfFiveMinutes(exch_ts)) AS b, instrument_key,"
           f" argMax(ltp, exch_ts), argMax(bid_px[1], exch_ts), argMax(ask_px[1], exch_ts) FROM {DB}.book_ticks"
           " WHERE instrument_key IN {keys:Array(String)} AND exch_ts >= toDateTime({since:String}, 'Asia/Kolkata')"
           " GROUP BY b, instrument_key ORDER BY b")
Q_SESSIONS = (f"SELECT count(), toString(min(day)), toString(max(day)) FROM {DB}.recorder_runs"
              " WHERE event = 'stop' AND detail = 'stop_time'")
Q_DAILY = (f"SELECT set_name, option_type, moneyness, count() AS days, sum(minutes),"
           f" quantile(0.5)(half_spread[2]), min(half_spread[2]), max(half_spread[2]),"
           f" quantile(0.5)(buy_5_lots[2]), quantile(0.5)(buy_13_lots[2])"
           f" FROM {DB}.spread_daily FINAL GROUP BY set_name, option_type, moneyness"
           f" ORDER BY set_name, option_type, moneyness")
QUERIES = (S_SUBS, Q_HEALTH, Q_LAST, Q_OI_OPEN, Q_SPARK, Q_SESSIONS, Q_DAILY)


# ── pure helpers (tested without ClickHouse) ──
def heartbeat_state(beat: dict[str, Any] | None, market_open: bool, now: float | None = None,
                    previous_db_errors: int | None = None) -> tuple[str, str]:
    """(label, style) for the REC chip, in the spec's order of precedence."""
    if not beat:
        return "REC N/A (never ran)", "grey50"
    now = time.time() if now is None else now
    try:
        age = now - datetime.fromisoformat(str(beat.get("updated"))).timestamp()
    except ValueError:
        age = float("inf")
    state = str(beat.get("state") or "")
    if state.startswith("stopped:"):
        return f"REC off ({state.split(':', 1)[1]}, rows {int(beat.get('rows') or 0):,})", "grey62"
    if market_open and age > HEARTBEAT_STALE_S:
        stamp = str(beat.get("updated", ""))[11:19] or "?"
        return f"REC DOWN since {stamp}", "bold white on red3"
    db_errors, free = int(beat.get("db_errors") or 0), float(beat.get("free_gb") or 0.0)
    reconnects = int(beat.get("reconnects") or 0)
    label = (f"REC rec {int(beat.get('rows') or 0):,} rows" + (f" · rc {reconnects}" if reconnects else "")
             + (f" · db err {db_errors}" if db_errors else ""))
    if (previous_db_errors is not None and db_errors > previous_db_errors) or free < 10:
        return label + (f" · disk {free:.1f} GB" if free < 10 else ""), "bold yellow"
    return label, "green"


def chain_sets(subs: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """(set_name, underlying, expiry) for every option chain: index sets first, then stocks A-Z."""
    seen = {(s["set_name"], s["underlying"], s["expiry"]) for s in subs if s["option_type"] in ("CE", "PE")}
    order = {name: i for i, name in enumerate(INDEX_SETS)}
    return sorted(seen, key=lambda t: (order.get(t[0], 9), t[1], t[2]))


def spot_of(underlying: str, subs: list[dict[str, Any]], last: dict[str, dict[str, Any]]) -> tuple[float | None, str | None]:
    """The underlying's last print (INDEX or EQ key) and its feed time."""
    for s in subs:
        if s["underlying"] == underlying and s["option_type"] in ("INDEX", "EQ"):
            book = last.get(s["instrument_key"])
            if book and book["ltp"] > 0:
                return book["ltp"], book["ts"]
    return None, None


def future_of(underlying: str, subs: list[dict[str, Any]], last: dict[str, dict[str, Any]]) -> float | None:
    for s in subs:
        if s["underlying"] == underlying and s["option_type"] == "FUT":
            book = last.get(s["instrument_key"])
            if book and book["ltp"] > 0:
                return book["ltp"]
    return None


def chain_window(subs: list[dict[str, Any]], chain: tuple[str, str, str], spot: float | None,
                 width: int = CHAIN_WIDTH) -> tuple[list[float], float | None]:
    """Strikes within `width` of the live ATM (all subscribed strikes of the chain if spot is unknown)."""
    set_name, underlying, expiry = chain
    strikes = sorted({s["strike"] for s in subs if s["underlying"] == underlying and s["expiry"] == expiry
                      and s["option_type"] in ("CE", "PE") and s["strike"] is not None})
    if not strikes:
        return [], None
    if spot is None:
        return strikes, None
    atm = min(range(len(strikes)), key=lambda i: abs(strikes[i] - spot))
    return strikes[max(0, atm - width):atm + width + 1], strikes[atm]


def contract(subs: list[dict[str, Any]], underlying: str, expiry: str, strike: float, kind: str) -> dict | None:
    return next((s for s in subs if s["underlying"] == underlying and s["expiry"] == expiry
                 and s["strike"] == strike and s["option_type"] == kind), None)


def side_row(book: dict[str, Any] | None, oi_open: float | None, now: float) -> dict[str, Any]:
    """One side of a chain row. Missing is None (shown N/A), never zero."""
    if not book:
        return {"state": "no tick"}
    lot = book["lot"] or 1
    row = {"state": "ok", "age": now - book["ts_epoch"], "ltp": book["ltp"] or None,
           "iv": book["iv"] or None, "delta": book["delta"] or None, "oi_lots": (book["oi"] / lot) if book["oi"] else None,
           "d_oi_lots": ((book["oi"] - oi_open) / lot) if book["oi"] and oi_open else None,
           "vol_lots": book["volume"] / lot if book["volume"] else None,
           "bid": book["bid_px"][0] if book["bid_px"] and book["bid_px"][0] > 0 else None,
           "ask": book["ask_px"][0] if book["ask_px"] and book["ask_px"][0] > 0 else None,
           "bid_lots": book["bid_qty"][0] / lot if book["bid_qty"] and book["bid_px"] and book["bid_px"][0] > 0 else None,
           "ask_lots": book["ask_qty"][0] / lot if book["ask_qty"] and book["ask_px"] and book["ask_px"][0] > 0 else None,
           "hs_bps": half_spread_bps(book["bid_px"], book["ask_px"]), "levels": len(book["bid_px"]),
           "mode": book["mode"]}
    if row["bid"] is not None and row["ask"] is not None and row["ask"] <= row["bid"]:
        row["state"] = "crossed"
    elif row["bid"] is None and row["ask"] is None:
        row["state"] = "empty"
    # An old book keeps its values: the view greys it and shows its age. N/A is
    # reserved for "no tick at all this session" (spec § 4: never hide, never fake).
    return row


def ladder_rows(book: dict[str, Any], depth: int = 30) -> dict[str, Any]:
    """Cumulative lots per level and where 1/5/13 lots complete, both sides."""
    lot = book["lot"] or 1
    mid = mid_price(book["bid_px"], book["ask_px"])
    rows, cum_b, cum_a = [], 0, 0
    marks = {"bid": {}, "ask": {}}
    for i in range(min(depth, max(len(book["bid_px"]), len(book["ask_px"])))):
        bq = book["bid_qty"][i] / lot if i < len(book["bid_qty"]) else 0.0
        aq = book["ask_qty"][i] / lot if i < len(book["ask_qty"]) else 0.0
        cum_b, cum_a = cum_b + bq, cum_a + aq
        for n in (1, 5, 13):
            if cum_b >= n and n not in marks["bid"]:
                marks["bid"][n] = i
            if cum_a >= n and n not in marks["ask"]:
                marks["ask"][n] = i
        rows.append({"bid": book["bid_px"][i] if i < len(book["bid_px"]) else None, "bid_lots": bq, "bid_cum": cum_b,
                     "ask": book["ask_px"][i] if i < len(book["ask_px"]) else None, "ask_lots": aq, "ask_cum": cum_a})
    curve = []
    if mid:
        for n in FILL_LOTS:
            curve.append((n, fill_cost_bps(book["ask_px"], book["ask_qty"], n * lot, mid),
                          sell_cost_bps(book["bid_px"], book["bid_qty"], n * lot, mid)))
    return {"rows": rows, "marks": marks, "mid": mid, "hs_bps": half_spread_bps(book["bid_px"], book["ask_px"]),
            "imbalance": imbalance(book["bid_qty"], book["ask_qty"]), "levels": len(book["bid_px"]), "curve": curve}


def sparkline(values: list[float | None]) -> str:
    """Unicode blocks scaled to the series' own min-max; a gap is a space."""
    real = [v for v in values if v is not None]
    if not real:
        return ""
    lo, hi = min(real), max(real)
    span = (hi - lo) or 1.0
    return "".join(" " if v is None else SPARK[min(7, int((v - lo) / span * 7.999))] for v in values)


def atm_spark(rows: list[list[Any]], subs: list[dict[str, Any]], set_name: str) -> list[tuple[str, float | None]]:
    """Per 5-minute bucket: mean half-spread of the CE and PE nearest that bucket's spot."""
    by_bucket: dict[str, dict[str, tuple[float, float, float]]] = {}
    for bucket, key, ltp, bid, ask in rows:
        by_bucket.setdefault(bucket, {})[key] = (ltp, bid, ask)
    chain = [s for s in subs if s["set_name"] == set_name and s["option_type"] in ("CE", "PE")]
    if not chain:
        return []
    underlying = chain[0]["underlying"]
    spot_keys = {s["instrument_key"] for s in subs if s["underlying"] == underlying and s["option_type"] == "INDEX"}
    out = []
    for bucket in sorted(by_bucket):
        books = by_bucket[bucket]
        spot = next((books[k][0] for k in spot_keys if k in books and books[k][0] > 0), None)
        if spot is None:
            out.append((bucket, None))
            continue
        strike = min({s["strike"] for s in chain}, key=lambda k: abs(k - spot))
        spreads = []
        for s in chain:
            if s["strike"] == strike and s["instrument_key"] in books:
                _, bid, ask = books[s["instrument_key"]]
                hs = half_spread_bps([bid], [ask])
                if hs is not None:
                    spreads.append(hs)
        out.append((bucket, sum(spreads) / len(spreads) if spreads else None))
    return out


def _book(row: list[Any]) -> dict[str, Any]:
    key, ts, t = row
    ltp, bid_px, bid_qty, ask_px, ask_qty, iv, delta, oi, volume, lot, mode = t
    stamp = datetime.fromisoformat(ts).replace(tzinfo=IST)
    return {"key": key, "ts": ts[11:19], "ts_epoch": stamp.timestamp(), "ltp": float(ltp),
            "bid_px": [float(x) for x in bid_px], "bid_qty": [int(x) for x in bid_qty],
            "ask_px": [float(x) for x in ask_px], "ask_qty": [int(x) for x in ask_qty],
            "iv": float(iv), "delta": float(delta), "oi": float(oi), "volume": float(volume),
            "lot": int(lot), "mode": mode}


class MarketDataFetcher:
    """Snapshot builder for views 8 CHAIN and 9 LIQUIDITY. Cadences live here."""

    def __init__(self, query: Query = http_query, heartbeat: Path = HEARTBEAT) -> None:
        self.query = query
        self.heartbeat = heartbeat
        self.data: dict[str, Any] = {}
        self.last_update: dict[str, float] = {}
        self.errors: dict[str, str | None] = {}
        self.focus: dict[str, Any] = {"view": 0, "chain": 0, "strike": None, "side": "CE", "ladder_key": None}
        self._due: dict[str, float] = {}
        self._backoff_until = 0.0
        self._backoff = 1.0
        self._paused_until = 0.0
        self._db_errors_seen: tuple[float, int] | None = None

    def _every(self, key: str, seconds: float) -> bool:
        now = time.monotonic()
        if now >= self._due.get(key, 0.0):
            self._due[key] = now + seconds
            return True
        return False

    def _run(self, name: str, sql: str, params: dict[str, Any], data: dict[str, Any], last: dict[str, float],
             errors: dict[str, str | None]) -> list[list[Any]] | None:
        try:
            _, rows = self.query(sql, params)
        except Exception as exc:  # last good value survives; back off on connection trouble
            errors[name] = f"{type(exc).__name__}: {exc}"[:160]
            if "terminal" in str(exc) and ("Unknown user" in str(exc) or "AUTHENTICATION" in str(exc).upper()):
                errors[name] = "ClickHouse user 'terminal' not provisioned"
            if isinstance(exc, (urllib.error.URLError, ConnectionError, TimeoutError)):
                self._backoff_until = time.monotonic() + self._backoff
                self._backoff = min(60.0, self._backoff * 2)
            return None
        self._backoff = 1.0
        errors[name], last[name] = None, time.time()
        return rows

    def read_heartbeat(self) -> dict[str, Any] | None:
        try:
            return json.loads(self.heartbeat.read_text())
        except (OSError, ValueError):
            return None

    def refresh_sync(self) -> None:
        data, last, errors = dict(self.data), dict(self.last_update), dict(self.errors)
        now_m, now = time.monotonic(), time.time()
        view = self.focus.get("view")

        if self._every("heartbeat", 5):
            beat = self.read_heartbeat()
            data["heartbeat"] = beat
            if beat:
                errs = int(beat.get("db_errors") or 0)
                if self._db_errors_seen and errs > self._db_errors_seen[1] and now - self._db_errors_seen[0] < 60:
                    self._paused_until = now_m + 300   # the recorder is struggling: stop adding load
                self._db_errors_seen = (now, errs)
            last["heartbeat"] = now
        data["paused"] = "paused: recorder db_errors rising" if now_m < self._paused_until else None
        if now_m < self._backoff_until or view not in (8, 9):
            self.data, self.last_update, self.errors = data, last, errors
            return

        if self._every("subs", 60):
            rows = self._run("subs", S_SUBS, {}, data, last, errors)
            if rows is not None:
                data["subs"] = [dict(zip(("instrument_key", "underlying", "set_name", "expiry", "strike", "option_type",
                                          "lot_size", "mode", "strike_step", "day"), r)) for r in rows]
                data["chains"] = chain_sets(data["subs"])
        subs = data.get("subs") or []
        day = subs[0]["day"] if subs else date.today().isoformat()
        if self._every("health", 5):
            rows = self._run("health", Q_HEALTH, {}, data, last, errors)
            if rows:
                keys_live, tps, latest = rows[0]
                # max() over no rows is the epoch (05:30 IST): never show that as a feed time.
                data["md_health"] = {"keys_live": int(keys_live), "ticks_per_s": float(tps),
                                     "subscribed": len(subs),
                                     "last_feed": latest[11:19] if int(keys_live) and latest else None}
        if self._every("sessions", 60):
            rows = self._run("sessions", Q_SESSIONS, {}, data, last, errors)
            if rows:
                n, first, latest = rows[0]
                data["sessions"] = {"n": int(n), "first": first, "last": latest}
        if not subs or data["paused"]:
            self.data, self.last_update, self.errors = data, last, errors
            return

        under_keys = [s["instrument_key"] for s in subs if s["option_type"] in ("INDEX", "EQ", "FUT")]
        books: dict[str, dict[str, Any]] = dict(data.get("books") or {})
        if self._every("spots", 2):
            rows = self._run("spots", Q_LAST, {"keys": under_keys, "day": day}, data, last, errors)
            for row in rows or []:
                books[row[0]] = _book(row)

        chains = data.get("chains") or []
        if view == 8 and chains:
            chain = chains[self.focus.get("chain", 0) % len(chains)]
            spot, spot_ts = spot_of(chain[1], subs, books)
            strikes, atm = chain_window(subs, chain, spot)
            requested = self.focus.get("strike")
            if requested is not None and any(s["set_name"] == chain[0] and s["underlying"] == chain[1]
                                             and s["expiry"] == chain[2] and s["strike"] == requested
                                             and s["option_type"] in ("CE", "PE") for s in subs):
                strikes = sorted(set(strikes) | {requested})
            keys = [c["instrument_key"] for k in strikes for kind in ("CE", "PE")
                    if (c := contract(subs, chain[1], chain[2], k, kind))]
            if keys and (self._every("chain", 3) or data.get("chain_id") != chain):
                rows = self._run("chain", Q_LAST, {"keys": keys, "day": day}, data, last, errors)
                for row in rows or []:
                    books[row[0]] = _book(row)
                data["chain_id"] = chain
            oi_open = dict(data.get("oi_open") or {})
            missing = [k for k in keys if k not in oi_open]
            if missing and self._every("oi_open", 60):
                for key, oi in self._run("oi_open", Q_OI_OPEN, {"keys": missing, "day": day}, data, last, errors) or []:
                    oi_open[key] = float(oi)
                data["oi_open"] = oi_open
            rows_out = []
            for k in strikes:
                ce, pe = contract(subs, chain[1], chain[2], k, "CE"), contract(subs, chain[1], chain[2], k, "PE")
                rows_out.append({"strike": k, "atm": k == atm,
                                 "ce": side_row(books.get(ce["instrument_key"]) if ce else None,
                                                oi_open.get(ce["instrument_key"]) if ce else None, now),
                                 "pe": side_row(books.get(pe["instrument_key"]) if pe else None,
                                                oi_open.get(pe["instrument_key"]) if pe else None, now),
                                 "ce_key": ce["instrument_key"] if ce else None,
                                 "pe_key": pe["instrument_key"] if pe else None,
                                 "d30": bool(ce and ce["mode"] == "full_d30")})
            step = next((s["strike_step"] for s in subs if s["underlying"] == chain[1] and s["strike_step"]), None)
            dte = (datetime.fromisoformat(chain[2]).replace(hour=15, minute=30, tzinfo=IST).timestamp() - now) / 86400
            data["chain"] = {"set": chain[0], "underlying": chain[1], "expiry": chain[2], "spot": spot,
                             "spot_ts": spot_ts, "fut": future_of(chain[1], subs, books), "atm": atm,
                             "step": step, "dte": dte, "rows": rows_out, "position": self.focus.get("chain", 0) % len(chains),
                             "count": len(chains),
                             "iv_smile": [(r["strike"], r["ce"].get("iv"), r["pe"].get("iv")) for r in rows_out]}
            focus = self.focus.get("ladder_key")
            if focus is None and rows_out:
                pick = next((r for r in rows_out if r["atm"]), rows_out[len(rows_out) // 2])
                focus = pick["ce_key"] if self.focus.get("side", "CE") == "CE" else pick["pe_key"]
            if focus != (data.get("ladder") or {}).get("key"):
                data.pop("ladder", None)
            if focus and self._every("ladder", 1):
                rows = self._run("ladder", Q_LAST, {"keys": [focus], "day": day}, data, last, errors)
                for row in rows or []:
                    books[row[0]] = _book(row)
            if focus and focus in books:
                label = next((s for s in subs if s["instrument_key"] == focus), {})
                data["ladder"] = {"key": focus, "label": label, "book": books[focus], **ladder_rows(books[focus])}

        if view == 9:
            atm_keys = []
            for set_name in INDEX_SETS:
                group = [s for s in subs if s["set_name"] == set_name and s["option_type"] in ("CE", "PE")]
                if not group:
                    continue
                spot, _ = spot_of(group[0]["underlying"], subs, books)
                if spot is None:
                    continue
                strike = min({s["strike"] for s in group}, key=lambda k: abs(k - spot))
                atm_keys += [(set_name, s, spot) for s in group if s["strike"] == strike]
            if atm_keys and self._every("atm", 5):
                rows = self._run("atm", Q_LAST, {"keys": [s["instrument_key"] for _, s, _ in atm_keys], "day": day},
                                 data, last, errors)
                for row in rows or []:
                    books[row[0]] = _book(row)
            atm_rows = []
            for set_name, s, spot in atm_keys:
                book = books.get(s["instrument_key"])
                entry = {"set": set_name, "type": s["option_type"], "strike": s["strike"], "spot": spot}
                if book:
                    mid = mid_price(book["bid_px"], book["ask_px"])
                    entry.update({"age": now - book["ts_epoch"], "hs_bps": half_spread_bps(book["bid_px"], book["ask_px"]),
                                  "levels": len(book["bid_px"]), "mode": book["mode"],
                                  "buy": [fill_cost_bps(book["ask_px"], book["ask_qty"], n * book["lot"], mid) if mid else None
                                          for n in (1, 5, 13)],
                                  "sell": [sell_cost_bps(book["bid_px"], book["bid_qty"], n * book["lot"], mid) if mid else None
                                           for n in (1, 5, 13)]})
                atm_rows.append(entry)
            data["atm_now"] = atm_rows
            spark = dict(data.get("spark") or {})
            if self._every("spark", 60):
                keys = [s["instrument_key"] for s in subs if s["set_name"] in INDEX_SETS and s["option_type"] in ("CE", "PE")]
                keys += [s["instrument_key"] for s in subs if s["option_type"] == "INDEX"]
                rows = self._run("spark", Q_SPARK, {"keys": keys, "since": f"{day} 09:15:00"}, data, last, errors)
                if rows is not None:
                    spark = {name: atm_spark(rows, subs, name) for name in INDEX_SETS}
            data["spark"] = spark
            if self._every("daily", 300):
                rows = self._run("daily", Q_DAILY, {}, data, last, errors)
                if rows is not None:
                    data["daily"] = [dict(zip(("set", "type", "bucket", "days", "minutes", "median_hs", "min_day_hs",
                                               "max_day_hs", "buy5", "buy13"), r)) for r in rows]
        data["books"] = books
        self.data, self.last_update, self.errors = data, last, errors
