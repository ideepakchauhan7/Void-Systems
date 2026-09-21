# Risk Limit Change-Control Policy

**Effective:** 2026-09-10
**Authority:** Compliance Lead / Head of Trading
**MFT reference:** MFT-046
**Status:** In force (Phase 0 exit criterion — satisfied 2026-09-10)

---

## Scope

This policy applies to every field in `config.yaml` that is enforced by
`RiskGate` in `risk/pretrade/risk_gate.h`, including but not limited to:

| Field | Direction tightens risk |
|---|---|
| `max_order_value` | decrease |
| `max_single_order_qty` | decrease |
| `max_position_qty` | decrease |
| `max_symbol_notional` | decrease |
| `max_gross_exposure` | decrease |
| `daily_loss_limit` | decrease |
| `max_open_orders` | decrease |
| `min_fill_rate` | increase |
| `price_sanity_bps` | decrease |
| `soft_limit_ratio` | decrease |
| `fo_client_position_limit_qty` | decrease |
| `max_position_holding_time_sec` | decrease |

This policy also covers any new risk fields added to `ProdConfig` that feed
`RiskGate`, regardless of whether this table is updated first.

---

## The Rule

### Tightenings (reduce the risk budget)

A change that *decreases* any limit (or *increases* a floor such as
`min_fill_rate` or `price_sanity_bps`) may be made without additional
approval, provided:

1. The change is applied via `agents/shared/config_manager.py` or as a manual
   edit to `config.yaml` — never via direct file writes that bypass
   `ConfigManager`.
2. `ConfigManager.backup_before_write()` is called before every write, so
   `runtime/config_backups/` retains a timestamped copy of the previous
   config state.
3. A brief note is added to the session log or a dated comment is placed in
   `config.yaml` explaining what was tightened and why.

### Loosenings (increase the risk budget)

A change that *increases* any limit (or *decreases* a floor) requires **all
three** of the following before taking effect:

1. **Named approval:** A real, named individual (not an AI session, not
   "the desk") explicitly approves the change in writing.
2. **Dated record:** A dated record is created under
   `docs/mft_readiness/evidence/` or `docs/mft_readiness/core_edit_authorizations/`
   naming:
   - Which field is being raised and from what value to what value.
   - The justification (e.g., book-size increase, position-strategy change).
   - The name and role of the approver.
   - The date of approval.
3. **ConfigManager write:** The change is applied through
   `ConfigManager.write_risk_limits()` (or `write_param()`), ensuring
   `runtime/config_backups/` captures the pre-change state as the audit
   baseline.

**No loosening may be applied without the dated record existing first.**
Creating the record in the same diff as the config change is insufficient
— the record must be committed or filed before the config write is applied.
AI coding sessions must not author the approval: the session may draft the
record, but the named approver must review and confirm it independently.

---

## Audit Source

`runtime/config_backups/` is the authoritative audit trail for all
`ConfigManager`-mediated writes to `config.yaml`. Each backup file is named:

```
config.yaml.<YYYYMMDDTHHMMSSz>.bak
```

Before any investigation of a risk breach or unexpected limit value, inspect
the backup directory to reconstruct what the active config was at any point
in the session.

`ConfigManager.backup_before_write()` is called automatically by all three
write methods (`write_param`, `write_strategy_params`, `write_risk_limits`).
Do not bypass this by writing `config.yaml` directly with file I/O outside
`ConfigManager`.

---

## Verification

To confirm the current limit set is consistent with the last backup:

```bash
# latest backup
ls -t runtime/config_backups/ | head -1

# diff current config vs latest backup
diff <(cat config.yaml) <(cat runtime/config_backups/$(ls -t runtime/config_backups/ | head -1))
```

To confirm no limit has been loosened without an approval record since a
given date:

```bash
# list all backups since a date
ls -lt runtime/config_backups/ | grep "^-" | awk '{print $NF}' | grep "^config.yaml.20260910"
```

---

## Baseline

The current baseline limits were derived and audited in MFT-041
(2026-09-10, `docs/mft_readiness/evidence/mft-041-2026-09-10.md`).
That document records the mathematical derivation of every field above
against the ₹5M / 135-leg approved book. All 11 audited limits were
retained unchanged; 0 loosenings were proposed.

Any loosening relative to the MFT-041 baseline requires a dated approval
record as specified above.

---

## Mechanical Enforcement

There is no compile-time guard for this policy (unlike strategy registration,
which is enforced by `test_factory_constructs_only_observe_only_and_paper_smoke`).
Compliance is procedural:

- AI coding sessions must not apply a loosening without the approval record.
- Human reviewers must verify that config diffs touching risk fields are
  accompanied by a record in `docs/mft_readiness/evidence/` or are tightenings.
- `CLAUDE.md` Working Rules carry this rule as a named, dated bullet (see
  the 2026-09-10, MFT-046 entry).

---

## See Also

- [Runbook § Risk Limit Change-Control](../runbook.md#risk-limit-change-control)
- [MFT-041 sizing derivation note](evidence/mft-041-2026-09-10.md)
- [ConfigManager source](../../agents/shared/config_manager.py)
- `runtime/config_backups/` — live backup directory
