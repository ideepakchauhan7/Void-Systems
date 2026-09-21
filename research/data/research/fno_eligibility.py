"""The real NSE F&O single-stock-futures universe, and the lot size that bounds it.

Every "200-name universe" figure recorded in CLAUDE.md before 2026-09-16 was
computed on a TURNOVER PROXY -- the top 200 names by trailing median notional --
standing in for "the names this desk could short". That proxy is wrong in both
directions, and this module measures by how much.

Two facts it establishes, both external and checkable:

1.  **Which names.** NSE lists futures on ~210 single stocks. They are NOT the
    top 200 by turnover: they span turnover ranks 1-100 / 101-200 / 201-500 as
    78 / 72 / 60, while 40 of the top-200 names carry no future at all. So the
    shortable set REACHES INTO the 201-500 band that A15b concluded was
    unreachable -- and simultaneously fails to cover the liquid top 200.

2.  **What one contract costs.** A future trades in lots. The cheapest single
    stock future is ~Rs3.0 lakh of notional and the median ~Rs6.6 lakh, so a
    book cannot take a position smaller than that in ANY name. That is a
    granularity floor, not a cost or a borrow constraint, and at this desk's
    Rs5M book it caps the book at ~8 concurrent legs against the ~135 A8 needs.

The eligibility list here is TODAY'S, read from the live instrument master, and
applying it historically is lookahead: NSE recomputes eligibility on the 16th of
each month, so names that listed in 2024 were not shortable in 2016. That makes
every measurement through `ssf_member_mask` an UPPER BOUND on what an SSF book
could have done. Used deliberately: a result that fails under the generous
version needs no historical reconstruction to be believed.

    python3 -m data.research.fno_eligibility            # names, bands, lots
    python3 -m data.research.fno_eligibility --demo     # self-check, no network
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from data.research.momentum_study import PIT_PANEL_ROOT, pit_notional_panel  # noqa: E402

MASTER = Path("research/data/reference_data/instruments.json")

# Index futures live in the same NSE_FO/FUT block and must not be counted as
# single-stock names. NIFTYFPI is an index too -- it maps to no equity entity,
# which is how the pit-panel join finds it rather than this list.
INDEX_UNDERLYINGS = frozenset({"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"})

# Public v3 historical candles need no token (CLAUDE.md, Move 1b). Only
# UNEXPIRED contracts are served, and only 3 expiries are listed at a time, so
# this reaches ~3 months of history per name -- enough to price a lot, nowhere
# near enough to backtest. Deeper history needs the token-gated
# expired-instruments API; see `expired_instruments.py`.
CANDLE_URL = "https://api.upstox.com/v3/historical-candle/{key}/days/1/{to}/{frm}"


def single_stock_futures(master: Path = MASTER) -> dict[str, int]:
    """`underlying -> lot_size` for every NSE single-stock future in the master.

    Lot size is taken from the NEAREST expiry, because NSE revises it at
    expiry and the near contract is what a book would actually trade.
    """
    rows = json.loads(master.read_text(encoding="utf-8"))["instruments"]
    lots: dict[str, tuple[int, int]] = {}
    for row in rows:
        if row.get("segment") != "NSE_FO" or row.get("type") != "FUT":
            continue
        underlying = row["symbol"].split(" FUT ", 1)[0].strip()
        if underlying in INDEX_UNDERLYINGS:
            continue
        expiry = int(row["expiry"])
        if underlying not in lots or expiry < lots[underlying][0]:
            lots[underlying] = (expiry, int(row["lot_size"]))
    return {name: lot for name, (_, lot) in sorted(lots.items())}


def ssf_columns(names: set[str], pit_root: Path = PIT_PANEL_ROOT) -> set[str]:
    """The `NSE_EQ_<first_isin>` panel columns for `names`.

    Goes through `entities.jsonl` rather than matching a symbol against a column,
    because a panel column is keyed by the entity's EARLIEST isin and an entity
    keeps its earliest SYMBOL too -- so a renamed name (ADANITRANS ->
    ADANIENSOL) is reachable only from the entity record.
    """
    columns: set[str] = set()
    for line in (pit_root / "entities.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entity_id = json.loads(line)["entity_id"]
        symbol, isin = entity_id.split(":", 1)
        if symbol in names:
            columns.add(f"NSE_EQ_{isin}")
    return columns


def ssf_member_mask(closes: pd.DataFrame, columns: set[str]) -> pd.DataFrame:
    """A `select_universe`-shaped boolean mask: SSF-eligible AND priced that session.

    The price condition is what keeps a name out of the book before it listed;
    without it a fixed name set asserts membership over sessions with no price.
    """
    mask = pd.DataFrame(False, index=closes.index, columns=closes.columns)
    present = [column for column in closes.columns if column in columns]
    if present:
        mask[present] = True
    return mask & closes.notna()


def turnover_bands(columns: set[str], pit_root: Path = PIT_PANEL_ROOT) -> Counter:
    """How the SSF names sit in the liquidity ranking the studies use."""
    notional = pit_notional_panel(pit_root)
    rank = notional.iloc[-126:].median().rank(ascending=False)
    bands: Counter = Counter()
    for column in notional.columns:
        if column not in columns or not np.isfinite(rank[column]):
            continue
        value = rank[column]
        bands["1-100" if value <= 100 else "101-200" if value <= 200
              else "201-500" if value <= 500 else "501+"] += 1
    return bands


def probe_lot_notional(
    lots: dict[str, int], master: Path = MASTER, rps: float = 1.0
) -> dict[str, float]:
    """`underlying -> lot_size x last close` from the tokenless public endpoint.

    One request per name at ~1 rps, to stay inside the 2,000-per-30-minutes quota
    the expired-instruments and candle endpoints share (CLAUDE.md, Phase 3).
    """
    rows = json.loads(master.read_text(encoding="utf-8"))["instruments"]
    near: dict[str, tuple[int, str]] = {}
    for row in rows:
        if row.get("segment") != "NSE_FO" or row.get("type") != "FUT":
            continue
        underlying = row["symbol"].split(" FUT ", 1)[0].strip()
        if underlying not in lots:
            continue
        expiry = int(row["expiry"])
        if underlying not in near or expiry < near[underlying][0]:
            near[underlying] = (expiry, row["instrument_key"])

    today = pd.Timestamp.today().normalize()
    url_to, url_from = today.strftime("%Y-%m-%d"), (today - pd.Timedelta(days=20)).strftime("%Y-%m-%d")
    out: dict[str, float] = {}
    for underlying, (_, key) in near.items():
        url = CANDLE_URL.format(key=urllib.parse.quote(key, safe=""), to=url_to, frm=url_from)
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            candles = json.loads(urllib.request.urlopen(request, timeout=20).read())
            candles = candles.get("data", {}).get("candles", [])
        except Exception:  # a single unserved contract must not abort the probe
            candles = []
        if candles:
            out[underlying] = float(lots[underlying]) * float(candles[0][4])
        time.sleep(1.0 / rps)
    return out


def report(pit_root: Path = PIT_PANEL_ROOT, master: Path = MASTER, probe: bool = True) -> None:
    lots = single_stock_futures(master)
    columns = ssf_columns(set(lots), pit_root)
    print(f"{len(lots)} NSE single-stock futures in the master; "
          f"{len(columns)} map to a pit_panel column")
    print(f"turnover-rank bands (trailing 126 sessions): {dict(turnover_bands(columns, pit_root))}")
    print("  -> the shortable set is NOT the top 200; it reaches into 201-500 "
          "and misses part of the top 200.")

    if not probe:
        return
    notional = probe_lot_notional(lots, master)
    values = np.array(sorted(notional.values()))
    print(f"\n{len(values)}/{len(lots)} contracts priced. ONE LOT of notional:")
    print(f"  min Rs{values[0]:,.0f}  median Rs{np.median(values):,.0f}  max Rs{values[-1]:,.0f}")
    for book in (5_000_000, 20_000_000, 50_000_000):
        print(f"  Rs{book:,} book -> at most {book / np.median(values):.0f} concurrent SSF legs "
              f"(A8 needs ~135)")


def demo() -> None:
    """Self-check. No network, no lake -- pins the two parsing rules that decide
    whether a name lands in the universe at all."""
    master = Path("/tmp/_fno_demo_master.json")
    master.write_text(json.dumps({"instruments": [
        # two expiries of one stock: the NEARER lot must win
        {"segment": "NSE_FO", "type": "FUT", "symbol": "RELIANCE FUT 29 SEP 26",
         "expiry": "200", "lot_size": 500},
        {"segment": "NSE_FO", "type": "FUT", "symbol": "RELIANCE FUT 27 OCT 26",
         "expiry": "300", "lot_size": 250},
        # an index future in the same block must not count as a single stock
        {"segment": "NSE_FO", "type": "FUT", "symbol": "BANKNIFTY FUT 27 OCT 26",
         "expiry": "300", "lot_size": 30},
        # options and cash rows must not leak in
        {"segment": "NSE_FO", "type": "CE", "symbol": "RELIANCE 29 SEP 26 1300 CE",
         "expiry": "200", "lot_size": 500},
        {"segment": "NSE_EQ", "type": "EQ", "symbol": "RELIANCE", "expiry": "", "lot_size": 1},
    ]}))
    lots = single_stock_futures(master)
    assert lots == {"RELIANCE": 500}, lots
    master.unlink()

    # A renamed name is reachable only from the entity record, whose symbol is
    # the EARLIEST one -- so asking for the current symbol must still miss it,
    # and asking for the earliest must find it under the earliest isin.
    pit = Path("/tmp/_fno_demo_pit")
    pit.mkdir(exist_ok=True)
    (pit / "entities.jsonl").write_text("\n".join(json.dumps(row) for row in [
        {"entity_id": "RELIANCE:INE002A01018"},
        {"entity_id": "ADANITRANS:INE931S01010"},
    ]))
    assert ssf_columns({"RELIANCE"}, pit) == {"NSE_EQ_INE002A01018"}
    assert ssf_columns({"ADANIENSOL"}, pit) == set(), "current symbol must not match"
    assert ssf_columns({"ADANITRANS"}, pit) == {"NSE_EQ_INE931S01010"}

    # The mask must be false where the name has no price, or a fixed name set
    # claims membership over sessions the company had not listed for.
    closes = pd.DataFrame(
        {"NSE_EQ_INE002A01018": [np.nan, 1.0, 2.0], "NSE_EQ_OTHER": [1.0, 1.0, 1.0]},
        index=pd.date_range("2020-01-01", periods=3),
    )
    mask = ssf_member_mask(closes, {"NSE_EQ_INE002A01018"})
    assert list(mask["NSE_EQ_INE002A01018"]) == [False, True, True], mask
    assert not mask["NSE_EQ_OTHER"].any()

    (pit / "entities.jsonl").unlink()
    pit.rmdir()
    print("demo OK")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--master", type=Path, default=MASTER)
    parser.add_argument("--no-probe", action="store_true",
                        help="skip the ~210 network requests that price one lot")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0
    report(args.pit_root, args.master, probe=not args.no_probe)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
