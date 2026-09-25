"""Runnable without pytest: .venv/bin/python tests/unit/test_mtf_context_study.py."""
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research"))
from data.research import mtf_context_study as mtf
from data.research import orderflow_proxy_study as proxy


class MTFDiagnosticChecks(unittest.TestCase):
    def test_completed_context_and_future_invariance(self):
        idx = pd.date_range("2025-01-02 09:15", periods=90, freq="min")
        f = pd.DataFrame({"open": 100.0, "close": np.r_[np.full(30, 101.0), np.full(30, 99.0), np.full(30, 102.0)]}, index=idx)
        c = mtf.completed_context(f)
        self.assertTrue((c[:29] == 0).all())
        self.assertEqual(c[29], 1)  # 09:44 bar closes at 09:45.
        self.assertTrue((c[30:59] == 1).all())
        self.assertEqual(c[59], -1)
        for stop in (28, 29, 43, 58, 59, 70):
            np.testing.assert_array_equal(mtf.completed_context(f.iloc[:stop + 1]), c[:stop + 1])
            changed = f.copy()
            changed.iloc[stop + 1:, changed.columns.get_loc("close")] = 10000
            np.testing.assert_array_equal(mtf.completed_context(changed)[:stop + 1], c[:stop + 1])
        missing = f.drop(idx[40])
        c_missing = mtf.completed_context(missing)
        self.assertEqual(c_missing[missing.index.get_loc(idx[59])], 0)
        following = f.iloc[:20].copy()
        following.index += pd.Timedelta(days=1)
        self.assertTrue((mtf.completed_context(pd.concat([f, following]))[-20:] == 0).all())

    def test_ohlc_roundoff_is_not_corruption(self):
        idx = pd.date_range("2025-01-02 09:15", periods=300, freq="min", tz="Asia/Kolkata")
        raw = pd.DataFrame({"ts": idx.astype(str), "open": 100.0, "high": 100.0,
                            "low": 100.0, "close": 100.0, "volume": 1.0, "oi_change": 0.0})
        raw.loc[0, "close"] = np.nextafter(100.0, np.inf)
        with patch.object(mtf.pd, "read_json", return_value=raw.copy()):
            f, _ = mtf.load_checked("fixture")
            self.assertEqual(len(f), 300)
        short = raw.iloc[:60].copy()
        short["ts"] = pd.date_range("2025-01-03 18:00", periods=60, freq="min", tz="Asia/Kolkata").astype(str)
        with patch.object(mtf.pd, "read_json", return_value=pd.concat([raw, short], ignore_index=True)):
            f, audit = mtf.load_checked("fixture")
            self.assertEqual(len(f), 300)
            self.assertEqual(audit["excluded_short_sessions"], 1)
        raw.loc[0, "close"] = 100.01
        with patch.object(mtf.pd, "read_json", return_value=raw.copy()):
            with self.assertRaisesRegex(ValueError, "impossible OHLC"):
                mtf.load_checked("fixture")

    def test_shared_s1_preserves_original_predicate(self):
        rng = np.random.default_rng(51)
        a = {"signed": rng.uniform(-1, 1, 300), "volume": np.ones(300),
             "high": rng.uniform(100, 101, 300), "low": rng.uniform(99, 100, 300),
             "close": rng.uniform(98, 102, 300)}
        for i in range(5, 300):
            w = proxy.S1["window"]
            r0 = proxy.flow_ratio(a["signed"], a["volume"], i, w)
            r1 = proxy.flow_ratio(a["signed"], a["volume"], i - 1, w)
            r2 = proxy.flow_ratio(a["signed"], a["volume"], i - 2, w)
            expected = 0
            for d in (1, -1):
                prior = a["high"][i - 3:i].max() if d > 0 else a["low"][i - 3:i].min()
                if d * r0 > proxy.S1["entry"] and d * r0 > d * r1 > d * r2 and d * (a["close"][i] - prior) > 0:
                    expected = d
                    break
            self.assertEqual(proxy.s1_direction(a, i), expected)

    def test_replay_delay_overlap_and_missing_minutes(self):
        idx = pd.date_range("2025-01-02 09:15", periods=100, freq="min")
        price = 100 + np.arange(100) * 0.001
        f = pd.DataFrame({"open": price, "high": price + 0.0001, "low": price - 0.0001,
                          "close": price + 0.00005, "volume": 1.0,
                          "signed": np.linspace(0.7, 0.99, 100), "sigma_bps": 1.0,
                          "tradable": True, "session_id": 0}, index=idx)
        rows = mtf.replay(f, "fixture")
        self.assertGreater(len(rows), 0)
        for arm in mtf.SPEC["arms"]:
            for delay in (0, 1):
                group = [r for r in rows if r["arm"] == arm and r["delay"] == delay]
                self.assertGreater(len(group), 0)
                prior_exit = pd.Timestamp.min
                for r in group:
                    signal = pd.Timestamp(r["signal_ts"])
                    entry = pd.Timestamp(r["entry_ts"])
                    end = pd.Timestamp(r["exit_bar_ts"])
                    self.assertEqual(entry - signal, pd.Timedelta(minutes=delay + 1))
                    self.assertGreater(signal, prior_exit)
                    self.assertEqual(end - entry, pd.Timedelta(minutes=3))
                    prior_exit = end
        broken = f.drop(idx[62])
        for r in mtf.replay(broken, "fixture"):
            self.assertFalse(pd.Timestamp(r["signal_ts"]) <= idx[62] <= pd.Timestamp(r["exit_bar_ts"]))
        proxy.demo()  # Existing stop-first and stop-gap checks.

    def test_zero_trade_days_and_fail_closed_screen(self):
        sessions = [str(s.date()) for s in pd.date_range("2025-01-01", periods=40)]
        columns = ["symbol", "arm", "delay", "session", "gross_bps"]
        rows = [{"symbol": symbol, "arm": arm, "delay": delay, "session": sessions[-1], "gross_bps": -1.0}
                for symbol in proxy.UNDERLYINGS for arm in mtf.SPEC["arms"] for delay in (0, 1)]
        out = mtf.evaluate(pd.DataFrame(rows), sessions, {"cost": 1.0})
        self.assertEqual(out["verdict"], "STOP_NO_ROBUST_NET_EDGE")
        for pair in out["paired_daily"]:
            self.assertEqual(pair["lift_daily_bps"], 0)
            self.assertEqual(pair["lift_95pct_block_ci"], [0, 0])
            if pair["split"] == "evaluation":
                self.assertAlmostEqual(pair["baseline_daily_bps"], -2 / 19)
        empty = mtf.evaluate(pd.DataFrame(columns=columns), sessions, {"cost": 1.0})
        self.assertEqual(empty["verdict"], "STOP_NO_ROBUST_NET_EDGE")


if __name__ == "__main__":
    unittest.main()
