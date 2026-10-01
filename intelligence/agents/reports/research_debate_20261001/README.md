# Research debate, 2026-10-01 (MFT-198)

These are the scripts and small outputs behind the four-agent debate on why no cell reaches `PAPER_TRADE`. The findings are in `docs/mft_readiness/evidence/mft-198-2026-10-01.md` and research log entry 128.

**These are post-hoc sensitivities, not research documents.** They change no ranking, gate or panel. They live here, outside `research/data/analytics/`, so the ranker never scores them.

| Folder | Agent | Load-bearing scripts |
|---|---|---|
| `data_agent/` | Data & backtest integrity | `probe*.py` (`probe7.py`: both fixes combined), `h3_missing_end.csv` (the `BE`/`EQ`-only correction), `h2_actions.csv` (demergers, rights issues, arrangements) |
| `process_agent/` | Research process | `stubs*.py` (warmup defect), `r2.py` (both fixes, whole pool), `gsd.py` (group-sequential forward design), `fwd.py` (forward power) |
| `exec_agent/` | Execution & costs | `spreads.py` (L5 cost from the 2026-09-28 replay), `closeprice.py` (official close vs 15:00–15:29 VWAP), `stop_boot.py`/`r2_stop.py` (relative-stop bootstrap), `r2_*.py` |
| `signal_agent/` | Signal design | `sr0.py` (pool benchmark reproduction), `etf_overlap.py`, `a8pool.py` |

The scripts were written in a session scratch directory. Their hard-coded `/tmp/claude-1000/...scratchpad/...` paths, and pickled intermediates that were not copied (`state.pkl`, `snap.pkl`, `excess_daily.pkl`; about 230 MB), must be re-pointed or rebuilt before re-running. Run them from the repo root with `.venv/bin/python` and `AGENT_TEST_MODE=true`, on the panel pinned with `--end-date 2026-09-04`.
