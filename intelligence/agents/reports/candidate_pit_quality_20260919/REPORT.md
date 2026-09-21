# Candidate-scoped PIT data quality

Status: **BLOCKED_DATA_QUALITY**  
Global platform quality: **PARTIAL — unchanged and still binding**  
Approved by: **Deepak Chauhan, Founder, 19 September 2026**

The scoped gate binds each assessed candidate to its exact evidence document by SHA-256, the frozen PIT validation, and the conservative next-close / 4 bps / 0.25% participation / +100 bps BE-exit replay. A changed protocol, changed evidence file, missing scope, or non-clean check fails closed.

| Candidate | Scoped classification | Remaining data residual |
|---|---|---|
| `a2mom_12m1_quintile_longonly` | `PARTIAL` | 1 held missing-price name-day; ₹175,829.15 final unliquidated mark |
| `a2rav_12m1_quintile_longonly` | `PARTIAL` | 499 held missing-price name-days; ₹331,729.51 final unliquidated mark |

Both evidence files declare point-in-time data. Their panel dates are unique, prices are positive, raw cells are unambiguous, every adjusted observation has raw lineage, accounting verification passes, and the archived-input hashes match. Those passes do not erase the unresolved held positions.

The two disjoint-universe confirmation documents have no candidate-scoped executable replay and therefore receive no scoped exception. They remain governed by the global platform-quality block.

No candidate was promoted, registered, activated, or sent to paper execution. The next evidence work is to close the remaining MEGH/JPASSOCIAT and Tata Motors DVR successor/settlement paths, eliminate terminal unliquidated marks, rerun the frozen replay, then regenerate this gate.
