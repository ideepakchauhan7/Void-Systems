"""Views 8 CHAIN and 9 LIQUIDITY for the desk terminal (MFT-225). Formatting only:
every number comes from MarketDataFetcher.data, computed off the render path.

Honesty rules (spec § 4): missing is N/A with a reason, never 0; spreads are
"bps of premium"; calls and puts are never pooled; red/green mean book side or
sign only; every snapshot panel carries the not-a-measurement banner, and the
cross-day distribution carries its sample size and "not evidence".
"""
from __future__ import annotations

import time
from typing import Any

from rich import box
from rich.console import Group
from rich.table import Table
from rich.text import Text

from ops.monitoring.market_data import ASSUMED_HALF_SPREAD_BPS, sparkline

NA = "N/A"
PANEL = "on grey3"


def _f(value: float | None, fmt: str = "{:,.1f}") -> str:
    return NA if value is None else fmt.format(value)


def banner(md: dict[str, Any]) -> Text:
    n = (md.get("sessions") or {}).get("n")
    return Text(f"LIVE SNAPSHOT · descriptive · not a spread measurement · sessions recorded: "
                f"{NA if n is None else n} (MFT-223, log 143/144)", style="grey50", no_wrap=True, overflow="ellipsis")


def source_title(name: str, md: dict[str, Any], errors: dict[str, Any], item: str) -> str:
    health = md.get("md_health") or {}
    feed = health.get("last_feed") or NA
    err = errors.get(item)
    if md.get("paused"):
        return f"{name} · {md['paused']}"
    feed = feed if health.get("last_feed") else "N/A (no ticks in 60 s)"
    return f"{name} · src recorder/CH · feed {feed}" + (f" · [{err[:60]}]" if err else "")


def empty_reason(md: dict[str, Any], errors: dict[str, Any]) -> Text:
    if md.get("paused"):
        return Text(md["paused"], style="yellow")
    err = errors.get("subs")
    if err:
        return Text(f"ClickHouse: {err}", style="red")
    if not md.get("subs"):
        return Text("No subscriptions recorded yet (the recorder writes them at 09:14; see REC chip).", style="grey50")
    return Text("waiting for the first snapshot", style="grey50")


def _k(value: float | None) -> str:
    """Lots, compact: 950 / 50.4k / 1.2M."""
    if value is None:
        return NA
    a = abs(value)
    sign = "-" if value < 0 else ""
    return f"{sign}{a / 1e6:.1f}M" if a >= 1e6 else f"{sign}{a / 1e3:.1f}k" if a >= 1e4 else f"{value:,.0f}"


def _delta(value: float | None) -> str:
    return NA if value is None else f"{value:+.2f}".replace("0.", ".")


def side_cells(side: dict[str, Any], wide: bool) -> list[Any]:
    """OI IV Δ BID ASK HS (+ ΔOI VOL BIDL ASKL when wide). Grey when older than 5 s.
    A side with no tick shows N/A in every cell (the reason is in the footnote)."""
    n = 10 if wide else 6
    state = side.get("state")
    if state not in ("ok", "crossed", "empty"):   # "no tick": nothing this session
        return [Text(NA, style="grey50")] * n
    stale = (side.get("age") or 0) > 5
    style = "grey50" if stale else "white"
    cells = [Text(_k(side.get("oi_lots")), style=style), Text(_f(side.get("iv") and side["iv"] * 100), style=style),
             Text(_delta(side.get("delta")), style=style),
             Text(_f(side.get("bid"), "{:,.2f}"), style="grey50" if stale else "green"),
             Text(_f(side.get("ask"), "{:,.2f}"), style="grey50" if stale else "red"),
             Text("crossed" if state == "crossed" else "empty" if state == "empty" else _f(side.get("hs_bps")),
                  style="yellow" if state in ("crossed", "empty") else style)]
    if wide:
        cells += [Text(_k(side.get("d_oi_lots")) if side.get("d_oi_lots") is None
                       else ("+" if side["d_oi_lots"] > 0 else "") + _k(side["d_oi_lots"]), style=style),
                  Text(_k(side.get("vol_lots")), style=style), Text(_k(side.get("bid_lots")), style=style),
                  Text(_k(side.get("ask_lots")), style=style)]
    return cells


CHAIN_COLUMNS = (("OI", 6), ("IV", 5), ("Δ", 5), ("BID", 8), ("ASK", 8), ("HS", 5))
WIDE_COLUMNS = (("ΔOI", 6), ("VOL", 6), ("BIDL", 5), ("ASKL", 5))


def render_chain(md: dict[str, Any], errors: dict[str, Any], selected: int | None, side: str, wide: bool,
                 max_rows: int) -> tuple[Any, str]:
    chain = md.get("chain")
    if not chain:
        return empty_reason(md, errors), "CHAIN"
    cols = CHAIN_COLUMNS + (WIDE_COLUMNS if wide else ())
    table = Table(box=box.SIMPLE_HEAD, header_style="grey62", style=PANEL, pad_edge=False, show_edge=False,
                  expand=True, padding=(0, 1), collapse_padding=True)
    for name, _ in reversed(cols):
        table.add_column(name, justify="right", no_wrap=True)
    table.add_column("STRIKE", justify="center", no_wrap=True)
    for name, _ in cols:
        table.add_column(name, justify="right", no_wrap=True)
    rows = chain["rows"]
    if len(rows) > max_rows:   # keep the ATM (or the selection) in view on small terminals
        centre = selected if selected is not None else next((i for i, r in enumerate(rows) if r["atm"]), len(rows) // 2)
        lo = max(0, min(len(rows) - max_rows, centre - max_rows // 2))
        rows = rows[lo:lo + max_rows]
    for r in rows:
        strike = Text(f"{r['strike']:,.0f}" + ("•" if r["d30"] else " "),
                      style="reverse bold" if r["atm"] else "bold white")
        ce, pe = side_cells(r["ce"], wide), side_cells(r["pe"], wide)
        chosen = selected is not None and chain["rows"].index(r) == selected
        table.add_row(*reversed(ce), strike, *pe, style="on grey23" if chosen else None)
    fut, spot = chain.get("fut"), chain.get("spot")
    basis = f"fut {fut:,.1f} ({fut - spot:+,.1f})" if fut and spot else "fut N/A (not subscribed)"
    ages = [r[k]["age"] for r in chain["rows"] for k in ("ce", "pe") if r[k].get("age") is not None]
    oldest = f" · STALE books up to {max(ages):,.0f}s old" if ages and max(ages) > 5 else ""
    title = (f"CHAIN {chain['position'] + 1}/{chain['count']} · {chain['underlying']} {chain['expiry']} {chain['set']}{oldest} · "
             f"spot {_f(spot, '{:,.2f}')} @{chain.get('spot_ts') or NA} · {basis} · DTE {chain['dte']:.2f} · "
             f"step {_f(chain.get('step'), '{:,.0f}')}")
    ivs = chain.get("iv_smile") or []
    smile = Text("IV smile (Upstox IV, model undisclosed)  CE ", style="grey62", no_wrap=True, overflow="ellipsis")
    smile.append(sparkline([c and c * 100 for _, c, _ in ivs]) or NA, style="white")
    smile.append("  PE ", style="grey62")
    smile.append(sparkline([p and p * 100 for _, _, p in ivs]) or NA, style="white")
    real = [v for _, c, p in ivs for v in (c, p) if v]
    if real:
        smile.append(f"  {min(real) * 100:.1f}–{max(real) * 100:.1f}%", style="grey62")
    note = Text(f"CALLS ← strike → PUTS · selected side {side} · OI/VOL in lots · HS half-spread, bps of premium · "
                "• 30 levels recorded · grey = book older than 5 s · N/A = no tick this session · "
                "steps from spot, not forward",
                style="grey50", no_wrap=True, overflow="ellipsis")
    return Group(table, smile, note, banner(md)), title


def render_ladder(md: dict[str, Any], depth: int) -> tuple[Any, str]:
    ladder = md.get("ladder")
    if not ladder:
        return Text("no book yet for the selected contract", style="grey50"), "LADDER"
    label, book = ladder.get("label") or {}, ladder["book"]
    age = time.time() - book["ts_epoch"]
    table = Table(box=box.SIMPLE_HEAD, header_style="grey62", style=PANEL, pad_edge=False, expand=True,
                  show_edge=False)
    for h in ("CUM", "LOTS", "BID", "ASK", "LOTS", "CUM"):
        table.add_column(h, justify="right", no_wrap=True)
    marks = ladder["marks"]
    rows = ladder["rows"]
    for i, r in enumerate(rows[:depth]):
        bm = "".join(f"◆{n}" for n, at in marks["bid"].items() if at == i)
        am = "".join(f"◆{n}" for n, at in marks["ask"].items() if at == i)
        table.add_row(f"{bm} {r['bid_cum']:,.1f}" if bm else f"{r['bid_cum']:,.1f}", f"{r['bid_lots']:,.1f}",
                      Text(_f(r["bid"], "{:,.2f}"), style="green"), Text(_f(r["ask"], "{:,.2f}"), style="red"),
                      f"{r['ask_lots']:,.1f}", f"{r['ask_cum']:,.1f} {am}" if am else f"{r['ask_cum']:,.1f}")
    more = Text(f"+{len(rows) - depth} more levels" if len(rows) > depth else "", style="grey50")
    curve = [Text("cost bps of mid · lots " +
                  " ".join(f"{n:>5}" for n, _, _ in ladder["curve"]), style="grey62", no_wrap=True, overflow="ellipsis")]
    for name, pick in (("buy ", 1), ("sell", 2)):
        curve.append(Text(f"{name:<23}" + " ".join(f"{('thin' if c[pick] is None else _f(c[pick])):>5}"
                                                   for c in ladder["curve"]), no_wrap=True, overflow="ellipsis"))
    title = (f"LADDER · {label.get('underlying', '')} {label.get('expiry', '')} "
             f"{_f(label.get('strike'), '{:,.0f}')} {label.get('option_type', '')}")
    facts = Text(f"{ladder['levels']} of {30 if book['mode'] == 'full_d30' else 5} levels · mid {_f(ladder['mid'], '{:,.2f}')} · "
                 f"HS {_f(ladder['hs_bps'])} bps of premium · imbalance top-5 {_f(ladder['imbalance'], '{:+.2f}')} "
                 f"(not a signal) · Δ {_delta(book['delta'] or None)} · IV {_f(book['iv'] and book['iv'] * 100)}% · "
                 f"feed {book['ts']} ({age:,.0f}s{' STALE' if age > 5 else ''}) · displayed depth only, "
                 f"no queue/refill/impact · our orders N/A (the engine holds no option orders)",
                 style="yellow" if age > 5 else "grey62", no_wrap=False)
    # Summary first: on a short panel the crop takes the DEEPEST levels, never the costs or the banner.
    return Group(facts, *curve, banner(md), table, more), title


SHORT_SET = {"nifty_weekly": "NF-W", "nifty_monthly": "NF-M", "banknifty_monthly": "BNF-M"}


def render_recorder(md: dict[str, Any], errors: dict[str, Any]) -> Any:
    beat = md.get("heartbeat") or {}
    health = md.get("md_health") or {}
    sessions = md.get("sessions") or {}
    err = next((v for v in errors.values() if v), None)
    one = Text(no_wrap=True, overflow="ellipsis")
    one.append(f"state {beat.get('state', NA)} · keys live (60s) {health.get('keys_live', NA)}/{health.get('subscribed', NA)} · "
               f"ticks/s {_f(health.get('ticks_per_s'), '{:,.0f}')} · last feed {health.get('last_feed') or NA} · "
               f"heartbeat {str(beat.get('updated', NA))[11:19]}", style="white")
    two = Text(no_wrap=True, overflow="ellipsis")
    two.append(f"rows {int(beat.get('rows') or 0):,} · reconnects {beat.get('reconnects', NA)} · db errors "
               f"{beat.get('db_errors', NA)} · disk free {beat.get('free_gb', NA)} GB · sessions recorded "
               f"{sessions.get('n', NA)}" + (f" ({sessions.get('first')} → {sessions.get('last')})" if sessions.get("n") else ""),
               style="white")
    two.append(f" · CH: {err[:50]}" if err else "", style="red")
    return Group(one, two)


def render_atm_now(md: dict[str, Any]) -> Any:
    table = Table(box=box.SIMPLE_HEAD, header_style="grey62", style=PANEL, pad_edge=False, expand=True,
                  show_edge=False, collapse_padding=True, padding=(0, 1))
    for h in ("SET", "T", "STRIKE", "HS", "BUY1", "BUY5", "BUY13", "SELL1", "SELL5", "SELL13", "LVL", "AGE"):
        table.add_column(h, justify="left" if h in ("SET", "T") else "right", no_wrap=True)
    rows = md.get("atm_now") or []
    for a in rows:
        name = SHORT_SET.get(a["set"], a["set"])
        if "hs_bps" not in a:
            table.add_row(name, a["type"], f"{a['strike']:,.0f}", "no book", *[""] * 8)
            continue
        stale = a["age"] > 5
        cells = [_f(a["hs_bps"])] + [("thin" if v is None else _f(v)) for v in a["buy"] + a["sell"]]
        table.add_row(name, a["type"], f"{a['strike']:,.0f}", *cells, str(a["levels"]),
                      Text(f"{a['age']:,.0f}s", style="yellow" if stale else "grey62"),
                      style="grey50" if stale else None)
    return table if rows else Text("ATM books: waiting for spot and books", style="grey50")


def render_spark(md: dict[str, Any], compact: bool = False) -> Any:
    series_by_set = md.get("spark") or {}
    if not any(series_by_set.values()):
        return Text("today's ATM half-spread: waiting for data", style="grey50")
    if compact:   # one line on small terminals
        line = Text("TODAY ATM HS (bps of premium, 5-min) ", style="grey62", no_wrap=True, overflow="ellipsis")
        for name, series in series_by_set.items():
            values = [v for _, v in series]
            real = [v for v in values if v is not None]
            line.append(f"{SHORT_SET.get(name, name)} ", style="grey62")
            line.append(sparkline(values[-20:]) or NA, style="cyan")
            line.append(f" {real[-1]:.1f}  " if real else " N/A  ", style="white")
        return line
    lines = []
    for name, series in series_by_set.items():
        values = [v for _, v in series]
        real = [v for v in values if v is not None]
        line = Text(f"{name:<18}", style="grey62", no_wrap=True, overflow="ellipsis")
        line.append(sparkline(values) or NA, style="cyan")
        if real:
            line.append(f"  last {real[-1]:.1f}  min {min(real):.1f}  max {max(real):.1f} bps · "
                        f"{series[0][0][11:16]}–{series[-1][0][11:16]} · 5-min buckets", style="grey62")
        lines.append(line)
    lines.append(Text("ATM half-spread through TODAY only (mean of CE and PE at the strike nearest each bucket's spot)",
                      style="grey50", no_wrap=True, overflow="ellipsis"))
    return Group(*lines)


def render_distribution(md: dict[str, Any], max_rows: int = 999) -> tuple[Any, str]:
    """Cross-day medians from spread_daily. The NOT-EVIDENCE caption comes FIRST so a
    small terminal can never crop it away while still showing the numbers."""
    rows = md.get("daily") or []
    sessions = md.get("sessions") or {}
    n = sessions.get("n")
    caption = Text(f"NOT EVIDENCE until the MFT-223 checks pass · {NA if n is None else n} recorded "
                   f"session{'' if n == 1 else 's'}"
                   + (f" ({sessions.get('first')} → {sessions.get('last')})" if sessions.get("n") else "")
                   + f" · medians of each day's per-minute median · every option study so far assumed "
                     f"{ASSUMED_HALF_SPREAD_BPS} bps", style="bold yellow")
    table = Table(box=box.SIMPLE_HEAD, header_style="grey62", style=PANEL, pad_edge=False, expand=True,
                  show_edge=False, collapse_padding=True, padding=(0, 1))
    for h in ("SET", "T", "BUCKET", "DAYS", "MIN", "MEDIAN HS", "DAY RANGE", "BUY5", "BUY13", f"÷{ASSUMED_HALF_SPREAD_BPS}"):
        table.add_column(h, justify="left" if h in ("SET", "T", "BUCKET") else "right", no_wrap=True)
    shown = rows[:max_rows]
    for r in shown:
        ratio = r["median_hs"] / ASSUMED_HALF_SPREAD_BPS if r["median_hs"] else None
        table.add_row(SHORT_SET.get(r["set"], r["set"]), r["type"], r["bucket"].split("_", 1)[-1], str(r["days"]),
                      f"{int(r['minutes']):,}", _f(r["median_hs"]), f"{_f(r['min_day_hs'])}–{_f(r['max_day_hs'])}",
                      _f(r["buy5"]), _f(r["buy13"]), _f(ratio, "{:.2f}x"))
    more = Text(f"+{len(rows) - len(shown)} more rows (enlarge, or Metabase 'Spread by moneyness')"
                if len(rows) > len(shown) else "", style="grey50")
    body = Group(caption, table, more) if rows else Group(caption, Text(
        "No summarised sessions yet: the recorder writes spread_daily after each full session "
        "(quote_recorder.py summarize).", style="grey50"))
    return body, "SPREAD DISTRIBUTION ACROSS RECORDED DAYS (bps of premium)"
