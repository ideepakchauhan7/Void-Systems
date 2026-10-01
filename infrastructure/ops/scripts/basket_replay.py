#!/usr/bin/env python3
"""MFT-143: build and score the paper-only basket_replay sessions (MFT-141 route,
MFT-142 basket, shape and criteria).

  prepare  Build the basket file from one hash-verified ledger row of the frozen
           a2mom forward holdout, and an isolated session config. config.yaml is
           never modified. The five sessions of a campaign share one journal and
           one portfolio-state file, so the book survives each restart.
  actions  MFT-176: refuse when a held name has passed a bonus/split/rights/demerger
           ex-date (prepare runs the same check first), and list upcoming ones.
  report   Score one finished session against the nine MFT-142 section 3
           criteria from its logs, the campaign journal and metrics. Exit 0 only
           when every criterion passes.

Places no orders. The engine is launched separately (upstox_paper_validation.sh).
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
for sub in ("research", "intelligence"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

from agents.shared.utils import read_json, write_json  # noqa: E402
from data.research.momentum_forward_holdout import DEFAULT_OUT as HOLDOUT_DIR  # noqa: E402
from data.research.momentum_forward_holdout import _load_ledger  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
SCHEMA = "mft-143-basket-replay-v1"  # BasketReplayStrategy::kSchema
TAG = "basket_replay"
SCOPE = Path("intelligence/agents/signals/paper_strategy_scope_a2mom_12m1_quintile_longonly.json")
CAMPAIGNS = Path("runtime/basket_replay")
SIZING_FRACTION = 0.95        # MFT-142 section 1
INVESTED_FLOOR = 0.97         # MFT-142 section 3, item 4
PACER_BURST = 5               # DeliveryIntentPacer::kBurst
ORDER_THROTTLE_METRIC = "reject_15"  # RejectReason::OrderThrottle's counter index in metrics.csv
DRILL_REJECTS = {"KILL_SWITCH", "PORTFOLIO_RISK_LIMIT"}
COST_TOLERANCE = 0.05         # MFT-142 section 3, item 8


# ------------------------------------------------------------------ shared readers
def jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a torn last line from a crash; the journal replay treats it the same way
    return rows


def open_delivery_positions(journal_rows: list[dict]) -> dict[str, int]:
    """Net delivery quantity per symbol from journal fills."""
    net: dict[str, int] = defaultdict(int)
    for row in journal_rows:
        if row.get("event") == "fill" and row.get("product") == "DELIVERY":
            q = int(row.get("fill_qty", 0))
            net[row["symbol"]] += q if row.get("side") == "BUY" else -q
    return {s: q for s, q in net.items() if q != 0}


def leg_remainders(journal_rows: list[dict], held: dict[str, int]) -> dict[str, int]:
    """Per held symbol, the unfilled rest of its first replay BUY order that filled at all.
    An entry order cut mid-fill by a pause or restart leaves this; the strategy holds any
    non-zero leg, so without it the leg stays short for the whole campaign (2026-09-28:
    RICOAUTO held 57 of 345). Derived from fills, so it is 0 again once the rest is bought."""
    filled = {r["client_order_id"] for r in journal_rows if r.get("event") == "fill"}
    first: dict[str, int] = {}
    for r in sorted(journal_rows, key=lambda r: int(r.get("ts_wall_ns") or 0)):
        if (r.get("event") == "submit" and r.get("tag") == TAG and r.get("side") == "BUY"
                and r["client_order_id"] in filled and r["symbol"] not in first):
            first[r["symbol"]] = int(r["qty"])
    return {s: first[s] - q for s, q in held.items() if q > 0 and first.get(s, 0) > q}


# ------------------------------------------------------------------ corporate actions (MFT-176)
# The engine has no bonus/split handling (MFT-053): a held lot keeps its pre-action qty and
# price while the live feed is raw, so a 1:1 bonus reads as a ~50% loss. Paper has no broker
# book to catch it, so a session with a held name past such an ex-date is refused. Detect
# only: no factor is applied here (MFT-173: the factor parser is wrong on combined actions).
# Its own root, never pit_panel's: a future ex-date there would rescale the panel now.
UPCOMING_ACTIONS = Path("research/data/lake/reference/corporate_actions_upcoming")
BLOCKING_KINDS = ("bonus", "split", "rights", "demerger", "arrangement")  # the mark stops meaning the holding
LOOKAHEAD_DAYS = 45  # NSE lists announced actions about a month ahead (2026-09-28)


def held_since(journal_rows: list[dict]) -> dict[str, dt.date]:
    """IST date each open delivery position was opened (its net last left zero)."""
    net: dict[str, int] = defaultdict(int)
    since: dict[str, dt.date] = {}
    fills = [r for r in journal_rows if r.get("event") == "fill" and r.get("product") == "DELIVERY"]
    for r in sorted(fills, key=lambda r: int(r.get("ts_wall_ns") or 0)):
        before = net[r["symbol"]]
        q = int(r.get("fill_qty", 0))
        net[r["symbol"]] += q if r.get("side") == "BUY" else -q
        if before == 0 and net[r["symbol"]] != 0:
            since[r["symbol"]] = dt.datetime.fromtimestamp(int(r["ts_wall_ns"]) / 1e9, IST).date()
    return {s: d for s, d in since.items() if net[s] != 0}


def action_hits(since: dict[str, dt.date], actions: list, today: dt.date,
                symbols: dict[str, str] | None = None) -> list[dict]:
    """Actions on a held name with an ex-date after it was opened. Matched on the ISIN in the
    Upstox key or on the NSE symbol (a split can re-ISIN a name). `blocking` = a share-count
    or structure action whose ex-date has arrived."""
    out, seen = [], set()
    for key, opened in since.items():
        isin, symbol = key.split("|")[-1], (symbols or {}).get(key)
        for a in actions:
            if a.ex_date <= opened or not (a.isin == isin or (symbol and a.symbol == symbol)):
                continue
            if (key, a.ex_date, a.subject) in seen:
                continue
            seen.add((key, a.ex_date, a.subject))
            out.append({"instrument_key": key, "symbol": a.symbol, "held_since": opened.isoformat(),
                        "ex_date": a.ex_date.isoformat(), "kind": a.kind, "subject": a.subject,
                        "blocking": a.kind in BLOCKING_KINDS and a.ex_date <= today})
    return sorted(out, key=lambda h: (h["ex_date"], h["symbol"]))


def check_corporate_actions(campaign: Path, symbols: dict[str, str], today: dt.date | None = None) -> dict:
    """Fetch NSE actions from the oldest open position to LOOKAHEAD_DAYS ahead, write
    <campaign>/corporate_actions.json for the desk terminal, and return it. Raises on a
    failed fetch: an unchecked book is not a checked one."""
    from data.research import corporate_actions as ca
    today = today or dt.datetime.now(IST).date()
    since = held_since(jsonl(campaign / "order_fill_journal.jsonl"))
    window = (min(since.values(), default=today), today + dt.timedelta(days=LOOKAHEAD_DAYS))
    rows: list[dict] = []
    if since:
        with contextlib.redirect_stdout(sys.stderr):  # prepare's stdout is the manifest JSON
            path = ca.backfill([window], root=ROOT / UPCOMING_ACTIONS, refetch=True)[0]
        rows = jsonl(path)
    result = {"checked_at": dt.datetime.now(IST).isoformat(), "window": [d.isoformat() for d in window],
              "held": len(since), "hits": action_hits(since, ca.to_actions(rows), today, symbols)}
    write_json(campaign / "corporate_actions.json", result)
    return result


def scope_symbols(scope: dict) -> dict[str, str]:
    return {m["instrument_key"]: m["symbol"] for m in scope.get("members") or [] if m.get("symbol")}


def refuse_on_blocking(result: dict) -> None:
    blocking = [h for h in result["hits"] if h["blocking"]]
    if blocking:
        lines = "\n".join(f"  {h['symbol'] or h['instrument_key']}: {h['kind']} ex {h['ex_date']} "
                          f"(held since {h['held_since']}) -- {h['subject']}" for h in blocking)
        raise SystemExit("REFUSING (MFT-176): held delivery positions went through a corporate action the "
                         f"engine cannot adjust, so their marks and share counts are wrong:\n{lines}\n"
                         "Resolve before any further session (see runbook § Basket Replay Sessions).")


# ------------------------------------------------------------------ prepare
def pit_column_to_key(column: str) -> str:
    return "NSE_EQ|" + column[len("NSE_EQ_"):] if column.startswith("NSE_EQ_") else column


def build_basket(row: dict, scope: dict, closes: dict[str, float], capital_inr: float,
                 fraction: float = SIZING_FRACTION) -> dict:
    """The basket file BasketReplayStrategy reads. `closes` maps PIT column -> decision-date close."""
    key_for = {m["pit_column"]: m["instrument_key"] for m in scope["members"]}
    gross = sum(h["target_weight"] for h in row["holdings"])
    legs, out_of_scope = [], []
    for h in row["holdings"]:
        column = h["instrument"]
        key = key_for.get(column, pit_column_to_key(column))
        leg = {"instrument_key": key, "pit_column": column,
               "target_inr": round(capital_inr * fraction * h["target_weight"] / gross, 2),
               "reference_close": closes.get(column)}
        legs.append(leg)
        if column not in key_for:
            out_of_scope.append(leg)  # still listed: the strategy refuses and counts it
    return {
        "schema": SCHEMA,
        "decision_date": row["decision_date"],
        "ledger_payload_sha256": row["payload_sha256"],
        "capital_inr": capital_inr,
        "sizing_fraction": fraction,
        "scope_fingerprint": scope.get("universe_fingerprint"),
        "scope_keys": list(scope["instrument_keys"]),
        "legs": legs,
        "out_of_scope": out_of_scope,
    }


FULL_D30_MAX_KEYS = 50  # Upstox V3 market data feed, individual limit
BASKET_ORDERS_PER_MINUTE = 40  # ~2 fills/order keeps fills under max_fills_per_minute (120)


def session_config(base: dict, basket_path: Path, basket: dict, campaign: Path, run_dir: Path,
                   held: dict[str, int], duration_sec: int, health_port: int) -> dict:
    """Everything not listed is inherited from config.yaml, including the approved
    portfolio limits and delivery share caps (MFT-046, MFT-158)."""
    for key in ("portfolio_capital_inr", "portfolio_max_drawdown_pct", "portfolio_max_day_loss_pct",
                "portfolio_max_single_order_qty", "portfolio_max_position_qty"):
        if not base.get(key):
            raise SystemExit(f"config.yaml has no {key}: the replay would fail closed (MFT-142 section 4)")
    scope = set(basket["scope_keys"])
    keys = sorted({leg["instrument_key"] for leg in basket["legs"] if leg["instrument_key"] in scope} | set(held))
    cfg = dict(base)
    # Upstox V3 caps full_d30 (30-level depth, Upstox Plus) at 50 keys per subscription and
    # delivers nothing above it, with no error: 2026-09-28's first rehearsal got heartbeats
    # only for 105 names. "full" (5-level depth) allows 2,000.
    if base.get("upstox_market_data_mode") == "full_d30" and len(keys) > FULL_D30_MAX_KEYS:
        cfg["upstox_market_data_mode"] = "full"
    # A 105-leg entry at the default 60 orders/min filled ~2 parts per order and tripped
    # max_fills_per_minute (120) on 2026-09-28. Pace the basket under it; only ever slower.
    cfg["portfolio_orders_per_minute"] = min(int(base.get("portfolio_orders_per_minute") or 60),
                                             BASKET_ORDERS_PER_MINUTE)
    cfg.update({
        "active_strategy": TAG,
        "execution_profiles": {TAG: "portfolio"},  # this config only, never config.yaml (MFT-141)
        "basket_replay_path": str(basket_path),
        "observe_only": False,
        "mode": "paper",
        "paper_trade": True,
        "use_live_feed": True,
        "enable_live_execution": False,
        "execution_reports_enabled": False,
        "symbol": keys[0],
        "instrument_keys": keys,
        "duration_sec": max(0, int(duration_sec)),
        "health_port": int(health_port),
        "log_dir": str(run_dir / "logs"),
        "metrics_path": str(run_dir / "metrics.csv"),
        "market_data_recording_enabled": True,
        "market_data_recording_dir": str(run_dir / "ticks"),
        "kill_switch_flag_path": str(run_dir / "kill_switch.flag"),
        "audit_trail_path": str(run_dir / "audit_trail.jsonl"),
        # Shared across the campaign's sessions: the held book and its stops survive restarts.
        "order_fill_journal_path": str(campaign / "order_fill_journal.jsonl"),
        "portfolio_state_path": str(campaign / "portfolio_risk_state.json"),
        # MFT-140: sessions gate on the sandbox broker ack.
        "sandbox_shadow_orders": True,
        "sandbox_shadow_calls_per_second": 4,
    })
    return cfg


def load_decision_closes(decision_date: str, columns: list[str]) -> dict[str, float]:
    from data.research.momentum_study import load_closes_pit
    closes, _ = load_closes_pit()
    day = closes.loc[:decision_date].iloc[-1]
    return {c: float(day[c]) for c in columns if c in day.index and day[c] == day[c]}


def prepare(args: argparse.Namespace) -> int:
    ledger = _load_ledger(args.ledger)  # hash-verified; any tampered row raises
    if not ledger:
        raise SystemExit(f"{args.ledger} holds no forward decision yet")
    row = ledger[args.decision_date] if args.decision_date else ledger[max(ledger)]
    campaign = args.campaign_dir or CAMPAIGNS / row["decision_date"]
    stamp = dt.datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    run_dir = campaign / "sessions" / stamp
    basket_path = campaign / "basket.json"
    scope = read_json(args.scope, {})
    if basket_path.exists():  # fixed for the campaign (MFT-142 section 1)
        basket = read_json(basket_path, {})
        if basket.get("ledger_payload_sha256") != row["payload_sha256"]:
            raise SystemExit(f"{basket_path} was built from a different decision; start a new campaign dir")
    else:
        closes = load_decision_closes(row["decision_date"], [h["instrument"] for h in row["holdings"]])
        basket = build_basket(row, scope, closes, args.capital_inr)
        write_json(basket_path, basket)
    try:
        ca_check = check_corporate_actions(campaign, scope_symbols(scope))
    except Exception as exc:
        raise SystemExit(f"REFUSING (MFT-176): corporate-action check failed: {type(exc).__name__}: {exc}")
    refuse_on_blocking(ca_check)
    journal = jsonl(campaign / "order_fill_journal.jsonl")
    held = open_delivery_positions(journal)
    top_up = leg_remainders(journal, held)
    # The campaign basket stays fixed (MFT-142 section 1); this session's copy adds each held
    # leg's remainder, so the report can hold the session to exactly what the strategy was told.
    session_basket = dict(basket, legs=[dict(leg, top_up_qty=top_up.get(leg["instrument_key"], 0))
                                        for leg in basket["legs"]])
    session_basket_path = run_dir / "basket.json"
    write_json(session_basket_path, session_basket)
    base = read_json(args.base_config, None)
    if not isinstance(base, dict):
        raise SystemExit(f"failed to read {args.base_config} as a JSON object")
    cfg = session_config(base, session_basket_path, session_basket, campaign, run_dir, held,
                         args.duration_sec, args.health_port)
    config_path = run_dir / "config.json"
    write_json(config_path, cfg)
    manifest = {
        "generated_at": dt.datetime.now(IST).isoformat(),
        "run_dir": str(run_dir), "config_path": str(config_path), "campaign_dir": str(campaign),
        "decision_date": basket["decision_date"], "ledger_payload_sha256": basket["ledger_payload_sha256"],
        "counting_ledger": Path(args.ledger).resolve() == (HOLDOUT_DIR / "decisions.jsonl").resolve(),
        "legs": len(basket["legs"]), "out_of_scope": len(basket["out_of_scope"]),
        "held_at_prepare": len(held), "top_ups": top_up,
        "corporate_actions": {"checked_at": ca_check["checked_at"], "window": ca_check["window"],
                              "hits": len(ca_check["hits"])}, "subscribed": len(cfg["instrument_keys"]),
        "launch": f"VOID_SYSTEMS_CONFIG={config_path} UPSTOX_PAPER_SESSIONS=1 UPSTOX_PAPER_APPEND=true "
                  "infrastructure/ops/scripts/upstox_paper_validation.sh",
        "safety": {"config_yaml_mutated": False, "paper_trade": True, "enable_live_execution": False},
    }
    write_json(run_dir / "manifest.json", manifest)
    print(json.dumps(manifest, indent=2))
    return 0


# ------------------------------------------------------------------ report
def _metric(path: Path, key: str) -> int:
    if not path.exists():
        return 0
    for line in path.read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition(",")
        if name == key:
            return int(float(value or 0))
    return 0


def _events(path: Path, event: str) -> list[dict]:
    return [r for r in jsonl(path) if r.get("event") == event]


def expected_delivery_fees_paise(fills: list[dict], brokerage_rupees: float) -> float:
    """india_costs for DELIVERY fills: brokerage x (1 + GST) once per order, plus
    the equity-delivery statutory stack per fill without its own brokerage."""
    from data.research.india_costs import InstrumentClass, one_side, rates_for
    gst = rates_for(InstrumentClass.EQUITY_DELIVERY).gst_rate
    total = len({f["client_order_id"] for f in fills}) * brokerage_rupees * 100 * (1 + gst)
    for f in fills:
        st = one_side(float(int(f["fill_qty"]) * int(f["fill_price"])), f["side"] == "SELL",
                      InstrumentClass.EQUITY_DELIVERY)
        total += st.total - st.brokerage * (1 + gst)
    return total


def cost_check(journal: list[dict], brokerage_rupees: float) -> dict:
    fills = [r for r in journal if r.get("event") == "fill" and r.get("product") == "DELIVERY"]
    charged = sum(int(r["fee_paise"]) for r in journal if r.get("event") == "pnl_fee" and r.get("product") == "DELIVERY")
    expected = expected_delivery_fees_paise(fills, brokerage_rupees)
    ok = abs(charged - expected) <= COST_TOLERANCE * expected if expected else charged == 0
    return {"passed": ok, "charged_paise": charged, "expected_paise": round(expected),
            "tolerance": COST_TOLERANCE, "delivery_fills": len(fills)}


def score(run_dir: Path, metrics_path: Path | None = None, kill_drill: bool = False,
          liquidation: bool = False) -> dict:
    cfg = read_json(run_dir / "config.json", {})
    logs = Path(cfg["log_dir"])
    metrics_path = metrics_path or Path(cfg["metrics_path"])
    campaign = Path(cfg["order_fill_journal_path"]).parent
    basket = read_json(cfg["basket_replay_path"], {})
    scope = set(basket.get("scope_keys", []))
    legs = {leg["instrument_key"]: leg for leg in basket.get("legs", []) if leg["instrument_key"] in scope}

    system = jsonl(logs / "system.log")
    starts = [r["ts_wall_ns"] for r in system if r.get("event") == "startup"]
    ends = [r["ts_wall_ns"] for r in system if r.get("event") == "shutdown"]
    lo, hi = (min(starts) if starts else 0), (max(ends) if ends else math.inf)
    restored = {r["symbol"]: r for r in system if r.get("event") == "journal_position_restored"}
    accepted = _events(logs / "trades.log", "order_accepted")
    rejected = _events(logs / "risk.log", "order_rejected")
    journal = [r for r in jsonl(Path(cfg["order_fill_journal_path"])) if lo <= r.get("ts_wall_ns", 0) <= hi]
    tag_of = {r["client_order_id"]: r.get("tag") for r in journal if r.get("event") == "submit"}
    filled: dict[int, int] = defaultdict(int)
    fill_value: dict[int, float] = defaultdict(float)
    for r in journal:
        if r.get("event") == "fill":
            filled[r["client_order_id"]] += int(r["fill_qty"])
            fill_value[r["client_order_id"]] += int(r["fill_qty"]) * int(r["fill_price"]) / 100.0
    replay_orders = [a for a in accepted if tag_of.get(a["cl_ord_id"]) == TAG]

    held_start = {s: {"qty": int(r["qty"]), "avg_price_paise": int(r["avg_price_paise"])} for s, r in restored.items()}
    qty = {s: v["qty"] for s, v in held_start.items()}
    avg = {s: float(v["avg_price_paise"]) for s, v in held_start.items()}  # moving average, as the journal replay
    for r in journal:
        if r.get("event") == "fill" and r.get("product") == "DELIVERY":
            s, q, px = r["symbol"], int(r["fill_qty"]) * (1 if r["side"] == "BUY" else -1), int(r["fill_price"])
            before = qty.get(s, 0)
            if q > 0:
                avg[s] = (before * avg.get(s, 0.0) + q * px) / (before + q)
            qty[s] = before + q
    end = {s: {"qty": q, "avg_price_paise": round(avg[s])} for s, q in qty.items() if q != 0}
    c: dict[str, dict] = {}

    # 1. every leg the strategy had to act on reached RiskGate
    expected = {k for k in legs if k not in held_start or legs[k].get("top_up_qty")}
    expected |= {s for s, r in restored.items() if s not in legs and r.get("product") == "DELIVERY"}
    reached = {a["symbol"] for a in accepted} | {r["symbol"] for r in rejected}
    unaffordable = {k for k in expected - reached
                    if k in legs and (legs[k].get("reference_close") or 0) > legs[k]["target_inr"]}
    missing = sorted(expected - reached - unaffordable)
    c["every_leg_reaches_riskgate"] = {"passed": not missing, "expected": len(expected),
                                       "unaffordable": sorted(unaffordable), "missing": missing}
    # 2. no unexpected reject
    allowed = DRILL_REJECTS if kill_drill else set()
    bad = [r for r in rejected if r.get("reason") not in allowed]
    c["no_unexpected_reject"] = {"passed": not bad, "rejects": [(r["symbol"], r["reason"]) for r in bad][:20]}
    # 3. every accepted leg filled
    unfilled = [a["symbol"] for a in replay_orders if filled.get(a["cl_ord_id"], 0) != int(a["qty"])]
    c["accepted_legs_filled"] = {"passed": not unfilled, "unfilled": unfilled}
    # 4. weights reconcile
    off = []
    for a in replay_orders:
        leg, q = legs.get(a["symbol"]), filled.get(a["cl_ord_id"], 0)
        if a["side"] == "BUY" and leg and q:
            want = leg.get("top_up_qty") if a["symbol"] in held_start else 0
            want = want or math.floor(leg["target_inr"] / (fill_value[a["cl_ord_id"]] / q))
            if abs(q - want) > 1:
                off.append((a["symbol"], q, want))
    target = sum(leg["target_inr"] for leg in legs.values())
    invested = sum(end[k]["qty"] * end[k]["avg_price_paise"] / 100.0 for k in legs if k in end)
    weights_ok = not off and (not end if liquidation else invested >= INVESTED_FLOOR * target)
    c["weights_reconcile"] = {"passed": weights_ok, "off_by_more_than_one_share": off,
                              "invested_inr": round(invested, 2), "target_inr": round(target, 2),
                              "open_after_liquidation": sorted(end) if liquidation else None}
    # 5. scope
    outside = sorted(reached - scope)
    c["scope"] = {"passed": not outside, "outside": outside, "fingerprint": basket.get("scope_fingerprint")}
    # 6. order budget
    per_symbol = defaultdict(int)
    for a in replay_orders:
        per_symbol[a["symbol"]] += 1
    repeats = sorted(s for s, n in per_symbol.items() if n > 1)
    per_minute = int(cfg.get("portfolio_orders_per_minute", 60))
    stamps = sorted(a["ts_wall_ns"] for a in replay_orders)
    busiest = max((sum(1 for t in stamps[i:] if t - s < 60e9) for i, s in enumerate(stamps)), default=0)
    throttled = _metric(metrics_path, ORDER_THROTTLE_METRIC)
    c["order_budget"] = {"passed": not repeats and throttled == 0 and busiest <= per_minute + PACER_BURST,
                         "repeat_symbols": repeats, "throttle_rejects": throttled,
                         "busiest_minute": busiest, "limit": per_minute + PACER_BURST}
    # 7. restart integrity: restored == the previous session's end
    previous = sorted(p for p in (campaign / "reports").glob("*.json") if p.stem < run_dir.name)
    prior_end = read_json(previous[-1], {}).get("end_positions", {}) if previous else {}
    mismatch = sorted(set(prior_end) ^ set(held_start) | {
        s for s in set(prior_end) & set(held_start)
        if prior_end[s]["qty"] != held_start[s]["qty"]
        or abs(prior_end[s]["avg_price_paise"] - held_start[s]["avg_price_paise"]) > 1})  # engine rounds to a paisa
    c["restart_integrity"] = {"passed": not mismatch, "first_session": not previous, "mismatch": mismatch}
    # 8. costs: the delivery fees the engine journaled (MFT-159) against india_costs for the same fills
    c["cost_reconciliation"] = cost_check(journal, float(cfg.get("brokerage_per_executed_order", 20.0)))
    # 9. portfolio lock
    state = read_json(cfg["portfolio_state_path"], {})
    lock_ok = bool(state.get("locked")) if liquidation else not state.get("locked")
    c["portfolio_lock"] = {"passed": lock_ok, "locked": bool(state.get("locked")), "reason": state.get("reason"),
                           "peak_equity_paise": state.get("peak_equity_paise"),
                           "day_baseline_paise": state.get("day_baseline_paise")}

    return {
        "schema": "mft-143-replay-report-v1", "generated_at": dt.datetime.now(IST).isoformat(),
        "run_dir": str(run_dir), "decision_date": basket.get("decision_date"),
        "ledger_payload_sha256": basket.get("ledger_payload_sha256"),
        "kill_drill": kill_drill, "liquidation": liquidation,
        "orders": len(replay_orders), "criteria": c,
        "clean": all(v["passed"] for v in c.values()),
        "end_positions": end,
    }


def report(args: argparse.Namespace) -> int:
    result = score(args.run_dir, args.metrics, args.kill_drill, args.liquidation)
    campaign = Path(read_json(args.run_dir / "config.json", {})["order_fill_journal_path"]).parent
    write_json(args.run_dir / "basket_replay_report.json", result)
    write_json(campaign / "reports" / f"{args.run_dir.name}.json", result)
    print(json.dumps({"clean": result["clean"], "failed": [k for k, v in result["criteria"].items() if not v["passed"]],
                      "report": str(args.run_dir / "basket_replay_report.json")}))
    return 0 if result["clean"] else 1


def actions(args: argparse.Namespace) -> int:
    """The same check prepare runs, on its own: it only reads the journal and writes
    <campaign>/corporate_actions.json, so it is safe beside a running session."""
    result = check_corporate_actions(args.campaign_dir, scope_symbols(read_json(args.scope, {})))
    print(json.dumps(result, indent=2))
    refuse_on_blocking(result)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--ledger", type=Path, default=HOLDOUT_DIR / "decisions.jsonl")
    p.add_argument("--decision-date", default="")
    p.add_argument("--scope", type=Path, default=SCOPE)
    p.add_argument("--base-config", type=Path, default=Path("config.yaml"))
    p.add_argument("--campaign-dir", type=Path)
    p.add_argument("--capital-inr", type=float, default=5_000_000.0)
    p.add_argument("--duration-sec", type=int, default=22500)
    p.add_argument("--health-port", type=int, default=18081)
    r = sub.add_parser("report")
    r.add_argument("--run-dir", type=Path, required=True)
    r.add_argument("--metrics", type=Path)
    r.add_argument("--kill-drill", action="store_true", help="session 3: KILL_SWITCH / PORTFOLIO_RISK_LIMIT rejects allowed")
    r.add_argument("--liquidation", action="store_true", help="session 5: the book must end flat and locked")
    a = sub.add_parser("actions", help="MFT-176: the corporate-action check alone (safe beside a running session)")
    a.add_argument("--campaign-dir", type=Path, required=True)
    a.add_argument("--scope", type=Path, default=SCOPE)
    args = parser.parse_args()
    return {"prepare": prepare, "report": report, "actions": actions}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
