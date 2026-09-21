#!/usr/bin/env python3
"""Move 1b -- rolled continuous futures for MCX commodities and NSE currency.

Move 1 measured a cost regime 5-10x better than NSE equity per unit of daily
volatility: silver runs a cost/vol of 0.0044 against NIFTY intraday's 0.0470.
Nothing can be tested there until a lake exists, and this builds it.

WHAT IS AND IS NOT REACHABLE WITHOUT A TOKEN

The public v3 historical endpoint serves MCX_FO and NCD_FO with no access token,
which is what makes this runnable at all. But a futures contract only exists in
the instrument master until it expires, so the reachable history is the union of
the CURRENTLY LISTED expiries -- and a contract lists roughly eleven months
before it expires. Measured 2026-09-03:

    SILVER      239 sessions   GOLD    215      CRUDEOIL  78
    COPPER       88            ZINC     45      NATURALGAS 73
    USDINR      185            EURINR  128

**That is about one year for the best contracts and a few months for the rest.**
Walk-forward scores the second half, so a per-session strategy on silver or gold
gets roughly 120 test observations against `MIN_OBSERVATIONS` = 100 -- marginal,
and nothing else clears it at all. Going deeper needs the expired-instruments
API, which needs a live-mode access token that expires daily.

So this is a floor, not the lake. It is worth building now because the machinery
is the slow part and it extends the moment deeper history is available.

TWO API LIMITS WORTH KNOWING

* `from_date` earlier than roughly 2020 is rejected with UDAPI1148 "Invalid date
  range" on these segments, whatever the contract. Requesting 2015 fails for a
  contract listed in 2025.
* The documented daily interval is `day` on the v2 expired path and `days` on the
  v3 public path. Getting it wrong returns 400, not an empty result.

THE ROLL IS THE POINT

`futures_series.continuous_series` never computes a return across a roll: every
return comes from one contract and the level series is rebuilt from returns.
Splicing contracts end to end would have invented roughly 1,300 bps a year of
fabricated return with a systematic sign on the index series, and the commodity
curve is steeper than the index one, so the error here would be larger still.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import DEFAULT_LAKE_ROOT  # noqa: E402
from data.research.expired_instruments import write_series  # noqa: E402
from data.research.futures_series import (  # noqa: E402
    DEFAULT_ROLL_BUFFER_SESSIONS,
    ContractBars,
    continuous_series,
    naive_splice_bias_bps,
    roll_diagnostics,
)

PUBLIC_CANDLE_URL = "https://api.upstox.com/v3/historical-candle"

# Cloudflare rejects urllib's default agent with error 1010 before Upstox sees
# the request -- a 403 that looks exactly like an auth failure.
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0.0.0 Safari/537.36")

# The API rejects a from_date much before this on these segments regardless of
# when the contract listed.
EARLIEST_FROM_DATE = "2020-01-01"

# Declared before any fetch. MCX names are the liquid non-agri contracts Move 1
# measured; the currency set is the three deepest INR pairs.
UNDERLYINGS: dict[str, tuple[str, ...]] = {
    "MCX_FO": ("SILVER", "GOLD", "CRUDEOIL", "COPPER", "ZINC", "ALUMINIUM", "NATURALGAS"),
    "NCD_FO": ("USDINR", "EURINR", "GBPINR"),
}

SEGMENT_PREFIX = {"MCX_FO": "MCX_FUT", "NCD_FO": "NCD_FUT"}


def live_contracts(instruments_path: Path) -> dict[tuple[str, str], list[tuple[pd.Timestamp, str, str]]]:
    """(segment, underlying) -> [(expiry, instrument_key, symbol)], expiry ascending.

    Only contracts still in the instrument master, which is exactly the limit
    described above: expired ones are gone and need the token-gated path.
    """
    payload = json.loads(instruments_path.read_text(encoding="utf-8"))
    rows = payload if isinstance(payload, list) else next(iter(payload.values()))

    out: dict[tuple[str, str], list[tuple[pd.Timestamp, str, str]]] = {}
    for row in rows:
        segment = row.get("segment")
        if row.get("type") != "FUT" or segment not in UNDERLYINGS:
            continue
        symbol = row.get("symbol") or ""
        underlying = symbol.split()[0] if symbol else ""
        if underlying not in UNDERLYINGS[segment]:
            continue
        expiry_ms = float(row.get("expiry") or 0.0)
        if expiry_ms <= 0.0:
            continue
        expiry = pd.Timestamp(dt.datetime.fromtimestamp(expiry_ms / 1000.0).date())
        out.setdefault((segment, underlying), []).append((expiry, row["instrument_key"], symbol))
    for key in out:
        out[key].sort()
    return out


EMPTY_BARS = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])


def fetch_daily(instrument_key: str, *, end: str, retries: int = 3, pause: float = 1.0) -> pd.DataFrame:
    """Daily OHLCV for one contract, newest-first from the API, returned ascending.

    A 400 means the public endpoint will not serve this contract -- in practice
    that it has already expired, which is the norm for the older entries of a
    stale instrument master. That is an expected outcome and returns empty, not
    an exception: one expired contract must not abort an underlying whose other
    six are fine. Anything else is retried and then raised, because a transport
    failure that silently produced a shorter series would be a shorter LAKE, and
    nothing downstream would say so.
    """
    url = (f"{PUBLIC_CANDLE_URL}/{urllib.parse.quote(instrument_key, safe='')}"
           f"/days/1/{end}/{EARLIEST_FROM_DATE}")
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                candles = json.load(response).get("data", {}).get("candles", [])
            break
        except urllib.error.HTTPError as error:
            if error.code == 400:
                return EMPTY_BARS.copy()
            last_error = error
            time.sleep(pause * (attempt + 1))
        except Exception as error:                      # noqa: BLE001 - reported, not swallowed
            last_error = error
            time.sleep(pause * (attempt + 1))
    else:
        raise RuntimeError(f"{instrument_key}: {last_error}") from last_error

    if not candles:
        return EMPTY_BARS.copy()
    frame = pd.DataFrame(
        [(c[0][:10], float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]))
         for c in candles],
        columns=["date", "open", "high", "low", "close", "volume"],
    )
    frame["date"] = pd.to_datetime(frame["date"])
    return frame.set_index("date").sort_index()


def build(
    segment: str,
    underlying: str,
    contracts: list[tuple[pd.Timestamp, str, str]],
    *,
    end: str,
    roll_buffer: int,
    rps: float,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    bars: list[ContractBars] = []
    for expiry, key, _symbol in contracts:
        frame = fetch_daily(key, end=end)
        time.sleep(1.0 / rps)
        if frame.empty:
            continue
        bars.append(ContractBars(instrument_key=key, expiry=expiry, bars=frame))

    if not bars:
        return pd.DataFrame(), {"contracts_with_data": 0}

    series = continuous_series(bars, roll_buffer_sessions=roll_buffer)
    diagnostics = roll_diagnostics(bars, series)
    # A continuous series is rebuilt from returns, so its LEVELS are synthetic --
    # silver comes out near 180 from a base of 100 while the contract really
    # trades near 229,000. Anything that multiplies price by volume is therefore
    # nonsense on this series: `capacity_inr` reported INR 544 for a contract
    # whose real capacity is six orders of magnitude larger. Recording the scale
    # lets a consumer convert; without it the only safe move is not to report
    # capacity at all.
    last = bars[-1].bars
    diagnostics["real_last_close"] = float(last["close"].iloc[-1])
    diagnostics["synthetic_last_close"] = float(series["close"].iloc[-1]) if not series.empty else None
    if diagnostics["synthetic_last_close"]:
        diagnostics["price_scale"] = round(
            diagnostics["real_last_close"] / diagnostics["synthetic_last_close"], 6
        )
    diagnostics["contracts_listed"] = len(contracts)
    diagnostics["contracts_with_data"] = len(bars)
    diagnostics["naive_splice_bias_bps"] = round(naive_splice_bias_bps(bars, roll_buffer), 2)
    if not series.empty:
        diagnostics["first_session"] = str(series.index[0].date())
        diagnostics["last_session"] = str(series.index[-1].date())
        diagnostics["sessions"] = int(series.shape[0])
    return series, diagnostics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--instruments-path", type=Path,
                        default=Path("research/data/reference_data/instruments.json"))
    parser.add_argument("--end", default=dt.date.today().isoformat())
    parser.add_argument("--roll-buffer", type=int, default=DEFAULT_ROLL_BUFFER_SESSIONS)
    parser.add_argument("--rps", type=float, default=1.0)
    parser.add_argument("--summary-dir", type=Path, default=Path("research/data/analytics/research"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    found = live_contracts(args.instruments_path)
    print(f"declared: {sum(len(v) for v in UNDERLYINGS.values())} underlyings across "
          f"{len(UNDERLYINGS)} segments")
    for (segment, underlying), contracts in sorted(found.items()):
        print(f"  {segment:<8}{underlying:<12}{len(contracts):>3} live contracts, "
              f"nearest expiry {contracts[0][0].date()}")
    if args.dry_run:
        return 0

    summaries: dict[str, Any] = {}
    for (segment, underlying), contracts in sorted(found.items()):
        try:
            series, diagnostics = build(
                segment, underlying, contracts,
                end=args.end, roll_buffer=args.roll_buffer, rps=args.rps,
            )
        except Exception as error:                      # noqa: BLE001
            print(f"  {underlying:<12} FAILED: {error}")
            summaries[underlying] = {"error": str(error)}
            continue

        if series.empty:
            print(f"  {underlying:<12} no data from any of {len(contracts)} contracts")
            summaries[underlying] = diagnostics
            continue

        name = f"{SEGMENT_PREFIX[segment]}_{underlying}"
        path = write_series(series, name, args.lake_root)
        # Sidecar rather than an extra JSONL column: `load_bars` reads a fixed
        # set of OHLCV fields and would drop it silently, and a scale that is
        # silently dropped is worse than one that is absent.
        (path.parent / "scale.json").write_text(json.dumps({
            "name": name,
            "real_last_close": diagnostics["real_last_close"],
            "synthetic_last_close": diagnostics["synthetic_last_close"],
            "price_scale": diagnostics.get("price_scale"),
            "note": "levels in continuous.jsonl are synthetic; multiply by "
                    "price_scale to recover rupee terms. Returns are exact.",
        }, indent=2) + "\n", encoding="utf-8")
        diagnostics["lake_path"] = str(path)
        diagnostics["name"] = name
        summaries[underlying] = diagnostics
        print(f"  {underlying:<12}{diagnostics['sessions']:>5} sessions "
              f"{diagnostics['first_session']} -> {diagnostics['last_session']}  "
              f"({diagnostics['contracts_with_data']}/{diagnostics['contracts_listed']} contracts, "
              f"naive-splice bias would be {diagnostics['naive_splice_bias_bps']:+.1f} bps/roll)")

    args.summary_dir.mkdir(parents=True, exist_ok=True)
    summary_path = args.summary_dir / f"commodity_series_{dt.date.today():%Y%m%d}.json"
    summary_path.write_text(json.dumps({
        "generated_at": dt.datetime.now().isoformat(),
        "coverage_limit": (
            "Live contracts only. A contract lists ~11 months before expiry and "
            "expired contracts leave the instrument master, so this is roughly one "
            "year for the deepest names. Deeper history needs the expired-instruments "
            "API and a live-mode access token."
        ),
        "roll_buffer_sessions": args.roll_buffer,
        "series": summaries,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nsummary -> {summary_path}")

    usable = [u for u, d in summaries.items() if d.get("sessions", 0) >= 200]
    print(f"\nseries with >=200 sessions (marginal for a per-session strategy "
          f"after walk-forward): {usable or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
