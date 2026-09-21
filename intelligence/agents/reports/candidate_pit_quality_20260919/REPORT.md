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

---

## Addendum — 2026-09-21 (reconciliation, not a re-approval)

**Added by:** Claude Code session, closing blocker B2 on the
`a2mom_12m1_quintile_longonly` promotion evidence pack.
**Nothing above this line was altered.** The Founder approval dated
2026-09-19 stands exactly as recorded. This addendum only states which
artifact governs and why the body above reads as it does.

### The body above is stale, and the gap is 18 minutes

| Artifact | Written | Says |
|---|---|---|
| **REPORT.md body (above)** | 2026-09-19 **13:06** | `a2mom` scoped `PARTIAL`; "1 held missing-price name-day; ₹175,829.15 final unliquidated mark"; status `BLOCKED_DATA_QUALITY` |
| `residual_protocol.json` | 13:23 | the protocol for resolving exactly those residuals |
| `residual_audit.json` | 13:24 | book `raw`: `status COMPLETE`, `unresolved_held_missing_price_name_days: 0`, `unresolved_unliquidated_mark_inr: 0.0` |
| `protocol.json` | 13:24 | binds both candidates by evidence path + scenario; carries the same Founder approval |
| **`intelligence/agents/signals/research_candidate_pit_quality.json`** | **13:24:39** | `summary: {assessed: 2, research_clean: 1, blocked: 1}` |

The body above was written **before** the residual work it names as "the next
evidence work" was carried out. That work then completed for the `raw` book in
the following 18 minutes, driving `a2mom`'s residuals to zero. The body was
never regenerated, so it preserves the pre-resolution state.

**The governing artifact is the signal**, `research_candidate_pit_quality.json`
(sha256 `bf377f1846b774e6936980547ea6b8626611051d3a659c9688fc4afd41d49f50`).
That is the only file in this directory tree that
`agents/research/alpha_candidate_ranker.py` reads
(`CANDIDATE_DATA_QUALITY_PATH`). It hash-pins `protocol.json`
(`a8d61c04ee4119ca60f9146b0013b52bcf4d17b4fcff230d126dd3b5f692c056`) and each
candidate's evidence document, and fails closed if either moves. Neither
`REPORT.md` nor `residual_audit.json` is hash-pinned or read by any code.

Live ranker output on 2026-09-21, at commit `7086d9fa`:
`a2mom_12m1_quintile_longonly` → scoped `RESEARCH_CLEAN`, 15 of 15 checks pass,
10 of 10 gates pass, `recommendation: PAPER_TRADE`.
`a2rav_12m1_quintile_longonly` remains **blocked**, unchanged from the body
above — 499 held missing-price name-days, ₹162,953.80 unliquidated, the
Tata Motors DVR (`IN9155A01020`) holder-specific successor path that
`residual_audit.json` records as unresolvable without a registrar statement.

### `residual_audit.json: promotion_allowed: false` is not contradicted

That top-level flag reads like a verdict on the candidate. It is not, and it
does not conflict with `PAPER_TRADE`. The Founder's own approval, recorded in
`CLAUDE.md` on 2026-09-19 before the ranker was changed, draws exactly this
line:

> "The scoped gate **may change a research recommendation**, but it does not
> register a strategy, start paper trading, satisfy MFT-022, or authorize live
> activation."

`PAPER_TRADE` is the ranker's **research recommendation** — the thing the scoped
gate is permitted to change. `promotion_allowed: false` is the separate and
still-true statement that this data gate authorizes no registration, no paper
execution and no live activation. The body's sentence *"No candidate was
promoted, registered, activated, or sent to paper execution"* remains **true as
of this addendum**: no pack is approved, `strategy_registry` holds no enabled
name, `strategy_factory.h` constructs only `ObserveOnlyStrategy` and the
paper-only `paper_smoke` diagnostic, and
`runtime/upstox_paper_validation_sessions.jsonl` does not exist.

### What is therefore established, and what is not

- **Established:** the three artifacts are consistent. There is no factual
  disagreement to resolve — only stale prose (13:06) beside a completed
  resolution (13:24), and a correctly-scoped flag whose name is easy to
  over-read.
- **Not established, and out of scope here:** whether `a2mom_12m1_quintile_longonly`
  should be promoted. That is MFT-022's question, needs the pack at
  `docs/mft_readiness/promotion_evidence_pack/a2mom_12m1_quintile_longonly.md`
  approved by Head of Trading, and that pack still carries three open blockers
  (B3, B4, B5).

**Recommended housekeeping, not done here** because it would mean editing a
Founder-approved artifact's findings rather than annotating them: regenerate
this REPORT.md from the 13:24 signal so the body and the signal agree without an
addendum, and rename `residual_audit.json`'s `promotion_allowed` to something
that cannot be read as a candidate verdict (e.g. `authorizes_registration`).
