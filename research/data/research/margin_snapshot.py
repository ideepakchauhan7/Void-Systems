"""MFT-250: daily snapshot of real broker margins for the desk's NIFTY structures.

Read-only. Calls Upstox `POST /v2/charges/margin` (a margin calculator: it
places nothing) for one lot of each declared structure and appends the result
to `research/data/analytics/margin_snapshots/margins_YYYYMMDD.json`, so margin
history accumulates instead of research assuming a figure. `margined_futures.py`
reads the latest snapshot for the NIFTY future; edge is still judged per rupee
of contract value, margin is a capital input only.

Structures (1 lot each, front expiries from the day's instrument master, strikes
at the money from the live NIFTY spot):
  long front-month future; short ATM straddle and short iron fly (ATM +/- 150)
  on the nearest weekly and the nearest monthly expiry; long ATM call on each.

Shares the 'Other Standard APIs' quota with every Upstox job, so it runs under
the same runtime/upstox_api.lock (see the systemd unit) at 1 request a second.

  .venv/bin/python research/data/research/margin_snapshot.py          # today
  .venv/bin/python research/data/research/margin_snapshot.py --demo   # no network
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.collectors import IST, _token  # noqa: E402
from data.research.quote_recorder import _expiry, load_master, option_chains  # noqa: E402
from data.research.upstox_market_info import BASE_URL, Client, UpstoxInfoError  # noqa: E402

OUT_DIR = Path("research/data/analytics/margin_snapshots")
SPOT_KEY = "NSE_INDEX|Nifty 50"
FLY_WING_POINTS = 150
PRODUCT = "D"


class MarginClient(Client):
    """Client plus the one POST this tool needs, on the same 1 req/sec pacing."""

    def post(self, path: str, body: dict[str, Any]) -> Any:
        wait = 1.0 / self.rps - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        request = urllib.request.Request(BASE_URL + path, data=json.dumps(body).encode(), method="POST", headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/json",
            "Content-Type": "application/json", "User-Agent": "Mozilla/5.0",
        })
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read()).get("data")
        except urllib.error.HTTPError as error:
            raise UpstoxInfoError(f"HTTP {error.code} on {path}: {error.read().decode()[:200]}") from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise UpstoxInfoError(f"{type(error).__name__} on {path}: {error}") from error


def front_future(master: list[dict[str, Any]], day: date) -> dict[str, Any]:
    futures = [r for r in master if r.get("segment") == "NSE_FO" and r.get("instrument_type") == "FUT"
               and r.get("underlying_symbol") == "NIFTY" and _expiry(r) >= day.isoformat()]
    return min(futures, key=_expiry)


def leg(row: dict[str, Any], side: str) -> dict[str, Any]:
    return {"instrument_key": row["instrument_key"], "quantity": int(row["lot_size"]),
            "transaction_type": side, "product": PRODUCT}


def structures(master: list[dict[str, Any]], day: date, spot: float) -> dict[str, list[dict[str, Any]]]:
    """Declared structures -> legs, one lot each. ATM is the listed strike nearest spot."""
    out = {"long_future_front": [leg(front_future(master, day), "BUY")]}
    chains = {e: rows for (sym, e), rows in option_chains(master, day).items() if sym == "NIFTY"}
    expiries = sorted(chains)
    weekly = expiries[0] if expiries else None
    monthly = next((e for e in expiries if not chains[e][0].get("weekly")), None)
    for name, expiry in (("weekly", weekly), ("monthly", monthly)):
        if expiry is None:
            continue
        by = {(float(r["strike_price"]), r["instrument_type"]): r for r in chains[expiry]}
        strikes = sorted({k for k, _ in by})
        atm = min(strikes, key=lambda k: abs(k - spot))
        call, put = by.get((atm, "CE")), by.get((atm, "PE"))
        up, down = by.get((atm + FLY_WING_POINTS, "CE")), by.get((atm - FLY_WING_POINTS, "PE"))
        if call and put:
            out[f"short_straddle_atm_{name}"] = [leg(call, "SELL"), leg(put, "SELL")]
            out[f"long_call_atm_{name}"] = [leg(call, "BUY")]
            if up and down:
                out[f"short_iron_fly_{FLY_WING_POINTS}_{name}"] = [leg(call, "SELL"), leg(put, "SELL"),
                                                                    leg(up, "BUY"), leg(down, "BUY")]
    return out


def ltp(client: Client, instrument_key: str) -> float:
    """Last price of one instrument. One key per call, so the response (keyed by
    exchange:symbol, not instrument_key) cannot be mis-mapped."""
    quote = client.get("/market-quote/ltp", instrument_key=instrument_key) or {}
    if len(quote) != 1:
        raise UpstoxInfoError(f"LTP for {instrument_key}: expected one row, got {sorted(quote)}")
    return float(next(iter(quote.values()))["last_price"])


def snapshot(client: MarginClient, master: list[dict[str, Any]], master_sha: str, day: date) -> dict[str, Any]:
    future = front_future(master, day)
    spot, future_price = ltp(client, SPOT_KEY), ltp(client, future["instrument_key"])
    keys = {row["instrument_key"]: row for row in master}
    result: dict[str, Any] = {"date": day.isoformat(), "fetched_at": datetime.now(IST).isoformat(),
                              "spot": spot, "spot_key": SPOT_KEY, "product": PRODUCT,
                              "front_future": {"instrument_key": future["instrument_key"],
                                               "trading_symbol": future.get("trading_symbol"),
                                               "lot_size": int(future["lot_size"]), "price": future_price,
                                               "notional_per_lot_inr": future_price * int(future["lot_size"])},
                              "instrument_master_sha256": master_sha, "structures": {}}
    for name, legs in structures(master, day, spot).items():
        entry: dict[str, Any] = {"legs": [{**l, "trading_symbol": keys[l["instrument_key"]].get("trading_symbol"),
                                           "expiry": _expiry(keys[l["instrument_key"]])} for l in legs]}
        try:
            data = client.post("/charges/margin", {"instruments": legs}) or {}
            entry.update(final_margin_inr=data.get("final_margin"), required_margin_inr=data.get("required_margin"),
                         response=data)
        except UpstoxInfoError as error:
            entry["error"] = str(error)
        result["structures"][name] = entry
    return result


def write(snap: dict[str, Any], out_dir: Path = OUT_DIR) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"margins_{snap['date'].replace('-', '')}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snap, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def latest_future_margin(out_dir: Path = OUT_DIR) -> tuple[float, float, str] | None:
    """(final margin a lot, contract value a lot, source) of the front NIFTY future
    from the newest snapshot that has both, or None."""
    for path in sorted(out_dir.glob("margins_*.json"), reverse=True):
        snap = json.loads(path.read_text())
        entry, future = snap.get("structures", {}).get("long_future_front", {}), snap.get("front_future") or {}
        if entry.get("final_margin_inr") and future.get("notional_per_lot_inr"):
            return (float(entry["final_margin_inr"]), float(future["notional_per_lot_inr"]),
                    f"{path.name}: {future['trading_symbol']} at {future['price']:,.1f}, fetched {snap['fetched_at']}")
    return None


def demo() -> None:
    """Structure selection on a synthetic master; no network."""
    ms = lambda d: int(datetime.fromisoformat(d).replace(tzinfo=IST).timestamp() * 1000)  # noqa: E731
    master = [{"segment": "NSE_FO", "instrument_type": "FUT", "underlying_symbol": "NIFTY", "lot_size": 65,
               "instrument_key": "F1", "expiry": ms("2026-10-27T15:30:00")},
              {"segment": "NSE_FO", "instrument_type": "FUT", "underlying_symbol": "NIFTY", "lot_size": 65,
               "instrument_key": "F2", "expiry": ms("2026-11-24T15:30:00")}]
    for expiry, weekly in (("2026-10-13T15:30:00", True), ("2026-10-27T15:30:00", False)):
        for strike in (22100.0, 22250.0, 22400.0):
            for kind in ("CE", "PE"):
                master.append({"segment": "NSE_FO", "instrument_type": kind, "underlying_symbol": "NIFTY",
                               "strike_price": strike, "lot_size": 65, "weekly": weekly, "expiry": ms(expiry),
                               "instrument_key": f"{kind}{strike:.0f}{'W' if weekly else 'M'}"})
    got = structures(master, date(2026, 10, 9), 22231.8)
    assert got["long_future_front"] == [{"instrument_key": "F1", "quantity": 65, "transaction_type": "BUY", "product": "D"}]
    assert [l["instrument_key"] for l in got["short_straddle_atm_weekly"]] == ["CE22250W", "PE22250W"]
    assert [l["transaction_type"] for l in got["short_iron_fly_150_monthly"]] == ["SELL", "SELL", "BUY", "BUY"]
    assert [l["instrument_key"] for l in got["short_iron_fly_150_monthly"]][2:] == ["CE22400M", "PE22100M"]
    assert set(got) == {"long_future_front", "short_straddle_atm_weekly", "long_call_atm_weekly",
                        "short_iron_fly_150_weekly", "short_straddle_atm_monthly", "long_call_atm_monthly",
                        "short_iron_fly_150_monthly"}
    print("margin_snapshot demo ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--demo", action="store_true", help="self-check, no network")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0
    token = _token()
    if not token:
        print(json.dumps({"error": "missing_upstox_access_token"}), file=sys.stderr)
        return 2
    day = datetime.now(IST).date()
    master, sha = load_master(day)
    try:
        snap = snapshot(MarginClient(token), master, sha, day)
    except UpstoxInfoError as error:
        # An expired token (401, UDAPI100050) is the usual cause: refresh it, rerun.
        print(json.dumps({"error": str(error)[:300], "written": None}), file=sys.stderr)
        return 2
    path = write(snap, args.out_dir)
    errors = sorted(k for k, v in snap["structures"].items() if "error" in v)
    print(json.dumps({"path": str(path), "spot": snap["spot"], "errors": errors,
                      "final_margin_inr": {k: v.get("final_margin_inr") for k, v in snap["structures"].items()}},
                     indent=2))
    return 1 if errors and len(errors) == len(snap["structures"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
