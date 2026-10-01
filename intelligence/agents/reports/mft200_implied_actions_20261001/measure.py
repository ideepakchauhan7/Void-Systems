import sys, pandas as pd, numpy as np
from pathlib import Path
from data.research.momentum_study import load_closes_pit, pit_notional_panel
from data.research.liquid_universe import select_universe, UniverseParams
S=sys.argv[1]; res={}
for k in sys.argv[2:]:
    root=Path(k if k.startswith("/") or k.startswith("research") else S+"/"+k)
    c,_=load_closes_pit(root, end="2026-09-04")
    m=select_universe(pit_notional_panel(root, end="2026-09-04").reindex_like(c), UniverseParams(target_size=500))
    r=c.pct_change(fill_method=None)
    mem=m.shift(1).fillna(False).astype(bool)
    ext=((r<=-0.45)|(r>=1))&mem
    allx=((r<=-0.45)|(r>=1))
    print(f"{k:>40}: cols {c.shape[1]}, all extreme days {int(allx.values.sum())}, member extreme days {int(ext.values.sum())}, member days <=-25% {int(((r<=-0.25)&mem).values.sum())}")
    res[k]=set(ext.stack()[lambda s: s].index)
