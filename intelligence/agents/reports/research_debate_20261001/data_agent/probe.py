"""Read-only integrity probes on the a2mom PIT setup. Writes only to scratch."""
import json, re, glob, pickle, sys
from pathlib import Path
import numpy as np, pandas as pd

from data.research.momentum_study import load_closes_pit, pit_notional_panel, PIT_PANEL_ROOT
from data.research.liquid_universe import UniverseParams, select_universe, rebalance_dates
from data.research.momentum_signal import MomentumParams, momentum_positions

OUT = Path(sys.argv[1])
END = "2026-09-04"
notional = pit_notional_panel(PIT_PANEL_ROOT, end=END)
membership = select_universe(notional, UniverseParams(target_size=500))
rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index) if bool(membership.loc[d].any())])
closes, _ = load_closes_pit(PIT_PANEL_ROOT, end=END)
membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
params = MomentumParams(12, 1, "quintile", "longonly", gross_notional=1.0)
pos = momentum_positions(closes, membership, rebalances, params)
pickle.dump(dict(closes=closes, membership=membership, rebalances=rebalances, pos=pos), open(OUT / "state.pkl", "wb"))
print("closes", closes.shape, closes.index[0].date(), closes.index[-1].date(), "rebalances", len(rebalances))
