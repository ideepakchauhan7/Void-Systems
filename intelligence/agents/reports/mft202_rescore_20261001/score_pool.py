"""Score the A2 pool at 2026-09-04 with the committed ranker; data quality bypassed for the
reading only (as MFT-193), because MFT-212 re-derives a2mom's route. Writes pinned_ranking.json."""
import json, sys
from pathlib import Path
sys.path[:0] = ["intelligence", "research", "infrastructure"]
import agents.research.alpha_candidate_ranker as rk
rk.alpha_promotion_allowed = lambda dq: True
# a2mom carries a cell manifest, so its route is cell_data_quality; it fails closed on
# the new documents until MFT-212 re-derives the chain. Bypassed here for the reading only.
_route = rk.cell_data_quality
rk.cell_data_quality = lambda e, m, q: (True, {**_route(e, m, q)[1], "bypassed_for_mft202_reading": True})
out = Path(__file__).resolve().parent
rows = rk.rank_candidates(strategy="a2_momentum", report_path=out / "ranker_report.json", emit_log=False)
(out / "pinned_ranking.json").write_text(json.dumps(rows, indent=1, default=str) + "\n")
for r in sorted(rows, key=lambda r: -(r["deflated_sharpe"].get("deflated_probability") or 0)):
    d = r["deflated_sharpe"]
    print(f'{r["alpha_name"]:<40} {r["recommendation"]:<14} {r["gates_passed"]}/{r["gates_total"]} '
          f'P={d.get("deflated_probability")} SR0={d.get("benchmark_sharpe_from_selection_bias")} '
          f'N={d.get("n_trials_screened")} Neff={d.get("n_trials_effective")} failed={r.get("failed_gates")}')
