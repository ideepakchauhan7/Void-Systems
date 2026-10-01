import pickle, sys, json, io, csv, zipfile
from pathlib import Path
import numpy as np, pandas as pd

S = Path(sys.argv[1])
st = pickle.load(open(S / "state.pkl", "rb"))
pos, rebs = st["pos"], list(st["rebalances"])
ents = [json.loads(l) for l in open("research/data/lake/reference/pit_panel/entities.jsonl")]
col2isins = {f"NSE_EQ_{e['isins'][0]}": set(e["isins"]) for e in ents}

def bhav(d):
    f = Path("research/data/lake/reference/bhavcopy/raw") / str(d.year) / f"bhav_{d:%Y%m%d}.zip"
    out = {}
    if not f.exists(): return out
    z = zipfile.ZipFile(f); t = z.read(z.namelist()[0]).decode("utf-8", "replace")
    for r in csv.DictReader(io.StringIO(t)):
        u = "TckrSymb" in r
        ser = (r["SctySrs"] if u else r.get("SERIES", "")).strip()
        if ser != "EQ" or (u and r.get("FinInstrmTp", "").strip() != "STK"): continue
        k = ("ISIN", "HghPric", "LwPric", "ClsPric", "PrvsClsgPric") if u else ("ISIN", "HIGH", "LOW", "CLOSE", "PREVCLOSE")
        try: out[r[k[0]].strip()] = tuple(float(r[x]) for x in k[1:])
        except ValueError: pass
    return out

BANDS = (0.02, 0.05, 0.10, 0.20)
def locked(h, l, c, p, up):
    if p <= 0: return False
    move = c / p - 1
    if up: return c >= h - 1e-9 and any(abs(move - b) < 0.0015 for b in BANDS)
    return c <= l + 1e-9 and any(abs(move + b) < 0.0015 for b in BANDS)

buys = sells = lb = ls = 0
prev = pd.Series(0.0, index=pos.columns)
for d in rebs:
    cur = pos.loc[d]
    b = bhav(d)
    for n in cur.index[(cur > 0) & (prev == 0)]:
        row = next((b[i] for i in col2isins.get(n, ()) if i in b), None)
        if row: buys += 1; lb += locked(*row, True)
    for n in cur.index[(cur == 0) & (prev > 0)]:
        row = next((b[i] for i in col2isins.get(n, ()) if i in b), None)
        if row: sells += 1; ls += locked(*row, False)
    prev = cur
print(f"entries {buys}, at locked upper circuit {lb} ({lb/buys:.1%}); exits {sells}, at locked lower circuit {ls} ({ls/max(sells,1):.1%})")
