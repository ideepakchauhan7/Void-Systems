"""Desk-level readings for the terminal (MFT-163): the market clock, the token's
remaining life, the MFT-102 campaign scoreboard, rebalance progress, book
concentration, execution quality, the forward benchmark, control actions and
alert acknowledgements.

Pure functions over files the engine and the agents already write. Nothing here
calls the engine or the broker. Anything that cannot be measured is None, never 0.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# ── market clock: mirrors IndiaSessionManager for NSE cash (session_manager.h) ──
CASH_EVENTS = (  # (IST hh:mm, phase that starts then)
    ("09:00", "PRE-OPEN"), ("09:08", "PRE-OPEN MATCH"), ("09:15", "OPEN"),
    ("15:30", "CLOSING"), ("15:40", "POST-CLOSE"), ("16:00", "CLOSED"),
)
DESK_EVENTS = (("09:15", "open"), ("15:20", "EOD flatten (intraday)"), ("15:25", "square-off"), ("15:30", "close"))


def _at(day: datetime, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return day.replace(hour=h, minute=m, second=0, microsecond=0)


def is_trading_day(day: datetime, holidays: set[str]) -> bool:
    return day.weekday() < 5 and day.strftime("%Y-%m-%d") not in holidays


def market_clock(now: datetime, holidays: set[str]) -> dict[str, Any]:
    """Phase now and the next desk event. `now` must be IST-aware."""
    trading = is_trading_day(now, holidays)
    phase = "CLOSED"
    if trading:
        for hhmm, name in CASH_EVENTS:
            if now >= _at(now, hhmm):
                phase = name
        if now < _at(now, "09:00"):
            phase = "CLOSED"
    nxt = None
    if trading:
        nxt = next(((name, _at(now, hhmm)) for hhmm, name in DESK_EVENTS if _at(now, hhmm) > now), None)
    if nxt is None:  # the next trading day's open
        day = now + timedelta(days=1)
        for _ in range(10):
            if is_trading_day(day, holidays):
                break
            day += timedelta(days=1)
        nxt = ("open", _at(day, "09:15"))
    return {"phase": phase, "trading_day": trading, "next_event": nxt[0], "next_at": nxt[1],
            "seconds_to_next": (nxt[1] - now).total_seconds()}


def load_holidays(path: Path) -> tuple[set[str], str | None]:
    """The engine's holiday file, and the last date it covers (later holidays are unknown)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return set(), None
    ends = [e for e in (data.get("end_date"), data.get("announced_through")) if e]
    return set(data.get("holidays") or []), max(ends) if ends else None


# ── access token (MFT-067): only its expiry ever leaves this function ─────────
def token_expiry(env_path: Path) -> int | None:
    """Unix `exp` of UPSTOX_ACCESS_TOKEN in .env. The token itself is never returned or kept."""
    from ops.scripts.token_validity import token_exp
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip().removeprefix("export ").strip() == "UPSTOX_ACCESS_TOKEN":
                return token_exp(value.strip().strip("'\""))
    except OSError:
        return None
    return None


# ── MFT-102 campaign: a display mirror of validate_upstox_paper_sessions ──────
MIN_SESSION_SECONDS = 22_500
MAX_KILL_SWITCH_US = 100_000
MAX_FEED_TO_SIGNAL_US = 500


def session_checks(s: dict[str, Any], broker_ack_limit_us: int) -> dict[str, bool]:
    messages = max(1, int(s.get("messages") or 0))
    ack_max, samples = int(s.get("broker_ack_max_us") or 0), int(s.get("broker_ack_samples") or 0)
    return {
        "full window": int(s.get("duration_seconds") or 0) >= MIN_SESSION_SECONDS,
        "no crash": s.get("crashed") is False,
        "reconnect drill": s.get("reconnect_test_passed") is True,
        "token valid": s.get("token_valid_through_session") is True,
        "risk matrix": s.get("risk_tests_passed") is True,
        "P&L reconciled": s.get("pnl_reconciled") is True,
        "kill ≤ 100 ms": int(s.get("kill_switch_us") or 0) <= MAX_KILL_SWITCH_US,
        "feed→signal": int(s.get("feed_to_signal_us") or 0) // messages <= MAX_FEED_TO_SIGNAL_US,
        "broker ack": samples > 0 and broker_ack_limit_us > 0 and ack_max <= broker_ack_limit_us,
        "replay clean": s.get("basket_replay") is True and s.get("basket_replay_clean") is True,
    }


def campaign_scoreboard(manifest: Path, broker_ack_limit_us: int, required: int = 5) -> dict[str, Any]:
    rows = []
    for line in manifest.read_text(encoding="utf-8").splitlines() if manifest.exists() else []:
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    sessions = []
    for s in rows:
        checks = session_checks(s, broker_ack_limit_us)
        sessions.append({"session_id": s.get("session_id"), "clean": all(checks.values()),
                         "failed": [k for k, ok in checks.items() if not ok]})
    return {"path": str(manifest), "required": required, "recorded": len(sessions),
            "clean": sum(1 for s in sessions if s["clean"]), "sessions": sessions,
            "broker_ack_limit_set": broker_ack_limit_us > 0}


# ── the journal: decision price, fills and fees per order ─────────────────────
def read_jsonl(path: Path, since_ns: int = 0) -> list[dict[str, Any]]:
    rows = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue  # a torn last line, as the journal replay treats it
        if isinstance(row, dict) and int(row.get("ts_wall_ns") or 0) >= since_ns:
            rows.append(row)
    return rows


def rebalance_progress(basket: dict[str, Any], positions: dict[str, dict[str, Any]],
                       open_orders: list[dict[str, Any]], rejected: dict[str, str] | None = None) -> dict[str, Any]:
    """Each in-scope leg against what the book holds now. `positions` is the engine's
    /internal/positions map; a leg's value uses its live mark."""
    scope = set(basket.get("scope_keys") or [])
    legs = [leg for leg in basket.get("legs") or [] if leg.get("instrument_key") in scope]
    working = {str(o.get("symbol")) for o in open_orders}
    rows, target_total, held_total = [], 0.0, 0.0
    for leg in legs:
        key, target = leg["instrument_key"], float(leg.get("target_inr") or 0.0)
        pos = positions.get(key, {})
        qty, mark = int(pos.get("qty") or 0), float(pos.get("mark_price") or 0.0)
        value = qty * mark if mark > 0 else None
        if key in working:
            status = "WORKING"
        elif qty > 0 and mark > 0 and qty < 0.9 * (target // mark):
            # an entry order cut short (e.g. by a restart); basket_replay buys the rest only after
            # the next prepare and restart. 90% of the whole shares the target buys, so mark drift
            # since entry does not flag a leg that was filled in full.
            status = "PARTIAL"
        elif qty > 0:
            status = "FILLED"
        elif key in (rejected or {}):
            status = f"REJECTED {rejected[key]}"
        elif (leg.get("reference_close") or 0) > target:
            status = "UNAFFORDABLE"  # one share costs more than the leg (MFT-142)
        else:
            status = "NOT STARTED"
        rows.append({"key": key, "target_inr": target, "qty": qty, "value_inr": value, "status": status,
                     "pct_of_target": value / target * 100 if value is not None and target else None})
        target_total += target
        held_total += value or 0.0
    exits = sorted(k for k, p in positions.items()
                   if k not in {leg["instrument_key"] for leg in legs} and int(p.get("qty") or 0) != 0
                   and p.get("product") == "DELIVERY")
    counts = {s: sum(1 for r in rows if r["status"].startswith(s))
              for s in ("FILLED", "PARTIAL", "WORKING", "REJECTED", "NOT STARTED", "UNAFFORDABLE")}
    return {"decision_date": basket.get("decision_date"), "legs": rows, "counts": counts,
            "target_inr": target_total, "held_inr": held_total, "exits_pending": exits,
            "out_of_scope": len(basket.get("out_of_scope") or [])}


DISPLAY_INDUSTRY_MAP = Path(__file__).resolve().parents[3] / "research/data/reference_data/industry_map_display_20261011.json"


def load_display_industry_map(path: Path) -> dict[str, Any]:
    """Current classifications for the terminal only; never a research/PIT input."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (isinstance(data, dict) and data.get("display_only") is True
                and data.get("point_in_time") is False and isinstance(data.get("sectors"), dict)
                and all(isinstance(k, str) and isinstance(v, str) and v.strip()
                        for k, v in data["sectors"].items())):
            return data
    except (OSError, ValueError):
        pass
    return {}


def concentration(positions: dict[str, dict[str, Any]], capital_inr: float | None,
                  industry_map: dict[str, Any] | None = None) -> dict[str, Any]:
    if industry_map is None:
        industry_map = load_display_industry_map(DISPLAY_INDUSTRY_MAP)
    sectors = industry_map.get("sectors") or {}
    values = {k: abs(int(p.get("qty") or 0)) * float(p.get("mark_price") or 0.0)
              for k, p in positions.items() if p.get("product") == "DELIVERY" and int(p.get("qty") or 0)}
    values = {k: v if math.isfinite(v) and v > 0 else 0.0 for k, v in values.items()}
    unmarked = sum(1 for v in values.values() if v <= 0)
    invested = sum(values.values())
    weights = sorted(((k, v / invested) for k, v in values.items() if v > 0), key=lambda kv: -kv[1]) if invested else []
    hhi = sum(w * w for _, w in weights)
    sector_weights: dict[str, float] = {}
    for key, weight in weights:
        if sector := sectors.get(key):
            sector_weights[sector] = sector_weights.get(sector, 0.0) + weight
    return {"names": len(values), "unmarked": unmarked, "invested_inr": invested,
            "cash_inr": capital_inr - invested if capital_inr else None,
            "top": weights[:5], "effective_names": 1 / hhi if hhi else None,
            "sector": sorted(sector_weights.items(), key=lambda kv: (-kv[1], kv[0])),
            "sector_unmapped": sum(1 for key in values if not sectors.get(key)),
            "sector_unmapped_weight": sum(w for key, w in weights if not sectors.get(key)) if invested else None,
            "sector_map_date": industry_map.get("retrieved_on"), "sector_map_available": bool(industry_map)}


def execution_quality(journal: list[dict[str, Any]], brokerage_rupees: float) -> dict[str, Any]:
    """Fill VWAP against the decision price (the touch the order was sized on: ask
    for a buy, bid for a sell), and delivery fees charged against india_costs.
    In paper this measures the simulator walking the live book, not market impact."""
    decision = {r["client_order_id"]: r for r in journal if r.get("event") == "submit"}
    qty: dict[int, int] = {}
    value: dict[int, float] = {}
    for r in journal:
        if r.get("event") == "fill":
            oid = r["client_order_id"]
            qty[oid] = qty.get(oid, 0) + int(r["fill_qty"])
            value[oid] = value.get(oid, 0.0) + int(r["fill_qty"]) * int(r["fill_price"])
    slips, weights = [], []
    for oid, q in qty.items():
        sub = decision.get(oid)
        ref = int((sub or {}).get("price") or 0)
        if not q or ref <= 0:
            continue
        vwap = value[oid] / q
        sign = 1 if sub.get("side") == "BUY" else -1
        slips.append(sign * (vwap - ref) / ref * 1e4)
        weights.append(value[oid])
    notional = sum(value.values()) / 100.0
    fees = sum(int(r.get("fee_paise") or 0) for r in journal if r.get("event") == "pnl_fee")
    out: dict[str, Any] = {
        "orders": len(qty), "measured": len(slips), "notional_inr": notional,
        "slippage_bps_wavg": sum(s * w for s, w in zip(slips, weights)) / sum(weights) if weights else None,
        "slippage_bps_worst": max(slips) if slips else None,
        "fees_inr": fees / 100.0, "fees_bps": fees / 100.0 / notional * 1e4 if notional else None,
        "expected_fees_inr": None,
    }
    fills = [r for r in journal if r.get("event") == "fill" and r.get("product") == "DELIVERY"]
    if fills:
        try:
            from ops.scripts.basket_replay import expected_delivery_fees_paise
            out["expected_fees_inr"] = expected_delivery_fees_paise(fills, brokerage_rupees) / 100.0
        except Exception:
            pass  # stays None: N/A, never a false match
    return out


def forward_benchmark(holdout_dir: Path) -> dict[str, Any]:
    """The frozen forward test: the book against an equal-weighted hold of its own universe."""
    def load(name: str) -> dict[str, Any]:
        try:
            return json.loads((holdout_dir / name).read_text(encoding="utf-8"))
        except Exception:
            return {}
    stop, status = load("relative_stop.json"), load("status.json")
    book, universe = stop.get("cumulative_book_net"), stop.get("cumulative_universe")
    return {"decisions": status.get("complete_post_cutoff_decisions"), "cutoff": status.get("cutoff"),
            "latest_panel_date": status.get("latest_panel_date"), "book": book, "universe": universe,
            "excess": (book - universe) if stop.get("decisions_used") and None not in (book, universe) else None,
            "trailing_excess": stop.get("trailing_excess"), "stop_level": stop.get("stop_level"),
            "stop_status": stop.get("status"), "generated_at": stop.get("generated_at") or status.get("generated_at")}


def corporate_actions(path: Path, today: str) -> dict[str, Any] | None:
    """MFT-176: what basket_replay's pre-session check found for the held names, with
    `blocking` re-judged against today (an ex-date can arrive while the file sits)."""
    from ops.scripts.basket_replay import BLOCKING_KINDS
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    for hit in data.get("hits") or []:
        hit["blocking"] = hit.get("kind") in BLOCKING_KINDS and str(hit.get("ex_date")) <= today
    return data


# ── control actions (MFT-086) and alert acknowledgement ───────────────────────
CONTROL_EVENTS = {  # the engine's own event names (trading_system.h)
    "api_kill_switch_triggered", "operator_kill_switch_flag_triggered", "trading_paused", "trading_resumed",
    "feed_staleness_pause", "config_reloaded_by_api", "config_hot_reloaded", "config_reload_failed",
    "api_cancel_queued", "eod_flatten_triggered", "portfolio_flatten_requested", "portfolio_lock_triggered",
    "portfolio_lock_restored", "portfolio_lock_acknowledged", "overnight_position_guard_triggered",
    "overnight_position_guard_acknowledged", "flatten_pending", "flatten_pending_done", "flatten_pending_dropped",
}


def control_actions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in rows if str(r.get("event")) in CONTROL_EVENTS or "kill_switch" in str(r.get("event"))]


def alert_id(row: dict[str, Any]) -> str:
    return f"{row.get('ts_ns') or row.get('timestamp') or ''}|{row.get('message') or row.get('event') or ''}"[:200]


def load_acks(path: Path) -> set[str]:
    try:
        return set(json.loads(path.read_text(encoding="utf-8")).get("acknowledged") or [])
    except Exception:
        return set()


def save_acks(path: Path, acks: set[str], keep: int = 500) -> None:
    """The dashboard's own file under runtime/: it never reaches the engine."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"acknowledged": sorted(acks)[-keep:]}), encoding="utf-8")
    tmp.replace(path)


def fmt_duration(seconds: float | None) -> str:
    if seconds is None or math.isnan(seconds):
        return "N/A"
    s = int(max(0, seconds))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{d}d {h}h" if d else (f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s")
