# MFT-046 record — portfolio-profile risk limits (values)

**Status: APPROVED 2026-09-26** by Deepak Chauhan, Head of Trading (see "Approved by"). This record was committed before the `config.yaml` write, as MFT-046 requires; "Applied" below records the write. Without these values the engine fails closed: an unset limit rejects every `Delivery` intent (MFT-152 step 4). The relative stop is not a `config.yaml` field; it belongs to the MFT-153 Python monitor.

**Fields** (new; they apply only to delivery positions under a `portfolio` execution profile):

| Field | Old | Proposed | Action on breach |
|---|---|---|---|
| `portfolio_capital_inr` | — (unset) | **5,000,000** | Denominator for the two limits below; the tested a2mom book size |
| `portfolio_max_drawdown_pct` | — (unset) | **25** | Freeze the book (no strategy orders), CRITICAL alert, human review. **No auto-liquidation** |
| `portfolio_max_day_loss_pct` | — (unset) | **7** | Same freeze and review |
| relative stop (Python monitor, MFT-153) | −10% proposed | **−12.5%** trailing-12-month net excess vs the equal-weighted universe | Demote and recommend exit |

These replace, for delivery positions only, the INR 15,000 `daily_loss_limit` (0.30%). That limit is unchanged for intraday positions. It would kill and liquidate a delivery book on roughly 4 sessions in 10.

## Justification (measured; `mft-152-step4/`)

This is the declared a2mom cell rebuilt daily, 2016-08 → 2026-09, 2,493 sessions, net of statutory costs and 2 bps slippage. It is a measurement, not a trial.

- **Book:** CAGR 22.2% against the universe's 13.3%.
- **Volatility:** daily 1.41%; tracking error 7.35%/yr.
- **Worst drawdown:** **−49.7%** (2018-01 → 2020-03), while the universe fell −62%.

**Absolute drawdown cannot tell a real edge from a zero one.** Probability of breaching within 3 years, block bootstrap:

| stop | edge real | edge zero |
|---|---|---|
| 20% | 81% | 88% |
| 25% | 60% | 69% |
| 30% | 42% | 52% |
| 35% | 29% | 37% |

Every drawdown above 10% in 10 years was mostly market: 8 episodes, with the universe falling comparably in each. Every liquidating stop below 50% would have exited:
- 20%: Nov 2016, demonetisation;
- 25–30%: Sep–Oct 2018;
- 35%: 16 Mar 2020, one week before the bottom.

After that exit the realized CAGR falls from 22% to between −1.5% and +2.5%.

**So the absolute limit is a capital-review trigger, not a strategy test, and it must freeze, not sell.** 25% is chosen because:
- it sits above the ordinary corrections (2016 −20.6%, 2022 −18.1%, 2024 −16.3%);
- it forces a human decision in each real bear phase (2018, 2022 −25.5%, 2024-25 −29.3%): about 3–4 reviews in 10 years;
- a review that decides to continue costs nothing but a delayed rebalance.

**The relative stop is the edge test.** Probability of firing within 3 years:

| stop | edge real | edge zero | ratio |
|---|---|---|---|
| −10% | 15% | 59% | 3.9 |
| **−12.5%** | **8%** | **42%** | **5.1** |
| −15% | 4% | 26% | 7.0 |

The worst trailing-12-month excess in history was −10.5% (18 Mar 2021, the post-COVID junk rally). That is a known momentum-crash window in which the edge was real, so −10% would have been a historical false positive. −12.5% never fired and keeps the best balance of false alarms against detection.

**Day circuit 7%:**
- about 5σ of daily volatility;
- 5 days in 10 years, all market-wide crash days;
- worst days: 23 Mar 2020 −12.7% (universe −11.6%) and 4 Jun 2024 −11.4% (universe −7.5%);
- 6% would fire 9 times, 8% 3 times.

It exists to catch a malfunction or a gap day and force a look. Order-level fat-finger checks remain the first line.

**The risk this does not remove.** A long-only book at full capital can lose about half its value in a bear market (−49.7% historically). The limits bound how long it runs unattended, not how far the market can take it. Cutting that risk means holding fewer rupees or hedging beta, which is a sizing decision, not a stop.

## Approved by

Approved by Deepak Chauhan, Head of Trading, to confirm the values above explicitly._

## Applied

Not applied. The config write must go through `intelligence/agents/shared/config_manager.py` after approval, and after this record is committed.
