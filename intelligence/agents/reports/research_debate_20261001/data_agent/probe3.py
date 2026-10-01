import pickle, sys, json, glob, re, io, csv, zipfile
from pathlib import Path
from datetime import datetime
import numpy as np, pandas as pd
from data.research.corporate_actions import classify

S = Path(sys.argv[1])
st = pickle.load(open(S / "state.pkl", "rb"))
closes, membership, rebs, pos = st["closes"], st["membership"], st["rebalances"], st["pos"]
periods = pd.read_csv(S / "periods.csv", parse_dates=["start", "end"])
ents = [json.loads(l) for l in open("research/data/lake/reference/pit_panel/entities.jsonl")]
isin2col = {}
col2isins = {}
for e in ents:
    col = f"NSE_EQ_{e['isins'][0]}"
    col2isins.setdefault(col, set()).update(e["isins"])
    for i in e["isins"]:
        isin2col[i] = col

BH = Path("research/data/lake/reference/bhavcopy/raw")
_cache = {}
def bhav(day):
    d = pd.Timestamp(day)
    if d in _cache: return _cache[d]
    f = BH / str(d.year) / f"bhav_{d:%Y%m%d}.zip"
    out = {}
    if f.exists():
        z = zipfile.ZipFile(f); t = z.read(z.namelist()[0]).decode("utf-8", "replace")
        for r in csv.DictReader(io.StringIO(t)):
            if "TckrSymb" in r:
                if r.get("FinInstrmTp", "").strip() != "STK": continue
                isin, ser, cl = r["ISIN"].strip(), r["SctySrs"].strip(), r["ClsPric"]
            else:
                isin, ser, cl = r.get("ISIN", "").strip(), r.get("SERIES", "").strip(), r.get("CLOSE")
            try: out[isin] = (ser, float(cl))
            except (TypeError, ValueError): pass
    _cache[d] = out
    return out

# ---- H3: held names with no end-of-period price: where did they go?
w_all = pos
rows = []
for p in periods.itertuples():
    w = pos.loc[p.start]; w = w[w != 0]
    pe = closes.loc[p.end, w.index]
    for n in pe.index[pe.isna()]:
        s = closes.loc[p.start:p.end, n].dropna()
        d0 = s.index[-1]
        b0, b1 = bhav(d0), bhav(p.end)
        isins = col2isins.get(n, {n.replace("NSE_EQ_", "")})
        raw0 = next((b0[i][1] for i in isins if i in b0), np.nan)
        hit = next(((i, b1[i]) for i in isins if i in b1), None)
        rows.append(dict(name=n, start=p.start.date(), end=p.end.date(), last_eq=d0.date(), w=w[n],
                         series_at_end=hit[1][0] if hit else "GONE",
                         missed_ret=(hit[1][1] / raw0 - 1) if hit and raw0 > 0 else np.nan))
h3 = pd.DataFrame(rows)
h3.to_csv(S / "h3_missing_end.csv", index=False)
print("H3 held name-periods without end price:", len(h3))
print(h3.series_at_end.value_counts().to_dict())
ok = h3[h3.series_at_end != "GONE"]
print("  still listed in other series: missed raw return mean %.1f%%, median %.1f%%, sum(w*ret) over all periods = %+.2f%% of book (%d obs)"
      % (ok.missed_ret.mean()*100, ok.missed_ret.median()*100, (ok.w*ok.missed_ret).sum()*100, len(ok)))
print("  per-period impact on excess: %+.2f bps/period avg" % ((ok.w*ok.missed_ret).sum()/len(periods)*1e4))
print(ok.sort_values("missed_ret").to_string(index=False, max_rows=80))

# ---- H2: demergers / rights / arrangements among universe members and holdings
acts = []
for f in sorted(glob.glob("research/data/lake/reference/corporate_actions/raw/*.jsonl")):
    for l in open(f):
        d = json.loads(l); subj = (d.get("subject") or "").strip()
        k = classify(subj)
        low = subj.lower()
        if k in ("demerger", "rights") or (k == "other" and re.search(r"arrangement|amalgam|spin|reduction|sheme", low)):
            try: ex = pd.Timestamp(datetime.strptime(d["exDate"], "%d-%b-%Y"))
            except Exception: continue
            acts.append(dict(isin=d["isin"], symbol=d["symbol"], ex=ex, kind=k if k != "other" else "arrangement", subject=subj[:70]))
acts = pd.DataFrame(acts).drop_duplicates(["isin", "ex", "kind"])
held_prev = pos.shift(1).fillna(0.0)  # exposure earning bar t
out = []
idx = closes.index
for a in acts.itertuples():
    col = isin2col.get(a.isin)
    if col is None or col not in closes.columns: continue
    j = idx.searchsorted(a.ex)
    if j >= len(idx) or j == 0: continue
    day = idx[j]
    r = closes[col].iloc[j] / closes[col].iloc[j-1] - 1 if np.isfinite(closes[col].iloc[j-1]) else np.nan
    mem = bool(membership[col].iloc[j])
    w = float(held_prev[col].iloc[j])
    # was it in the formation window of any rebalance where it was a member? (12 months after ex-date)
    later = [d for d in rebs if day < d <= day + pd.Timedelta(days=395) and membership.loc[d, col]]
    out.append(dict(col=col, symbol=a.symbol, ex=day.date(), kind=a.kind, member=mem, held_w=w, exday_ret=r,
                    selected_after=sum(pos.loc[d, col] > 0 for d in later), member_rebs_after=len(later), subject=a.subject))
h2 = pd.DataFrame(out)
h2.to_csv(S / "h2_actions.csv", index=False)
print("\nH2 events mapped to panel:", len(h2), h2.kind.value_counts().to_dict())
m = h2[h2.member]
print("  among liquid-500 members at ex-date:", len(m), m.kind.value_counts().to_dict())
print("  member ex-day return mean by kind (%):", (m.groupby("kind").exday_ret.mean()*100).round(2).to_dict(),
      "median:", (m.groupby("kind").exday_ret.median()*100).round(2).to_dict())
hh = h2[h2.held_w > 0]
print("  HELD by a2mom on ex-date:", len(hh), hh.kind.value_counts().to_dict(),
      "book impact sum(w*r) = %+.2f%% total, %+.2f bps/period" % ((hh.held_w*hh.exday_ret).sum()*100, (hh.held_w*hh.exday_ret).sum()/len(periods)*1e4))
print(hh[["symbol", "ex", "kind", "held_w", "exday_ret", "subject"]].sort_values("exday_ret").to_string(index=False))
print("  member events: rebalances in next 13m where still member:", int(m.member_rebs_after.sum()), " of which a2mom selected it:", int(m.selected_after.sum()))
big = m[(m.kind != "rights") & (m.exday_ret < -0.15)]
print("  member non-rights events with ex-day drop < -15%:", len(big)); print(big[["symbol","ex","kind","exday_ret","member_rebs_after","selected_after"]].to_string(index=False))
