# Raw Momentum Forward Holdout

Status: **ACCUMULATING_FIRST_COMPLETE_MONTH**  
Promotion allowed: **false**  
Activation allowed: **false**

The unchanged `a2mom_12m1_quintile_longonly` specification is frozen for observations strictly after 17 September 2026. The verified NSE point-in-time panel now ends on 18 September 2026, providing one untouched post-cutoff session but no complete post-cutoff monthly decision.

The observer verifies hashes for the momentum signal, study, universe, and PIT-panel implementations on every run. It excludes the cutoff date, excludes the terminal partial month, and writes advisory target weights only for newly completed post-cutoff month ends. Existing decision rows are immutable; a recomputed mismatch fails closed.

Current result (19 September 2026):

- Post-cutoff sessions: 1
- Complete post-cutoff decisions: 0
- Advisory decisions appended: 0
- Orders emitted: 0
- Source hashes verified: yes

Run after the official NSE PIT panel has been refreshed:

```bash
PYTHONPATH=research:intelligence .venv/bin/python -m data.research.momentum_forward_holdout
```

At least 12 complete post-cutoff monthly decisions are required before an annual summary. This forward ledger does not override the global `PARTIAL` quality signal, paper-validation requirements, approval controls, or operational gates.
