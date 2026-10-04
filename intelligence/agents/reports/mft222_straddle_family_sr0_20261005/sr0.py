import sys, math, numpy as np
sys.path[:0] = ["research", "intelligence"]
from data.research import straddle_study as ss, intraday_straddle_study as isd
from agents.research.alpha_statistics import expected_max_sharpe
chain = ss.load_chain(); spot, fut = ss.load_spot_and_futures()
rows = []   # (name, sharpe per observation, observations per year)
for e, k in ss.GRID:
    st = ss.build_straddles(chain, e, k)
    for hedged in (False, True):
        r = (ss.evaluate_hedged(st, spot, fut, gross_notional=5e6, slippage_bps=25.0) if hedged
             else ss.evaluate(st, gross_notional=5e6, slippage_bps=25.0))
        x = r["net_bps"]; rows.append((f"a11{'b' if hedged else ''}_e{e}_k{k:+d}", x.mean()/x.std(ddof=1), 50.0))
o = isd.load_option_minutes(isd.OPTIONS_MINUTE_LAKE); s = isd.load_spot_minutes(isd.LAKE_ROOT)
for name, w in (("a12", ("11:00", "15:29")), ("m1", ("09:30", "11:00"))):
    t = isd.build_session_trades(o, s, entry_time=w[0], exit_time=w[1])
    net = np.array([x.gross_bps - isd.cost_bps(x, isd.DECLARED_OPTION_SLIPPAGE_BPS) for x in t])
    rows.append((name, net.mean()/net.std(ddof=1), 245.0))
rows += [("h1 (log 109)", -4.07/18.08, 175.0), ("h2 (log 109)", 0.25/20.96, 50.0)]
for basis in ("per observation", "per month"):
    sr = np.array([r[1] * (1 if basis == "per observation" else math.sqrt(r[2]/12)) for r in rows])
    v = sr.var(ddof=1)
    print(f"{basis}: n={len(sr)} mean {sr.mean():+.3f} sd {sr.std(ddof=1):.3f} -> SR0(N=23) {expected_max_sharpe(23, v):.4f}")
for r in rows: print(f"  {r[0]:16s} {r[1]:+.3f}/obs  {r[1]*math.sqrt(r[2]/12):+.3f}/month")
