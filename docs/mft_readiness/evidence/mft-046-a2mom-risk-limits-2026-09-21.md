# MFT-046 risk-limit loosening record — a2mom_12m1_quintile_longonly

**Status:** ✅ **APPROVED 2026-09-21 by Deepak Chauhan, Founder. Applied 2026-09-21.**
**Drafted by:** Claude Code session, 2026-09-21
**Policy:** `docs/mft_readiness/risk_limit_change_control_policy.md` (MFT-046, in force 2026-09-10)
**Baseline:** MFT-041 (`docs/mft_readiness/evidence/mft-041-2026-09-10.md`)
**Repo state:** commit `387d4826` (tree clean)

> **Approval provenance.** This record was drafted unsigned by a Claude Code
> session and committed in that state (`8ac63859`), because MFT-046 requires the
> record to exist *before* the config write and forbids an AI session authoring
> the approval. **Deepak Chauhan, Founder, approved both values explicitly in
> writing on 2026-09-21**, having been shown the exact fields, old and new values,
> the two rejected alternatives, and the `daily_loss_limit` caveat in §3. The
> session did not select the values unilaterally: the recommendation was stated,
> the alternatives were presented, and the approver chose. This signed version was
> committed before `config.yaml` was written.

---

## 1. Why this is being asked for

`a2mom_12m1_quintile_longonly` is the first research candidate to reach
`PAPER_TRADE` (10/10 gates) in sixteen hypothesis families. Its promotion
evidence pack
(`docs/mft_readiness/promotion_evidence_pack/a2mom_12m1_quintile_longonly.md`)
carries blocker **B4**: as sized, the strategy cannot pass pre-trade `RiskGate`.

The book is **₹5,000,000 gross across 106 concurrent legs** = **₹47,170 per leg**
= **138.8 shares** at the ₹339.86 median close.

**Two fields breach. Three others were checked and do not.**

| Field | Current | Required | Verdict |
|---|---|---|---|
| `max_gross_exposure` | ₹2,000,000 | ₹5,000,000 | **BREACH — 2.50×** |
| `max_position_qty` | 100 sh | 138.8 sh | **BREACH — 1.39×** |
| `max_order_value` | ₹50,000 | ₹47,170 | ok (0.94×, 6% headroom) |
| `max_symbol_notional` | ₹100,000 | ₹47,170 | ok (0.47×) |
| `max_single_order_qty` | 25 sh | 25 sh | ok — 6 child slices instead of MFT-041's 4 |

> **Correction to the evidence pack.** The pack's Section 6 listed
> `max_order_value` as a third breach "binding at 1.06×". That is wrong: ₹47,170
> is **below** ₹50,000, so a full un-sliced leg fits with 6% headroom, and with
> slicing each child order is ~₹8,497. Only two fields breach. The pack has been
> corrected.

---

## 2. The fields to be raised

### 2.1 `max_gross_exposure`: ₹2,000,000 → ₹5,000,000 (paise 200,000,000 → 500,000,000)

**This is the substantive decision, and it is not merely a number being too small.**
MFT-041 §4.5 derived ₹2M as **40% of ₹5M target capital (≈54 nominal legs)** — a
deliberate *partial-deployment* cap for a mid-frequency stat-arb book that is
flat much of the time. `a2mom` is a **fully-invested long-only cash book**: it
holds 106 legs continuously and rebalances monthly. The existing cap does not
express an oversight of size; it expresses a **different strategy posture**.

Raising it to ₹5,000,000 sets gross exposure equal to target capital — i.e. the
book may be fully deployed and no more. It is **100% of capital, never above it**,
so it cannot authorise leverage.

**Justification for choosing this over the alternatives** (both considered and rejected):

- *Resize the book to ₹2M instead:* no loosening, but it invalidates the
  candidate's evidence. Capacity, granularity and net edge in pack Sections 1
  and 3 were all computed at ₹5M; ₹2M gives ₹18,868/leg ≈ 55 shares, walking
  toward the ~₹2M whole-share floor CLAUDE.md warns turns the backtest into
  something that "stops describing anything tradable". The candidate would need
  a full re-run with uncertain gate margins.
- *Interim value (e.g. ₹3M):* still a loosening, still needs the re-run, and
  leaves the book partially deployed with no evidence at that size.

### 2.2 `max_position_qty`: 100 → 500 shares

MFT-041 §4.2/4.3 derived 100 as `4 × max_single_order_qty`. CLAUDE.md
(2026-09-05) records the defect directly: *"a quantity cap cannot express a
notional book — 100 shares is ₹63,000 in a median ₹629 name and ₹10,000 in a
₹100 one, so the cap binds hardest exactly where it matters least."*

**MFT-038 already fixed this properly** by adding `max_symbol_notional` =
₹100,000, giving `RiskGate` two-dimensional enforcement. That notional cap
admits this strategy's ₹47,170 leg at **0.47×** and is what genuinely bounds
per-name risk.

Where each cap binds first:

| `max_position_qty` | share cap binds below | leg breaches below |
|---|---|---|
| 100 (current) | ₹1,000.00/share | ₹471.70/share |
| 150 | ₹666.67/share | ₹314.47/share |
| **500 (proposed)** | **₹200.00/share** | **₹94.34/share** |

At 500, notional risk stays bounded by `max_symbol_notional` ₹100,000 for every
name above ₹200, and the ₹47,170 leg breaches only for names under ₹94.34 — below
this book's liquid-500 range. 150 was rejected: it still breaches on any name
under ~₹315, and the book spans 106 names at varying prices.

**Net effect: per-name rupee risk does not increase.** It remains capped at
₹100,000 by `max_symbol_notional`, unchanged. Only the share-count axis moves.

---

## 3. What is NOT being changed

| Field | Value | Why it stays |
|---|---|---|
| `daily_loss_limit` | ₹15,000 | **Deliberately left.** See the flag below |
| `max_order_value` | ₹50,000 | Not breached |
| `max_symbol_notional` | ₹100,000 | Not breached; it is the control doing the real work |
| `max_single_order_qty` | 25 sh | Not breached; 6 slices per leg |
| `min_fill_rate` | 0.05 | Untouched — a floor; lowering would be a loosening |
| `max_orders_per_second` / `burst_orders` | 10 / 10 | Pinned to the broker cap |
| `stat_arb.activation_allowed` | false | Not a stat-arb strategy |

> **⚠️ Flagged, not proposed: `daily_loss_limit` ₹15,000 is 0.30% of the ₹5M book,
> against a backtested maximum drawdown of ₹1,590,598 (31.8%).** A fully-invested
> 106-leg equity book will plausibly move 0.30% in a single session, so this stop
> may halt the strategy frequently in paper. **That is the safe direction and it is
> being left alone on purpose** — raising it is a further loosening that nothing
> yet justifies, and paper trading is exactly where this should be observed rather
> than pre-emptively relaxed. If paper sessions show it halting on ordinary moves,
> that is a separate MFT-046 request with evidence behind it.

---

## 4. Risk assessment

- **Scope of what this enables: paper trading only.** It does not register a
  strategy (MFT-022 still requires an approved pack; `strategy_factory.h`
  constructs only `ObserveOnlyStrategy` and the paper-only `paper_smoke`
  diagnostic, pinned by `test_factory_constructs_only_observe_only_and_paper_smoke`),
  does not enable anything in `strategy_registry` (all entries `enabled: false`),
  does not change `observe_only: true`, and does not authorise live activation.
  SEBI algo registration remains an independent live prerequisite.
- **No leverage is authorised.** Gross exposure becomes equal to capital, not above it.
- **Per-name rupee risk is unchanged**, bounded by `max_symbol_notional` ₹100,000.
- **Residual risk:** the ₹2M cap was also an implicit backstop against a
  *misbehaving* strategy consuming the whole book. After this change that backstop
  is the full ₹5M. `daily_loss_limit` ₹15,000 remains the tighter live control.
- **Reversibility:** a tightening needs no approval, so this is revertible at any
  time without process. `runtime/config_backups/` retains the pre-change state.

---

## 5. Application procedure (PERFORMED 2026-09-21)

Applied after the Approval block below was signed:

```python
# NOTE: AGENT_TEST_MODE must NOT be set -- ConfigManager write methods
# no-op and return True when it is, which would silently apply nothing.
from agents.shared.config_manager import ConfigManager
ConfigManager().write_risk_limits({
    "max_gross_exposure": 5000000.0,   # was 2000000.0
    "max_position_qty": 500,           # was 100
})
```

`write_risk_limits()` calls `backup_before_write()` internally, so
`runtime/config_backups/config.yaml.<UTC>.bak` captures the pre-change baseline.

**Post-application verification:**
1. `runtime/config_backups/` contains a new `.bak` whose contents show the OLD values.
2. `config.yaml` shows the new values and remains strictly JSON-parseable.
3. No other key changed: `diff` current against the backup shows exactly two lines.

---

## Approval

| Field | Value |
|---|---|
| **Field(s) raised** | `max_gross_exposure` ₹2,000,000 → ₹5,000,000; `max_position_qty` 100 → 500 |
| **Direction** | **LOOSENING** (both increase the risk budget) |
| **Justification** | Admit `a2mom_12m1_quintile_longonly` (10/10 gates) to paper trading at its evidenced ₹5M / 106-leg size. See §1–2 |
| **Approved by** | **Deepak Chauhan, Founder** |
| **Date of approval** | **2026-09-21** |
| **Applied on** | **2026-09-21**, via `ConfigManager.write_risk_limits()` (see §5) |
| **Config backup created** | ``runtime/config_backups/config.yaml.20260921T092025Z.bak` (holds the pre-change values ₹2,000,000 / 100)` |

---

## 6. Post-application verification (2026-09-21)

| Check | Result |
|---|---|
| Backup created | `runtime/config_backups/config.yaml.20260921T092025Z.bak` |
| Backup holds OLD values | `max_gross_exposure: 2000000.0`, `max_position_qty: 100` ✅ |
| `config.yaml` holds NEW values | `max_gross_exposure: 5000000.0`, `max_position_qty: 500` ✅ |
| Keys changed | **exactly 2** — `max_gross_exposure`, `max_position_qty`; asserted programmatically ✅ |
| Textual diff | exactly 2 lines (1159, 1164) ✅ |
| Still strictly JSON-parseable | ✅ (CLAUDE.md: `config.yaml` is JSON-compatible YAML parsed by `nlohmann::json`) |
| Written via `ConfigManager` | ✅ `write_risk_limits()`, `AGENT_TEST_MODE` confirmed unset (it no-ops writes) |
| Book now admitted | gross ₹5,000,000 ≤ ₹5,000,000 ✅; 138.8 sh/leg ≤ 500 ✅ |
| Nothing else enabled | `observe_only: true`, all `strategy_registry` entries `enabled: false`, factory constructs only `ObserveOnlyStrategy` + `paper_smoke` ✅ |

**`runtime/` is gitignored**, so the backup is a local audit artifact and is not
in version control — as MFT-046 intends (`runtime/config_backups/` is named as
the authoritative audit source, read from disk during an investigation).
