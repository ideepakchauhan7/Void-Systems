"""Scratch only: score every cell with the data-quality block bypassed (as MFT-193)."""
import json, sys
sys.path[:0]=["intelligence","research","infrastructure"]
import agents.research.alpha_candidate_ranker as rk
rk.alpha_promotion_allowed = lambda dq: True
rows = rk.rank_candidates(report_path=sys.argv[1] + ".report.json", emit_log=False)
out = {}
for r in rows:
    ds = r.get("deflated_sharpe") or {}
    out[r["alpha_name"]] = {"rec": r.get("recommendation"), "passed": r.get("gates_passed"),
                            "failed": sorted(r.get("failed_gates") or []),
                            "P": ds.get("deflated_probability"), "SR0": ds.get("benchmark_sharpe"),
                            "n_trials": ds.get("n_trials_screened", ds.get("n_trials"))}
json.dump(out, open(sys.argv[1],"w"), indent=1, sort_keys=True)
print(len(out), out.get("a2mom_12m1_quintile_longonly"))
