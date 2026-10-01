import pickle, sys, json, glob, re
from pathlib import Path
import numpy as np, pandas as pd

S = Path(sys.argv[1])
st = pickle.load(open(S / "state.pkl", "rb"))
closes, membership, rebs, pos = st["closes"], st["membership"], st["rebalances"], st["pos"]
rets = closes.pct_change(fill_method=None)
r0 = rets.fillna(0.0)
rebs = [d for d in rebs if pos.loc[d].abs().sum() > 0]
rows = []
for a, b in zip(rebs[:-1], rebs[1:]):
    w = pos.loc[a]; w = w[w != 0]
    days = closes.loc[a:b].index[1:]
    # engine: constant notional, gap returns zeroed
    eng = float((r0.loc[days, w.index] * w).sum(axis=1).sum())
    # buy-and-hold drift, delisted/no end price -> carried at last print (ffill) ; vs dropped
    win = closes.loc[a:b, w.index]
    pa, pb_ff, pb = win.iloc[0], win.ffill().iloc[-1], win.iloc[-1]
    bh_last = float(((pb_ff / pa - 1) * w).sum())
    ok = pb.notna()
    bh_drop = float(((pb[ok] / pa[ok] - 1) * w[ok]).sum() / w[ok].sum()) if ok.any() else np.nan
    # 1-day-late entry: enter at close of next session, exit at close of next-month's next session
    nxt = closes.index[closes.index.get_loc(a) + 1]
    j = closes.index.get_loc(b) + 1
    if j < len(closes.index):
        nb = closes.index[j]
        days2 = closes.loc[nxt:nb].index[1:]
        lag = float((r0.loc[days2, w.index] * w).sum(axis=1).sum())
    else:
        lag = np.nan
    # universe B&H (benchmark as coded: drop names without end price) and constant-notional universe
    m = membership.columns[membership.loc[a].to_numpy()]
    m = [n for n in m if np.isfinite(closes.loc[a, n])]
    ua, ub = closes.loc[a, m], closes.loc[b, m]
    u_ok = ub.notna()
    u_bh = float((ub[u_ok] / ua[u_ok] - 1).mean())
    u_bh_ff = float((closes.loc[a:b, m].ffill().iloc[-1] / ua - 1).mean())
    u_eng = float(r0.loc[days, m].mean(axis=1).sum())
    # held names with no print at period end, and names that never print again
    dead = [n for n in w.index if pd.isna(pb[n])]
    never = [n for n in dead if closes.loc[b:, n].notna().sum() == 0]
    # gap returns lost by the engine: held name returns where previous close NaN but current present
    gap = (rets.loc[days, w.index].isna() & closes.loc[days, w.index].notna())
    rows.append(dict(start=a, end=b, n=len(w), eng=eng, bh_last=bh_last, bh_drop=bh_drop, lag=lag,
                     u_bh=u_bh, u_bh_ff=u_bh_ff, u_eng=u_eng, dead=len(dead), never=len(never),
                     never_names=",".join(never), gap_bars=int(gap.values.sum()),
                     u_dead=int((~u_ok).sum())))
df = pd.DataFrame(rows)
df.to_csv(S / "periods.csv", index=False)
bp = lambda x: f"{x*1e4:+.1f}"
print("periods", len(df), "mean names", df.n.mean().round(1))
for c in ["eng", "bh_last", "bh_drop", "lag", "u_bh", "u_bh_ff", "u_eng"]:
    print(f"{c:8s} mean bps/period {bp(df[c].mean())}")
ex = df.eng - df.u_bh
print("excess eng - u_bh (as coded): mean", bp(ex.mean()), "t", round(ex.mean()/ex.std(ddof=1)*np.sqrt(len(ex)),2), "ann %", round(ex.mean()*12*100,2))
for alt, lab in [(df.bh_last - df.u_bh_ff, "B&H both, delisted at last print"), (df.bh_drop - df.u_bh, "B&H both, drop no-end-price"),
                 (df.lag - df.u_bh, "1-day-late entry vs u_bh"), (df.eng - df.u_eng, "const-notional both")]:
    print(f"{lab:38s} mean {bp(alt.mean())} t {alt.mean()/alt.std(ddof=1)*np.sqrt(len(alt)):.2f} ann% {alt.mean()*1200:.2f}")
print("rebalancing mismatch (eng - bh_last) mean bps", bp((df.eng - df.bh_last).mean()), "universe (u_eng - u_bh_ff)", bp((df.u_eng-df.u_bh_ff).mean()))
print("held names w/o end price:", int(df.dead.sum()), "never print again:", int(df.never.sum()), "gap bars lost:", int(df.gap_bars.sum()), "universe names dropped from benchmark:", int(df.u_dead.sum()))
print("never-print names:", sorted(set(",".join(df.never_names).split(",")) - {""}))
# correlation of excess with that of first/second half split by era
half = len(df)//2
print("excess by half (bps):", bp(ex.iloc[:half].mean()), bp(ex.iloc[half:].mean()))
