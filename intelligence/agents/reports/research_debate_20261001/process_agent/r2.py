import sys, json, glob, re, time
sys.path.insert(0, "/home/deepak/void-systems/research"); sys.path.insert(0, "/home/deepak/void-systems/intelligence")
import os; os.chdir("/home/deepak/void-systems")
import numpy as np, pandas as pd
from data.research import a2mom_fragility as F
from data.research.momentum_signal import MomentumParams
from data.research.momentum_study import GRID, oos_selection_excess
from data.research.bar_backtester import period_returns
from agents.research.alpha_statistics import expected_max_sharpe, sharpe_variance_across_trials, deflated_sharpe_ratio as DSR, sample_skewness as SK, sample_kurtosis as KU
W0, W1 = F.WARMUP_SESSIONS, F.WARMUP_SESSIONS + 21
corr = pd.read_csv("/tmp/claude-1000/-home-deepak-void-systems/848d5b79-c60c-4f9a-b2b1-61720204a59c/scratchpad/data_agent/h3_missing_end.csv", parse_dates=["start","end"]).dropna(subset=["missed_ret"])
others = {}
for f in sorted(glob.glob("research/data/analytics/backtest_a2*_20260930.json")):
    a = re.sub(r"_\d{8}\.json$", "", f.split("backtest_")[1])
    if a.startswith(("a2conf", "a2ens", "a2rav", "a2res")):
        others[a] = json.load(open(f))["deflation_series"]["sharpe_per_observation"]
TURN, SLIP = 0.4678436374358302, 2.0
def run(closes, mem, reb, p, warm):
    o = F.run_purged_walk_forward(closes, F.make_momentum_signal(mem, reb, p), capital=F.CAPITAL,
        n_splits=F.N_SPLITS, holding_bars=F.HOLDING_BARS, embargo_bars=F.EMBARGO_BARS,
        instrument_class=F.InstrumentClass.EQUITY_DELIVERY, slippage_bps=F.DEFAULT_SLIPPAGE_BPS,
        bars_per_year=F.TRADING_DAYS_PER_YEAR, warmup_bars=warm, per_instrument_trades=False)
    if p.leg == "longonly": return oos_selection_excess(o, F.CAPITAL, closes, mem).sort_index()
    pr = period_returns(o.test_net_pnl, F.CAPITAL, o.test_rebalance_dates); return pd.Series(pr["ret"].to_numpy(), index=pr["start"])
def be(x):
    x = x.copy()
    for r in corr.itertuples():
        s = x.index[x.index < r.end]
        if len(s) and s[-1] >= r.start - pd.Timedelta(days=1) and r.start >= x.index[0]: x[s[-1]] += r.w * r.missed_ret
    return x
def stats(x): v = x.to_numpy(float); return len(v), v.mean()/v.std(ddof=1), SK(list(v)), KU(list(v)), v.std(ddof=1)
def P(st, sr0, stress=False):
    n, s, sk, ku, sd = st
    if stress: s -= (10 - SLIP) * TURN / 1e4 / sd
    return DSR(s, sr0, n, sk, ku)
A2 = MomentumParams(12, 1, "quintile", "longonly", gross_notional=F.CAPITAL)
sr0s = {}
for end in ("2026-09-04", "2026-09-16"):
    closes, mem, reb = F.inputs(end)
    for warm in (W0, W1):
        sr = {}
        for (fm, sk), cons, leg in GRID:
            p = MomentumParams(fm, sk, cons, leg, gross_notional=F.CAPITAL)
            x = run(closes, mem, reb, p, warm); sr[p.label] = stats(x)[1]
        d = sr["a2mom_12m1_quintile_longonly"] - (0 if warm == W0 else sr0s.get((end, W0, "a2"), 0))
        for shift_others in (False, True):
            pool = list(sr.values()) + [v + (d if (shift_others and warm == W1 and not k.startswith("a2ens")) else 0) for k, v in others.items()]
            s0 = expected_max_sharpe(len(pool), sharpe_variance_across_trials(pool))
            sr0s[(end, warm, shift_others)] = s0
        sr0s[(end, warm, "a2")] = sr["a2mom_12m1_quintile_longonly"]
        x = run(closes, mem, reb, A2, warm)
        for lab, y in (("raw", x), ("BE", be(x))):
            st = stats(y)
            print(end, "warm", warm, lab, "n", st[0], "SR %.4f" % st[1],
                  "| SR0 others-as-doc %.4f P %.4f stress %.4f" % (sr0s[(end, warm, False)], P(st, sr0s[(end, warm, False)]), P(st, sr0s[(end, warm, False)], True)),
                  "| SR0 others-shifted %.4f P %.4f stress %.4f" % (sr0s[(end, warm, True)], P(st, sr0s[(end, warm, True)]), P(st, sr0s[(end, warm, True)], True)), flush=True)
json.dump({str(k): v for k, v in sr0s.items()}, open("/tmp/claude-1000/-home-deepak-void-systems/848d5b79-c60c-4f9a-b2b1-61720204a59c/scratchpad/process_agent/sr0s.json", "w"))
