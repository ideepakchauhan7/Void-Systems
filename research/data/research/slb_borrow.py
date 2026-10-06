#!/usr/bin/env python3
"""Stock-borrow constraints for Indian cash-equity shorts (SLB).

A cash short held overnight in India must be covered by stock borrowed through
NSE's Securities Lending and Borrowing scheme. A short decided on day d is
executable only if, using information from sessions BEFORE d:

  1. the stock was SLB-eligible (SLB eligibility follows the F&O segment; a stock
     with executed SLB lending is eligible by definition);
  2. borrow was actually executed in a series whose repay date covers the
     expected holding period (the lending tenure);
  3. that quantity covers the intended position (realistic mode sizes down to
     it; conservative mode needs headroom and does not size down);
  4. the lending fee is known and below the configured annualised maximum;
  5. the position is within the liquidity limit (fraction of trailing ADV).

Otherwise no cash short is opened: the row is rejected and logged. A short whose
borrow reaches its repay date must be rolled over by a new borrow that passes the
same test, or it is closed (a forced exit). Nothing in this module can produce a
short without an open borrow behind it.

Data (`backfill`): NSE's daily SLB bhavcopy, archives/slbs/bhavcopy/
SLBM_BC_DDMMYYYY.DAT, archived from 2011: per stock and series, the repay date,
fee per share for the whole tenure, quantity lent and value. It records EXECUTED
lending only; quoted but unfilled supply is not archived, so "available
quantity" here is the quantity actually lent in a qualifying series in the
previous session. That is the strongest historical proof of usable borrow that
exists. Eligibility from F&O stock-futures membership is in the lake from 2019
only; before that, eligibility rests on executed lending.

Intraday cash shorts, opened and closed in one session, need no borrow and are
out of scope: every book this applies to holds overnight.

Modes: theoretical (every short allowed, no fee; research comparison only),
realistic (the official result), conservative (headroom, higher fees, any
incomplete data rejects). An `optimistic` sensitivity treats days with no SLB
file as borrowable at an assumed fee; it is reported separately, never as the
result.

    .venv/bin/python -m data.research.slb_borrow backfill --start 2015-06-01
    .venv/bin/python -m data.research.slb_borrow report       # A2 neutral 12-1, all modes
    .venv/bin/python -m data.research.slb_borrow --demo
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
import time
import zipfile
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bhavcopy_backfill import ARCHIVE, DEFAULT_ROOT as BHAVCOPY_ROOT, fetch, stored_days  # noqa: E402
from data.research.bhavcopy_backfill import parse as parse_bhavcopy, raw_path as bhavcopy_path  # noqa: E402
from data.research.india_costs import InstrumentClass, round_trip_bps  # noqa: E402

DEFAULT_ROOT = Path("research/data/lake/reference/slb")
FO_ROOT = Path("research/data/lake/reference/fo_bhavcopy")

# Reasons, in the order the checks run.
NOT_ELIGIBLE = "not_slb_eligible"
ELIGIBILITY_UNKNOWN = "slb_eligibility_unknown"
DATA_MISSING = "borrow_data_missing"          # UNKNOWN: no SLB file for the info date
NO_BORROW = "no_executed_borrow"
TENURE = "tenure_too_short"
FEE_UNKNOWN = "borrow_fee_unknown"
FEE_TOO_HIGH = "borrow_fee_above_max"
QUANTITY = "borrow_quantity_insufficient"
LIQUIDITY = "liquidity_limit"
LIQUIDITY_UNKNOWN = "liquidity_data_missing"
UNKNOWN_REASONS = {DATA_MISSING, ELIGIBILITY_UNKNOWN, LIQUIDITY_UNKNOWN}


# ----------------------------------------------------------------- configuration
@dataclass(frozen=True)
class BorrowConfig:
    mode: str = "realistic"                 # theoretical | realistic | conservative | optimistic
    expected_hold_days: int = 31            # calendar days the borrow must cover
    max_fee_annual_pct: float = 12.0        # reject borrow costlier than this, annualised
    availability_fraction: float = 1.0      # share of last session's executed lending we may claim
    headroom: float = 1.0                   # available must be >= headroom x intended (conservative)
    size_down: bool = True                  # realistic: take what is available; conservative: all or nothing
    fee_multiplier: float = 1.0             # applied to the charged and the tested fee
    max_adv_fraction: float = 0.10          # short notional <= this x trailing median traded value
    assumed_fee_annual_pct: float = 8.0     # optimistic sensitivity only, for days with no SLB file

    @staticmethod
    def for_mode(mode: str, **overrides) -> "BorrowConfig":
        base = {
            "theoretical": {},
            "realistic": {},
            "optimistic": {},
            "conservative": {"availability_fraction": 0.5, "headroom": 1.5, "size_down": False,
                             "fee_multiplier": 1.5, "max_fee_annual_pct": 8.0, "max_adv_fraction": 0.05},
        }
        if mode not in base:
            raise ValueError(f"unknown borrow mode {mode!r}")
        return BorrowConfig(mode=mode, **{**base[mode], **overrides})


# ----------------------------------------------------------------- borrow data
@dataclass(frozen=True)
class SeriesQuote:
    """One SLB series' executed lending on one session."""
    expiry: date            # repay date of the series
    fee_per_share: float    # rupees per share for the whole tenure (traded VWAP)
    quantity: float         # shares lent that session


@dataclass
class BorrowBook:
    """Borrow facts by session. `quotes[day]` is None when no SLB file exists for
    that day (UNKNOWN), else {name: [SeriesQuote]} (absent name = nothing lent).
    `eligible[day]` is None when eligibility for that day is unknown."""
    quotes: dict[pd.Timestamp, dict[str, list[SeriesQuote]] | None] = field(default_factory=dict)
    eligible: dict[pd.Timestamp, set[str] | None] = field(default_factory=dict)


@dataclass
class BorrowEvidence:
    data_known: bool
    eligible: bool | None
    series: list[SeriesQuote]


def evidence_before(book: BorrowBook, index: pd.DatetimeIndex, day: pd.Timestamp, name: str) -> BorrowEvidence:
    """Borrow evidence for a decision ON `day`: the previous session only. Nothing
    dated `day` or later is read."""
    pos = index.get_loc(day)
    if pos == 0:
        return BorrowEvidence(False, None, [])
    info = index[pos - 1]
    quotes = book.quotes.get(info)
    series = [] if quotes is None else list(quotes.get(name, []))
    listed = book.eligible.get(info)
    eligible = True if series else (None if listed is None else name in listed)
    return BorrowEvidence(quotes is not None, eligible, series)


# ----------------------------------------------------------------- the filter
@dataclass
class Rejection:
    date: str
    symbol: str
    intended_qty: int
    available_qty: float | None
    borrow_fee_annual_pct: float | None
    slb_eligible: bool | None
    reason: str
    intended_entry_price: float
    event: str                       # open | top_up | rollover
    estimated_opportunity_cost: float | None = None
    status: str = "REJECTED"         # REJECTED, or UNKNOWN when the data to decide was missing


@dataclass
class ConstrainedBook:
    mode: str
    positions: pd.DataFrame          # implemented notional (shorts capped by borrowed shares)
    borrowed_shares: pd.DataFrame    # shares under an open borrow at each close
    fees: pd.Series                  # borrow fees charged, rupees, by day
    rejections: list[Rejection]
    forced_exits: list[dict]
    borrows_opened: list[dict]
    attempts: int


def _annual_fee_pct(quote: SeriesQuote, price: float, day: pd.Timestamp, multiplier: float) -> float | None:
    tenure = (quote.expiry - day.date()).days
    if price <= 0 or tenure <= 0 or not math.isfinite(quote.fee_per_share):
        return None
    return quote.fee_per_share * multiplier / price * 365.0 / tenure * 100.0


def _try_borrow(cfg: BorrowConfig, ev: BorrowEvidence, day: pd.Timestamp, shares: int, price: float,
                adv: float | None) -> tuple[int, SeriesQuote | None, float | None, str | None, float | None]:
    """(granted shares, series, annual fee %, rejection reason, available qty)."""
    if cfg.mode == "theoretical":
        return shares, SeriesQuote(date.max, 0.0, float("inf")), 0.0, None, None
    if adv is None or not math.isfinite(adv):
        if cfg.mode == "conservative":
            return 0, None, None, LIQUIDITY_UNKNOWN, None
    elif shares * price > cfg.max_adv_fraction * adv:
        return 0, None, None, LIQUIDITY, None
    if not ev.data_known:
        if cfg.mode == "optimistic":
            tenure_end = (day + pd.Timedelta(days=cfg.expected_hold_days)).date()
            fee = cfg.assumed_fee_annual_pct / 100.0 * price * cfg.expected_hold_days / 365.0
            return shares, SeriesQuote(tenure_end, fee, float("inf")), cfg.assumed_fee_annual_pct, None, None
        return 0, None, None, DATA_MISSING, None
    if ev.eligible is None:
        return 0, None, None, ELIGIBILITY_UNKNOWN, None
    if not ev.eligible:
        return 0, None, None, NOT_ELIGIBLE, 0.0
    if not ev.series:
        return 0, None, None, NO_BORROW, 0.0
    due = day.date().toordinal() + cfg.expected_hold_days
    covering = [q for q in ev.series if q.expiry.toordinal() >= due]
    if not covering:
        return 0, None, None, TENURE, max(q.quantity for q in ev.series)
    priced = [(q, _annual_fee_pct(q, price, day, cfg.fee_multiplier)) for q in covering]
    if all(fee is None for _, fee in priced):
        return 0, None, None, FEE_UNKNOWN, max(q.quantity for q in covering)
    affordable = [(q, fee) for q, fee in priced if fee is not None and fee <= cfg.max_fee_annual_pct]
    if not affordable:
        best = min(fee for _, fee in priced if fee is not None)
        return 0, None, best, FEE_TOO_HIGH, max(q.quantity for q in covering)
    quote, fee = max(affordable, key=lambda item: (item[0].quantity, -item[1]))
    available = math.floor(quote.quantity * cfg.availability_fraction / cfg.headroom)
    if available <= 0:
        return 0, quote, fee, QUANTITY, quote.quantity
    if available < shares:
        if not cfg.size_down:
            return 0, quote, fee, QUANTITY, quote.quantity
        return available, quote, fee, QUANTITY, quote.quantity   # partial: granted, remainder rejected
    return shares, quote, fee, None, quote.quantity


def constrain_shorts(target: pd.DataFrame, prices: pd.DataFrame, book: BorrowBook, cfg: BorrowConfig,
                     adv: pd.DataFrame | None = None) -> ConstrainedBook:
    """Apply the borrow filter to a target book (notional; negative = short).

    Longs pass unchanged. Each short is held only as shares under an open borrow:
    opening, topping up and rolling over each need a borrow that passes the test.
    At a borrow's repay date the short is rolled or closed (forced exit)."""
    index = target.index
    positions = target.clip(lower=0.0).copy()
    held = pd.DataFrame(0, index=index, columns=target.columns, dtype=np.int64)
    fees = pd.Series(0.0, index=index)
    rejections: list[Rejection] = []
    forced: list[dict] = []
    opened: list[dict] = []
    attempts = 0
    open_borrow: dict[str, dict] = {}       # name -> {"shares": int, "expiry": date}

    def borrow(name: str, day: pd.Timestamp, shares: int, price: float, event: str) -> int:
        nonlocal attempts
        attempts += 1
        ev = evidence_before(book, index, day, name)
        a = None if adv is None else adv.at[day, name] if name in adv.columns else None
        granted, quote, fee, reason, available = _try_borrow(cfg, ev, day, shares, price, a)
        if reason is not None:
            rejections.append(Rejection(
                date=str(day.date()), symbol=name, intended_qty=shares - granted, available_qty=available,
                borrow_fee_annual_pct=None if fee is None else round(fee, 3), slb_eligible=ev.eligible,
                reason=reason, intended_entry_price=price, event=event,
                status="UNKNOWN" if reason in UNKNOWN_REASONS else "REJECTED"))
        if granted > 0:
            charge = granted * quote.fee_per_share * (cfg.fee_multiplier if cfg.mode != "theoretical" else 0.0)
            fees.at[day] += charge
            opened.append({"date": str(day.date()), "symbol": name, "shares": granted, "event": event,
                           "expiry": str(quote.expiry), "fee_rupees": charge, "fee_annual_pct": fee})
        return granted

    T, P = target.to_numpy(), prices.to_numpy()
    columns = list(target.columns)
    for i, day in enumerate(index):
        active = set(np.nonzero(T[i] < 0)[0]) | {columns.index(n) for n in open_borrow}
        for j in sorted(active):
            name, want, price = columns[j], T[i, j], P[i, j]
            state = open_borrow.get(name)
            if not (want < 0) or not (price > 0):
                if state:                                   # covered: return the borrow
                    open_borrow.pop(name)
                continue
            # Shares are set when the target changes (a rebalance) and held between
            # them, so price drift alone never triggers a trade or a borrow. A short
            # rejected at its rebalance stays rejected until the next one: retrying
            # daily would enter late and change the strategy being measured.
            changed = i == 0 or T[i - 1, j] != want
            if state is None and not changed:
                continue
            shares_wanted = int(abs(want) // price) if changed else state["shares"]
            if state and day.date() >= state["expiry"]:
                renewed = borrow(name, day, min(state["shares"], shares_wanted), price, "rollover")
                if renewed == 0:
                    forced.append({"date": str(day.date()), "symbol": name, "shares": state["shares"],
                                   "reason": "borrow_expired_no_rollover"})
                    open_borrow.pop(name)
                    state = None
                    if not changed:
                        shares_wanted = 0                   # a failed rollover is not retried as a new open
                else:
                    if renewed < state["shares"]:
                        forced.append({"date": str(day.date()), "symbol": name,
                                       "shares": state["shares"] - renewed, "reason": "partial_rollover"})
                    state = open_borrow[name] = {"shares": renewed, "expiry": _expiry_of_last(opened, name)}
                    if not changed:
                        shares_wanted = renewed
            have = state["shares"] if state else 0
            if shares_wanted > have:
                extra = borrow(name, day, shares_wanted - have, price, "top_up" if have else "open")
                if extra:
                    expiry = _expiry_of_last(opened, name)
                    expiry = min(expiry, state["expiry"]) if state else expiry
                    state = open_borrow[name] = {"shares": have + extra, "expiry": expiry}
            elif state and shares_wanted < have:            # partial cover returns surplus borrow
                state["shares"] = shares_wanted
            shares = min(shares_wanted, state["shares"]) if state else 0
            if shares:
                positions.iat[i, j] = -shares * price
                held.iat[i, j] = shares
            else:
                positions.iat[i, j] = 0.0
    _assert_no_naked_short(positions, held)
    return ConstrainedBook(cfg.mode, positions, held, fees, rejections, forced, opened, attempts)


def _expiry_of_last(opened: list[dict], name: str) -> date:
    last = next(o for o in reversed(opened) if o["symbol"] == name)
    return date.fromisoformat(last["expiry"]) if last["expiry"] != str(date.max) else date.max


def _assert_no_naked_short(positions: pd.DataFrame, held: pd.DataFrame) -> None:
    naked = (positions < 0) & (held <= 0)
    if naked.to_numpy().any():
        day, name = next((d, n) for d, row in naked.iterrows() for n in row.index[row.to_numpy()])
        raise AssertionError(f"naked short: {name} on {day} has no borrowed shares")


# ----------------------------------------------------------------- P&L and report
DELIVERY_SIDE_RATE = round_trip_bps(1_000_000, InstrumentClass.EQUITY_DELIVERY) / 2.0 / 1e4


def leg_pnl(positions: pd.DataFrame, prices: pd.DataFrame,
            shares: pd.DataFrame | None = None) -> tuple[pd.Series, pd.Series]:
    """(gross P&L, trading cost) by day. A position at close d earns d -> d+1.
    Cost is charged at the delivery rate on traded notional: share changes x price
    for a share-held leg, notional changes for a constant-notional one."""
    returns = prices.pct_change(fill_method=None).fillna(0.0)
    gross = (positions.shift(1).fillna(0.0) * returns).sum(axis=1)
    if shares is None:
        traded = positions.diff().fillna(positions).abs()
    else:
        traded = shares.diff().fillna(shares).abs() * prices.fillna(0.0)
    return gross, traded.sum(axis=1) * DELIVERY_SIDE_RATE


def opportunity_costs(rejections: list[Rejection], prices: pd.DataFrame, hold_sessions: int) -> None:
    """Short P&L the rejected quantity would have earned over the hold. Uses
    future prices, so it is filled in after the run and never read by it."""
    index = prices.index
    for r in rejections:
        day = pd.Timestamp(r.date)
        pos = index.get_loc(day)
        end = index[min(pos + hold_sessions, len(index) - 1)]
        exit_price = prices.at[end, r.symbol]
        if math.isfinite(exit_price) and r.intended_entry_price > 0:
            r.estimated_opportunity_cost = round(r.intended_qty * (r.intended_entry_price - exit_price), 2)


def summarize(theoretical: ConstrainedBook, books: list[ConstrainedBook], prices: pd.DataFrame,
              capital: float) -> dict:
    years = max((prices.index[-1] - prices.index[0]).days / 365.25, 1e-9)
    long_gross, long_cost = leg_pnl(theoretical.positions.clip(lower=0.0), prices)

    def short(book: ConstrainedBook) -> dict:
        pos = book.positions.clip(upper=0.0)
        gross, cost = leg_pnl(pos, prices, book.borrowed_shares)
        net = gross.sum() - cost.sum() - book.fees.sum()
        new = [r for r in book.rejections]
        by_reason: dict[str, int] = {}
        for r in new:
            by_reason[r.reason] = by_reason.get(r.reason, 0) + 1
        fees_pct = [o["fee_annual_pct"] for o in book.borrows_opened if o["fee_annual_pct"] is not None]
        return {
            "mode": book.mode,
            "short_pnl_gross": round(gross.sum(), 2),
            "trading_cost": round(cost.sum(), 2),
            "borrow_fees": round(book.fees.sum(), 2),
            "short_pnl_net": round(net, 2),
            "short_pnl_net_pct_capital_per_year": round(net / capital / years * 100, 3),
            "borrow_cost_pct_of_gross_short_pnl": (round(book.fees.sum() / gross.sum() * 100, 2)
                                                   if gross.sum() > 0 else None),
            "borrow_attempts": book.attempts,
            "rejected": sum(1 for r in new if r.status == "REJECTED"),
            "unknown_missing_data": sum(1 for r in new if r.status == "UNKNOWN"),
            "rejected_pct_of_attempts": round(len(new) / book.attempts * 100, 2) if book.attempts else None,
            "rejections_by_reason": by_reason,
            "avg_borrow_fee_annual_pct": round(float(np.mean(fees_pct)), 3) if fees_pct else None,
            "forced_exits_or_failed_rollovers": len(book.forced_exits),
            "mean_short_exposure": round(float(-pos.sum(axis=1).mean()), 2),
            "estimated_opportunity_cost_of_rejections": round(sum(
                r.estimated_opportunity_cost or 0.0 for r in new), 2),
        }

    rows = [short(theoretical)] + [short(b) for b in books]
    base = rows[0]
    for row in rows[1:]:
        row["pnl_lost_vs_theoretical"] = round(base["short_pnl_net"] - row["short_pnl_net"], 2)
        row["short_exposure_implemented_pct"] = (round(row["mean_short_exposure"] / base["mean_short_exposure"] * 100, 2)
                                                 if base["mean_short_exposure"] else None)
    return {
        "years": round(years, 2),
        "capital": capital,
        "long_leg": {"pnl_gross": round(long_gross.sum(), 2), "trading_cost": round(long_cost.sum(), 2),
                     "pnl_net": round(long_gross.sum() - long_cost.sum(), 2),
                     "pnl_net_pct_capital_per_year": round((long_gross.sum() - long_cost.sum()) / capital / years * 100, 3)},
        "short_leg": {row["mode"]: row for row in rows},
        "official_mode": "realistic",
        "instrument": "cash equity short through NSE SLB only (no futures or options fallback)",
        "availability_basis": "previous session's executed SLB lending in a series covering the hold",
    }


# ----------------------------------------------------------------- data: SLB bhavcopy
def slb_url(day: date) -> str:
    return f"{ARCHIVE}/archives/slbs/bhavcopy/SLBM_BC_{day:%d%m%Y}.DAT"


def raw_path(root: Path, day: date) -> Path:
    return root / "raw" / f"{day:%Y}" / f"SLBM_BC_{day:%d%m%Y}.DAT"


def parse(payload: bytes) -> Iterable[dict]:
    """Rows: symbol, series, repay date, fee VWAP (value/qty, else close), quantity."""
    for line in payload.decode("latin-1").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 17:
            continue
        try:
            expiry = datetime.strptime(parts[3], "%d-%b-%Y").date()
            close, qty, value = float(parts[9]), float(parts[11]), float(parts[12])
        except ValueError:
            continue
        if qty <= 0:
            continue
        yield {"symbol": parts[1], "series": parts[2], "expiry": expiry,
               "fee_per_share": value / qty if value > 0 else close, "quantity": qty}


def backfill(days: list[date], root: Path = DEFAULT_ROOT, rps: float = 2.0) -> tuple[int, int, list[date]]:
    fetched = cached = 0
    missing: list[date] = []
    for day in days:
        path = raw_path(root, day)
        if path.exists():
            cached += 1
            continue
        try:
            payload = fetch(slb_url(day))
        except Exception as exc:                 # one dead day must not end the run; a rerun retries it
            print(f"{day}: {type(exc).__name__}: {exc}", flush=True)
            payload = None
        if payload:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
            fetched += 1
        else:
            missing.append(day)
        time.sleep(1.0 / rps)
    return fetched, cached, missing


def fo_stock_symbols(day: date, root: Path = FO_ROOT) -> set[str] | None:
    """Symbols with single-stock futures that session, or None if no F&O file."""
    path = root / "raw" / f"{day:%Y}" / f"fo_{day:%Y%m%d}.zip"
    if not path.exists():
        return None
    with zipfile.ZipFile(path) as archive:
        rows = csv.DictReader(io.StringIO(archive.read(archive.namelist()[0]).decode("utf-8-sig")))
        return {(r.get("TckrSymb") or r.get("SYMBOL") or "").strip() for r in rows
                if (r.get("FinInstrmTp") or r.get("INSTRUMENT") or "").strip() in ("STF", "FUTSTK")}


def build_book(index: pd.DatetimeIndex, columns: list[str], isin_alias: dict[str, str],
               root: Path = DEFAULT_ROOT, fo_root: Path = FO_ROOT) -> BorrowBook:
    """Borrow facts per session keyed by panel column (NSE_EQ_<ISIN>), mapped from
    symbols through the same session's bhavcopy."""
    wanted = set(columns)
    book = BorrowBook()
    for stamp in index:
        day = stamp.date()
        bhav = bhavcopy_path(BHAVCOPY_ROOT, day)
        slb = raw_path(root, day)
        if not bhav.exists():
            book.quotes[stamp], book.eligible[stamp] = None, None
            continue
        column_of = {}
        for r in parse_bhavcopy(bhav.read_bytes(), day, series=("EQ", "BE", "BZ")):
            column = isin_alias.get(f"NSE_EQ_{r['isin']}")
            if column in wanted:
                column_of[r["symbol"]] = column
        if slb.exists():
            quotes: dict[str, list[SeriesQuote]] = {}
            for r in parse(slb.read_bytes()):
                column = column_of.get(r["symbol"])
                if column:
                    quotes.setdefault(column, []).append(
                        SeriesQuote(r["expiry"], r["fee_per_share"], r["quantity"]))
            book.quotes[stamp] = quotes
        else:
            book.quotes[stamp] = None
        symbols = fo_stock_symbols(day, fo_root)
        book.eligible[stamp] = None if symbols is None else {column_of[s] for s in symbols if s in column_of}
    return book


# ----------------------------------------------------------------- report: A2 neutral 12-1
def report(args: argparse.Namespace) -> int:
    from data.research.liquid_universe import UniverseParams, select_universe
    from data.research.momentum_signal import MomentumParams, momentum_positions
    from data.research.momentum_study import (PIT_PANEL_ROOT, _pit_entity_maps, load_closes_pit,
                                              pit_notional_panel, rebalance_dates)

    closes, _ = load_closes_pit(PIT_PANEL_ROOT, end=args.end_date)
    notional = pit_notional_panel(PIT_PANEL_ROOT, end=args.end_date)
    membership = select_universe(notional, UniverseParams(target_size=500))
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index) if bool(membership.loc[d].any())])
    params = MomentumParams(formation_months=12, skip_months=1, construction="quintile", leg="neutral",
                            gross_notional=args.capital)
    target = momentum_positions(closes, membership, rebalances, params)
    target = target.loc[:, (target != 0).any()]
    prices = closes[target.columns]
    adv = notional.reindex(index=closes.index, columns=target.columns).rolling(21, min_periods=15) \
        .median().shift(1)
    _, isin_alias = _pit_entity_maps(PIT_PANEL_ROOT)
    print(f"A2 neutral 12-1 quintile, INR {args.capital:,.0f}: {target.shape[1]} names, "
          f"{len(rebalances)} rebalances; building borrow book ...", flush=True)
    book = build_book(prices.index, list(prices.columns), isin_alias, args.root)
    known = sum(q is not None for q in book.quotes.values())
    print(f"SLB files for {known} of {len(book.quotes)} sessions", flush=True)

    runs = {mode: constrain_shorts(target, prices, book, BorrowConfig.for_mode(mode), adv)
            for mode in ("theoretical", "realistic", "conservative", "optimistic")}
    for run in runs.values():
        opportunity_costs(run.rejections, prices, hold_sessions=21)
    result = summarize(runs["theoretical"], [runs["realistic"], runs["conservative"]], prices, args.capital)
    result["sensitivity_optimistic_missing_data_borrowable"] = summarize(
        runs["theoretical"], [runs["optimistic"]], prices, args.capital)["short_leg"]["optimistic"]
    result["cell"] = "A2 dollar-neutral 12-1 quintile (momentum_signal.momentum_positions), pit_panel"
    result["end_date"] = args.end_date
    result["configs"] = {m: asdict(BorrowConfig.for_mode(m)) for m in runs}

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(result, indent=2, default=str))
    for mode in ("realistic", "conservative"):
        with open(out / f"rejections_{mode}.csv", "w", newline="") as handle:
            writer = csv.DictWriter(handle, list(asdict(runs[mode].rejections[0]).keys())
                                    if runs[mode].rejections else ["date"])
            writer.writeheader()
            writer.writerows(asdict(r) for r in runs[mode].rejections)
        (out / f"forced_exits_{mode}.json").write_text(json.dumps(runs[mode].forced_exits, indent=1))
    print(json.dumps({k: result[k] for k in ("years", "long_leg", "short_leg")}, indent=2))
    return 0


# ----------------------------------------------------------------- self-check
def demo() -> None:
    line = (b"RELIANCE INDUSTRIES LTD       ,RELIANCE  ,XN,03-NOV-2026,N,0000000.30,0000000.30,"
            b"0000000.45,0000000.30,0000000.45,    ,          1500,            651.85,0000000.45,"
            b"0000000.19,30-SEP-2026,       4\n")
    rows = list(parse(line))
    assert rows[0]["symbol"] == "RELIANCE" and rows[0]["quantity"] == 1500
    assert abs(rows[0]["fee_per_share"] - 651.85 / 1500) < 1e-9 and rows[0]["expiry"] == date(2026, 11, 3)
    print("slb_borrow demo: ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--demo", action="store_true")
    sub = parser.add_subparsers(dest="command")
    b = sub.add_parser("backfill")
    b.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    b.add_argument("--start", type=date.fromisoformat, default=date(2015, 1, 1))
    b.add_argument("--end", type=date.fromisoformat, default=date.today())
    b.add_argument("--rps", type=float, default=2.0)
    r = sub.add_parser("report")
    r.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    r.add_argument("--capital", type=float, default=5_000_000.0)
    r.add_argument("--end-date", default="2026-09-16")
    r.add_argument("--out-dir", default=f"intelligence/agents/reports/slb_borrow_{date.today():%Y%m%d}")
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0
    if args.command == "backfill":
        days = [d for d in stored_days(BHAVCOPY_ROOT) if args.start <= d <= args.end]
        print(f"{len(days)} bhavcopy trading days {days[0]} .. {days[-1]}", flush=True)
        fetched, cached, missing = backfill(days, args.root, args.rps)
        print(f"fetched {fetched}, cached {cached}, missing {len(missing)}: {[str(d) for d in missing[:20]]}")
        return 0
    if args.command == "report":
        return report(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
