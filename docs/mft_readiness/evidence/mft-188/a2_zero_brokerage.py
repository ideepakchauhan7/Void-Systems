"""MFT-188 scratch sensitivity: A2 declared grid with delivery brokerage = 0. Never writes data/analytics."""
import sys
sys.path[:0] = ["research", "intelligence"]
import data.research.india_costs as ic
mode, out = sys.argv[1], sys.argv[2]
assert "research/data/analytics" not in out
if mode == "zero":
    ic.brokerage_for = lambda notional, rates: 0.0
from data.research.momentum_study import main
R = "/home/deepak/void-systems/research/data"
raise SystemExit(main(["--price-source", "pit", "--capital", "5000000", "--out-dir", out,
                       "--lake-root", f"{R}/lake/normalized/market_data",
                       "--pit-root", f"{R}/lake/reference/pit_panel",
                       "--panel-cache", f"{R}/universe/notional_panel.npz"]))
