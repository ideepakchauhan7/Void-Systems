import pickle, sys, json, importlib.util
from pathlib import Path
import numpy as np, pandas as pd

S = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("p3", S / "probe3.py")
st = pickle.load(open(S / "state.pkl", "rb"))
closes, membership, rebs, pos = st["closes"], st["membership"], st["rebalances"], st["pos"]
periods = pd.read_csv(S / "periods.csv", parse_dates=["start", "end"])
h2 = pd.read_csv(S / "h2_actions.csv", parse_dates=["ex"])
ents = [json.loads(l) for l in open("research/data/lake/reference/pit_panel/entities.jsonl")]
col2isins = {f"NSE_EQ_{e['isins'][0]}": set(e["isins"]) for e in ents}
# reuse bhav reader without running probe3's main body
src = (S / "probe3.py").read_text().split("# ---- H3")[0]
ns = {}; exec(src.replace("S = Path(sys.argv[1])", f"S = Path({str(S)!r})"), ns); bhav = ns["bhav"]

# ---- universe side of H3: names dropped from the EW benchmark for lacking an end price
miss_u, n_u = 0.0, 0
for p in periods.itertuples():
    m = [n for n in membership.columns[membership.loc[p.start].to_numpy()] if np.isfinite(closes.loc[p.start, n])]
    pe = closes.loc[p.end, m]; dead = pe.index[pe.isna()]
    tot = 0.0; k = 0
    for n in dead:
        s = closes.loc[p.start:p.end, n].dropna(); d0 = s.index[-1]
        b0, b1 = bhav(d0), bhav(p.end); isins = col2isins.get(n, {n[7:]})
        raw0 = next((b0[i][1] for i in isins if i in b0), np.nan)
        hit = next((b1[i][1] for i in isins if i in b1), None)
        if hit is not None and raw0 > 0:
            # benchmark dropped this name; true contribution = its full-period return; approx missed part
            full = (s.iloc[-1] / s.iloc[0]) * (hit / raw0) - 1
            tot += full; k += 1
    # benchmark as coded averaged over survivors; corrected = include the k recovered names
    if k:
        surv = (pe.dropna() / closes.loc[p.start, pe.dropna().index] - 1)
        corr = (surv.sum() + tot) / (len(surv) + k)
        miss_u += corr - surv.mean(); n_u += k
print("H3 universe: recovered %d dropped names; benchmark change if included: %+.2f bps/period" % (n_u, miss_u / len(periods) * 1e4))

# ---- H2 universe side: fake demerger/arrangement/rights ex-day drops inside members' periods
drag_u = 0.0
for p in periods.itertuples():
    m = set(membership.columns[membership.loc[p.start].to_numpy()])
    ev = h2[(h2.ex > p.start) & (h2.ex <= p.end) & h2.col.isin(m) & h2.exday_ret.notna()]
    drag_u += ev.exday_ret.sum() / max(len(m), 1)
held = h2[h2.held_w > 0].dropna(subset=["exday_ret"])
drag_b = (held.held_w * held.exday_ret).sum()
print("H2 fake ex-day drops: universe %+.2f bps/period, book %+.2f bps/period, net effect on excess %+.2f bps/period (%+.2f %%/yr)"
      % (drag_u / len(periods) * 1e4, drag_b / len(periods) * 1e4, (drag_b - drag_u) / len(periods) * 1e4, (drag_b - drag_u) / len(periods) * 1200))

# ---- 1-day-late entry with the universe lagged identically
r0 = closes.pct_change(fill_method=None).fillna(0.0)
ex_now, ex_lag = [], []
idx = closes.index
for p in periods.itertuples():
    w = pos.loc[p.start]; w = w[w != 0]
    m = [n for n in membership.columns[membership.loc[p.start].to_numpy()] if np.isfinite(closes.loc[p.start, n])]
    i0, i1 = idx.get_loc(p.start), idx.get_loc(p.end)
    if i1 + 1 >= len(idx): continue
    for (a, b, out) in ((i0, i1, ex_now), (i0 + 1, i1 + 1, ex_lag)):
        days = idx[a + 1:b + 1]
        out.append(float((r0.loc[days, w.index] * w).sum(axis=1).sum()) - float(r0.loc[days, m].mean(axis=1).sum()))
for lab, x in (("same-close entry", ex_now), ("next-close entry", ex_lag)):
    x = np.array(x); print("%s excess %+.1f bps/period t %.2f" % (lab, x.mean() * 1e4, x.mean() / x.std(ddof=1) * np.sqrt(len(x))))

# ---- H1: the 875-name minute universe vs PIT
lst = [l.strip().split("|")[1] for l in open("research/data/universe/intraday_backfill_universe.txt") if l.strip()]
isin2ent = {i: e for e in ents for i in e["isins"]}
found = [isin2ent.get(i) for i in lst]
print("H1 875 list: mapped to PIT entities %d; last_date >= 2026-08-01: %d; first_date: min %s"
      % (sum(f is not None for f in found), sum(1 for f in found if f and f["last_date"] >= "2026-08-01"),
         min(f["first_date"] for f in found if f)))
print("   listed after 2022-01-01:", sum(1 for f in found if f and f["first_date"] > "2022-01-01"))
mm = membership.loc["2022-01-01":]
ever = set(mm.columns[mm.any(axis=0).to_numpy()])
lstcols = {f"NSE_EQ_{f['isins'][0]}" for f in found if f}
dead = [c for c in ever if any(e["last_date"] < "2026-08-01" for e in ents if f"NSE_EQ_{e['isins'][0]}" == c)]
print("   PIT liquid-500 ever-members 2022->: %d; in 875 list: %d; not in list: %d; ever-members that stopped printing EQ before 2026-08: %d, of which in list: %d"
      % (len(ever), len(ever & lstcols), len(ever - lstcols), len(dead), len(set(dead) & lstcols)))
