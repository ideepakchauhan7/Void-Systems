"""MFT-229 probe: join AMFI NAV history to raw NSE bhavcopy closes by ISIN. Counts only: no
premium or discount statistic is computed, so no effect size is seen before a cell is declared.

  .venv/bin/python etf_join.py <AMFI NAV history .txt> <bhav_YYYYMMDD.zip>

AMFI history: https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt=DD-Mon-YYYY&todt=DD-Mon-YYYY
"""
import csv, io, sys, zipfile
from pathlib import Path
def navs(path):
    out = {}
    for line in open(path, encoding="utf-8", errors="ignore"):
        p = line.strip().split(";")
        if len(p) == 8 and p[4].startswith("INF"):
            try: out[p[4]] = float(p[6])
            except ValueError: pass
    return out
def closes(zpath):
    z = zipfile.ZipFile(zpath); name = z.namelist()[0]
    r = csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8", errors="ignore"))
    out = {}
    for row in r:
        row = {k.strip().upper(): (v or "").strip() for k, v in row.items() if k}
        isin = row.get("ISIN") or row.get("ISIN_CODE") or row.get("ISIN ")
        c = row.get("CLOSE") or row.get("CLSPRIC") or row.get("CLOSE_PRICE")
        if isin and isin.startswith("INF") and c:
            out[isin] = float(c)
    return out
nav, cl = navs(sys.argv[1]), closes(sys.argv[2])
both = [i for i in nav if i in cl]
sane = [i for i in both if 0.9 < cl[i] / nav[i] < 1.1]
print(f"{Path(sys.argv[2]).name}: AMFI NAVs with an INF ISIN {len(nav)}, bhavcopy INF closes {len(cl)}, joined {len(both)}, unit-sane (±10%) {len(sane)}")
