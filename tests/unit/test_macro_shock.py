"""Macro-shock NIFTY F&O pipeline: the pieces whose failure would silently
corrupt a backtest or send a bad order. Runs without the ML stack (numpy,
pandas, scipy only)."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import check_grad

from macro_shock import load_config
from macro_shock.data import options as opt
from macro_shock.data.store import asof, at
from macro_shock.features.labels import effective_obs
from macro_shock.live import broker as brk
from macro_shock.models.tabular import Ordinal
from macro_shock.strategy import fno
from macro_shock.strategy import signals as sg

TZ = "Asia/Kolkata"


@pytest.fixture
def cfg(tmp_path):
    c = load_config()
    c["runtime"] = tmp_path
    return c


def test_asof_is_strictly_before_and_respects_max_age():
    block = pd.DataFrame({"x": [1.0, 2.0, 3.0],
                          "available_at": pd.to_datetime(["2024-01-01 10:00", "2024-01-02 10:00", "2024-01-10 10:00"]).tz_localize(TZ)})
    ts = pd.to_datetime(["2024-01-02 10:00", "2024-01-02 10:01", "2024-01-09 12:00"]).tz_localize(TZ)
    out = asof(ts, block, pd.Timedelta(days=3))
    assert out["x"].iloc[0] == 1.0            # a value published AT the decision time is not yet usable
    assert out["x"].iloc[1] == 2.0
    assert np.isnan(out["x"].iloc[2])         # 7 days stale -> NaN, not a forward-filled dead series


def test_us_close_is_available_next_morning_ist():
    a = at(pd.to_datetime(["2025-06-12"]), 1, "03:00")[0]
    assert a == pd.Timestamp("2025-06-13 03:00", tz=TZ)


def test_effective_obs_counts_non_overlapping_windows():
    t0 = pd.Series(pd.date_range("2024-01-01", periods=10, freq="D"))
    t1 = t0 + pd.Timedelta(days=5)
    assert effective_obs(t0, t1) == 2          # 10 daily labels of 5-day windows ~ 2 independent ones


def test_black_scholes_parity_and_expiry_intrinsic():
    c, p = opt.bs(100, 95, 0.25, 0.2, 1), opt.bs(100, 95, 0.25, 0.2, -1)
    assert abs((c - p) - (100 - 95 * np.exp(-opt.RATE * 0.25))) < 1e-9
    assert opt.bs(100, 95, 0.0, 0.2, 1) == 5.0 and opt.bs(100, 95, 0.0, 0.2, -1) == 0.0
    iv = opt.implied_vol(opt.bs(100, 102, 0.1, 0.18, 1), 100, 102, 0.1, 1)
    assert abs(iv - 0.18) < 1e-6


def test_expiry_is_after_the_planned_exit():
    exps = pd.DatetimeIndex(["2026-10-06", "2026-10-13", "2026-10-20"])
    got = opt.pick_expiry(exps, pd.Timestamp("2026-10-01", tz=TZ), pd.Timestamp("2026-10-06 09:15", tz=TZ), 1)
    assert got == pd.Timestamp("2026-10-13")


def _sig(style="tactical", side=1, strength=0.5, sigma=0.01):
    return sg.Signal(pd.Timestamp("2025-01-06 09:20", tz=TZ), style, "d1", side, 0.3, 40, 100, 10, 10, strength, sigma)


def test_risk_pct_shrinks_with_high_vix_and_drawdown(cfg):
    base = fno.risk_pct(cfg, 0.5, 0.5, 0.0)
    assert fno.risk_pct(cfg, 0.5, 0.95, 0.0) < base
    assert fno.risk_pct(cfg, 0.5, 0.5, cfg["risk"]["max_drawdown_pct"] * 0.8) < base
    assert cfg["risk"]["min_risk_pct"] <= fno.risk_pct(cfg, 0.0, 0.99, 99) <= cfg["risk"]["max_risk_pct"]


def test_option_premium_is_the_risk_and_the_type_matches_the_view(cfg):
    calib = {"table": {}, "overall": 1.0}
    exps = pd.DatetimeIndex(pd.date_range("2025-01-07", periods=20, freq="7D"))
    S, equity = 23000.0, 500000.0
    for side in (1, -1):
        sig = _sig(side=side)
        stop, _ = sg.brackets(cfg, sig, S)
        plan, why = fno.plan(cfg, sig, "tactical", sig.ts, S, stop, pd.Timestamp("2025-01-07 09:15", tz=TZ), 14.0,
                             0.5, equity, 0.0, exps, calib, 0.0)
        assert plan is not None, why
        assert plan["kind"] == "option" and plan["cp"] == side          # call for longs, put for shorts
        assert plan["risk_inr"] == plan["margin_inr"] <= equity * cfg["fno"]["option_premium_risk_pct"] / 100


def test_option_spend_shrinks_in_drawdown(cfg):
    calib = {"table": {}, "overall": 1.0}
    exps = pd.DatetimeIndex(pd.date_range("2025-01-07", periods=20, freq="7D"))
    sig = _sig()
    stop, _ = sg.brackets(cfg, sig, 23000.0)
    args = (cfg, sig, "tactical", sig.ts, 23000.0, stop, pd.Timestamp("2025-01-07 09:15", tz=TZ), 14.0, 0.5, 2_000_000)
    calm, _ = fno.plan(*args, 0.0, exps, calib, 0.0)
    hurt, _ = fno.plan(*args, cfg["risk"]["max_drawdown_pct"] * 0.7, exps, calib, 0.0)
    assert hurt["risk_inr"] < calm["risk_inr"]


def test_futures_need_margin_with_buffer(cfg):
    sig = _sig(style="swing")
    cfg["fno"]["prefer"]["swing"] = "future"
    stop, _ = sg.brackets(cfg, sig, 23000.0)
    plan, _ = fno.plan(cfg, sig, "swing", sig.ts, 23000.0, stop, sig.ts + pd.Timedelta(days=5), 14.0, 0.5,
                       100000, 0.0, pd.DatetimeIndex(["2025-02-25"]), {"table": {}, "overall": 1.0}, 0.0)
    assert plan is None or plan["kind"] == "option"   # INR 1L cannot carry a ~INR 1.8L futures margin


def test_riskbook_realises_pnl_only_after_exit(cfg):
    book = sg.RiskBook(cfg)
    t0 = pd.Timestamp("2025-01-06 09:20", tz=TZ)
    book.add(t0 + pd.Timedelta(days=3), -0.3 * cfg["capital_inr"], 1000)
    assert book.allow(t0 + pd.Timedelta(days=1))[0]              # the loss is in the future: not yet known
    ok, why = book.allow(t0 + pd.Timedelta(days=4))
    assert not ok and why == "drawdown halt"


def test_live_orders_refused_without_every_gate(cfg, monkeypatch):
    cfg["live"]["mode"] = "live"
    monkeypatch.delenv("MACRO_SHOCK_LIVE_CONFIRM", raising=False)
    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", "x")
    failed = brk.live_gates(cfg)
    assert any("MACRO_SHOCK_LIVE_CONFIRM" in f for f in failed) and any("LIVE_ENABLED" in f for f in failed)
    monkeypatch.setenv("MACRO_SHOCK_LIVE_CONFIRM", brk.CONFIRM)
    (cfg["runtime"] / "LIVE_ENABLED").touch()
    assert brk.live_gates(cfg) == []
    (cfg["runtime"] / "KILL").touch()
    assert brk.live_gates(cfg) == ["runtime/macro_shock/KILL present"]


def test_paper_broker_never_calls_upstox(cfg, monkeypatch):
    cfg["live"]["mode"] = "paper"
    b = brk.Broker(cfg)
    assert b.client is None
    called = []
    monkeypatch.setattr(brk.Upstox, "place", lambda *a, **k: called.append(1))
    assert b._send(instrument_key="k", qty=65, side="BUY", product="D", tag="t")[0] is None and not called


def test_order_payload_never_contains_the_token(monkeypatch):
    monkeypatch.setenv("UPSTOX_SANDBOX_ACCESS_TOKEN", "secret-token")
    seen = {}
    client = brk.Upstox("sandbox")
    monkeypatch.setattr(client, "_call", lambda m, u, body=None: seen.update(url=u, body=body) or {"data": {"order_ids": ["1"]}})
    client.place("NSE_FO|1", 65, "BUY", "D", "ms-test", "LIMIT", 100.0)
    assert seen["url"].startswith("https://api-sandbox.upstox.com/v3/") and "secret-token" not in str(seen)


def test_ordinal_gradient_matches_finite_differences():
    rng = np.random.default_rng(0)
    Z = rng.normal(size=(200, 4))
    y = np.digitize(Z[:, 0] + rng.normal(size=200) * 0.5, [-1, -0.3, 0.3, 1])
    m = Ordinal(l2=1.0)
    w = np.concatenate([rng.normal(size=4) * 0.1, [-1.0], np.log([0.7, 0.7, 0.7])])
    err = check_grad(lambda w: m._nll(w, Z, y)[0], lambda w: m._nll(w, Z, y)[1], w)
    assert err < 1e-3
    X = pd.DataFrame(Z, columns=list("abcd"))
    p = Ordinal(l2=1.0).fit(X, pd.Series(y)).predict_proba(X)
    assert np.allclose(p.sum(axis=1), 1) and (p.argmax(1) == y).mean() > 0.4


def test_package_writes_nothing_outside_its_runtime_dir():
    src = "\n".join(p.read_text() for p in Path("research/macro_shock").rglob("*.py") if ".venv" not in p.parts)
    assert "data/analytics" not in src and "strategy_registry" not in src and "strategy_factory" not in src


def test_nsdl_numbers_parse_parenthesised_negatives():
    from macro_shock.data.nsdl import _num
    got = _num(pd.Series(["1,321.10", "(347.26)", "0.00", "-"])).tolist()
    assert got[:3] == [1321.10, -347.26, 0.0] and np.isnan(got[3])


def test_upstox_window_limiter_never_exceeds_either_window():
    import time
    from macro_shock.data.option_history import WindowLimiter
    w = WindowLimiter(limits=((0.5, 4), (1.5, 6)))
    t0, stamps = time.time(), []
    for _ in range(9):
        w.wait()
        stamps.append(time.time() - t0)
    assert all(sum(a <= t < a + 0.5 for t in stamps) <= 4 for a in stamps)
    assert all(sum(a <= t < a + 1.5 for t in stamps) <= 6 for a in stamps)


def test_option_backfill_resumes_without_rerequesting(cfg, monkeypatch):
    from macro_shock.data import option_history as oh
    calls = {"candles": 0}

    class FakeClient:
        def __init__(self, token, rps=1.0):
            pass

        def _get(self, path, params=None):
            return {"data": [{"instrument_key": f"K{k}", "strike_price": k, "instrument_type": t, "lot_size": 65}
                             for k in (23000, 23050) for t in ("CE", "PE")]}

        def expiries(self, key):
            return ["2025-01-02", "2025-01-09"]

        def candles(self, key, interval, frm, to):
            calls["candles"] += 1
            if to == "2025-01-09":
                return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "oi"])  # Upstox gap
            idx = pd.DatetimeIndex(["2025-01-01 09:15", "2025-01-01 09:16"], name="ts")
            return pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0, "oi": 1.0}, index=idx)

    monkeypatch.setattr(oh, "Client", FakeClient)
    monkeypatch.setenv("UPSTOX_ACCESS_TOKEN", "x")
    nifty = pd.DataFrame({"low": 23000.0, "high": 23100.0}, index=pd.date_range("2024-11-20", "2025-01-10"))
    oh.backfill(cfg, nifty, start="2025-01-01", log=lambda m: None)
    assert calls["candles"] == 8
    assert (oh.root(cfg) / "expiry=2025-01-02.parquet").exists() and (oh.root(cfg) / "expiry=2025-01-09.empty").exists()
    oh.backfill(cfg, nifty, start="2025-01-01", log=lambda m: None)
    assert calls["candles"] == 8          # nothing requested twice, including the empty expiry


def test_option_backfill_waits_out_429_instead_of_skipping(cfg, monkeypatch):
    from data.research.expired_instruments import ExpiredInstrumentsError
    from macro_shock.data import option_history as oh
    monkeypatch.setattr(oh.time, "sleep", lambda s: None)
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) < 3:
            raise ExpiredInstrumentsError("HTTP 429 on /x: Too Many Request Sent")
        return "bars"

    assert oh._with_backoff(flaky, lambda m: None, "t") == "bars" and len(attempts) == 3
    with pytest.raises(ExpiredInstrumentsError):
        oh._with_backoff(lambda: (_ for _ in ()).throw(ExpiredInstrumentsError("401 from Upstox")), lambda m: None, "t")


def test_window_limiter_remembers_previous_runs(tmp_path):
    from macro_shock.data.option_history import WindowLimiter
    state = tmp_path / "calls.txt"
    a = WindowLimiter(limits=((60.0, 3),), state=state)
    for _ in range(3):
        a.wait()
    b = WindowLimiter(limits=((60.0, 3),), state=state)   # a restarted run
    assert len(b.calls) == 3                              # it knows the window is already full


def test_calendar_days_to_never_counts_off_cycle_decisions():
    from macro_shock.data import schedule
    k = schedule.load()
    assert pd.Timestamp("2020-03-16") not in k["fomc"][0]           # unscheduled: no one could see it coming
    f = schedule.features("2020-03-25", "2020-03-28", pd.DatetimeIndex(["2020-03-26"]))
    assert f.loc["2020-03-25", "cal_to_rbi"] > 2                      # the 2020-03-27 cut was off-cycle
    assert f.loc["2020-03-28", "cal_since_rbi"] == 1                  # but it counts once it has happened
    assert f.loc["2020-03-26", "cal_to_expiry_week"] == 0 and f.loc["2020-03-26", "cal_since_expiry_week"] == 30


def test_participant_oi_accepts_both_nse_date_styles(cfg):
    from macro_shock.data import nse_fo
    head = "Client Type,Future Index Long,Future Index Short,Future Stock Long\n"
    for name, title in (("poi_20260529.csv", "May 29, 2026"), ("poi_20260601.csv", "Jun 01, 2026"),
                        ("poi_20260602.csv", "Jun 01, 2026")):            # last one: title disagrees with file date
        p = cfg["runtime"] / "raw" / "nse_fo" / "poi" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f'""Participant wise Open Interest as on {title}"",,,\n{head}FII,"1,200",300,5\n')
    f = nse_fo.participant_fii(cfg)
    assert list(f["date"].dt.strftime("%m%d")) == ["0529", "0601"]
    assert f["index_futures_long"].tolist() == [1200.0, 1200.0]


def test_mospi_splices_bases_and_dates_fiscal_quarters(monkeypatch):
    from macro_shock.data import mospi

    def fake(path, params):
        if "nas" in path:   # FY 2024-25 Q4 is Jan-Mar 2025; growth needs the same quarter a year earlier
            return [{"year": fy, "quarter": q, "constant_price": v} for fy, q, v in
                    (("2023-24", "Q4", 100), ("2024-25", "Q1", 50), ("2024-25", "Q4", 110))] if params["base_year"] == "2011-12" else []
        if "getCPIData" in path:
            return [{"month": "January", "year": 2026, "sector": "Combined", "group": None,
                     "division": "CPI (General)", "inflation": "2.7"}]
        return [{"month": "December", "year": params["year"], "subgroup": "General-Overall",
                 "inflation": "" if params["year"] == 2013 else "1.3"}] if params["month_code"] == 12 else []

    monkeypatch.setattr(mospi, "_rows", fake)
    g = mospi.gdp()
    assert list(g.index) == [pd.Timestamp("2025-01-01")] and round(g.iloc[0], 6) == 10.0
    c = mospi.cpi(start=2024)
    assert c.to_dict() == {pd.Timestamp("2024-12-01"): 1.3, pd.Timestamp("2025-12-01"): 1.3, pd.Timestamp("2026-01-01"): 2.7}
    prior = pd.DataFrame({"value": [9.9, 0.5]}, index=pd.DatetimeIndex(["2015-01-01", "2025-12-01"]))
    merged = mospi.series("cpi", prior)                         # refetched months win, older history kept
    assert merged.loc["2015-01-01", "value"] == 9.9 and merged.loc["2025-12-01", "value"] == 1.3


def test_research_backtest_records_drawdown_halt_but_keeps_trading(cfg):
    ts = pd.Timestamp("2022-06-01 10:00", tz=TZ)
    for enforce, allowed in ((True, False), (False, True)):
        book = sg.RiskBook(cfg, enforce_halt=enforce)
        book.add(ts, -cfg["capital_inr"] * (cfg["risk"]["max_drawdown_pct"] + 1) / 100, 0.0)
        ok, why = book.allow(ts + pd.Timedelta(days=1))              # next day: the daily loss stop has reset
        assert ok is allowed and len(book.halts) == 1 and book.halts[0][1] > cfg["risk"]["max_drawdown_pct"]
    assert sg.RiskBook(cfg).enforce_halt                     # anything that does not opt out (live) enforces it


def test_intraday_shock_uses_only_past_scale_and_stamps_bar_close(cfg):
    from macro_shock.data import events
    rng = np.random.default_rng(0)
    days = pd.bdate_range("2024-01-01", periods=8)
    idx = pd.DatetimeIndex([d + pd.Timedelta(hours=9, minutes=15 + i) for d in days for i in range(375)]).tz_localize(TZ)
    close = 20000 * np.exp(np.cumsum(rng.normal(0, 2e-4, len(idx))))
    jump = idx.get_loc(pd.Timestamp("2024-01-10 11:00", tz=TZ))
    close[jump:] *= 1.01                                           # one +1% bar on day 8
    cfg["intraday_shocks"] = {"enabled": True, "window_minutes": 5, "z_levels": [3.0, 4.0, 5.0],
                              "lookback_sessions": 20, "session_window": ["09:30", "15:00"], "cooldown_minutes": 30}
    e = events.intraday_shocks(cfg, pd.DataFrame({"close": close}, index=idx))
    first = e[e["ts"].dt.date == pd.Timestamp("2024-01-10").date()].iloc[0]
    assert first["ts"] == pd.Timestamp("2024-01-10 11:01", tz=TZ)     # known at the bar's close, not its label
    assert first["direction"] == 1 and first["severity"] == 3
    assert (e["ts"].diff().dropna()[e["ts"].dt.date.diff().dropna() == pd.Timedelta(0)] >= pd.Timedelta(minutes=30)).all()
