# Five flaws in how we score candidates

Written 2026-09-04, after thirteen studies and 121 tested configurations.
**All five approved and implemented 2026-09-04.** Each section below records what
was decided; the "what I need from you" list at the end is answered.

Every flaw below was found by running a real study, not by reading the code. Each
one is written as: what the rule does today, what goes wrong, what it would do
instead, and **which direction the change cuts** — because a change that makes the
bar easier deserves far more scrutiny than one that makes it harder.

Nothing here is implemented except #5, which you delegated to me. The rest need a
yes or no from you, one at a time.

**Why this matters even though nothing is promotable.** These rules are how the
desk will decide, later, whether something is safe to trade with real money. A
rule that is wrong in a *lenient* direction eventually approves something it
shouldn't. A rule that is wrong in a *strict* direction quietly discards real
edge and we never find out. Both are expensive; only one is visible.

---

## The short version

| # | Flaw | Direction | My recommendation |
|---|------|-----------|-------------------|
| 1 | "Profit per trade" means different things for a one-day trade and a three-month hold | **Stricter** | ✅ Done |
| 2 | The minimum trade count is unreachable for anything slower than weekly | Neutral | ✅ Done |
| 3 | The luck-correction trusts a trade count that isn't really independent | **Stricter** | ✅ Done |
| 4 | An event strategy is punished for sitting in cash between events | Neutral | ✅ Done |
| 5 | Capacity is judged on the single worst stock | **More lenient** | **Done — decided by you** |

---

## 1. "Profit per trade" is not comparable between strategies

**What it does now.** Every candidate must earn more than 10 basis points — a
tenth of one percent — per round trip, after all costs. One number, one threshold,
applied to everything.

**What goes wrong.** A "round trip" is buy-then-sell, however long that takes. For
a strategy that buys in the morning and sells in the afternoon, 10 bps is a
genuine hurdle. For one that holds for three months, 10 bps is a rounding error —
you would clear it by accident.

Two real examples from our own studies:

- A2's momentum reported **+879 bps** and looked spectacular. A round trip there
  was holding a stock for months, so that figure is a three-month investment
  return, not an edge over costs.
- A3's gap-fade reported **+9.14 bps** and failed. That was one day.

Those two numbers appear side by side in our records and **they are not the same
kind of thing.** A8 has just done it again: its long-only cells report +323 to
+822 bps purely because they hold for a quarter.

**What it would do instead.** Keep the 10 bps rule for short holds, and for
anything held longer, require the edge to beat what the money could have earned
sitting elsewhere over the same period. In plain terms: a three-month strategy
should be compared against three months of the risk-free rate plus its costs, not
against a fixed 10 bps.

**Direction: stricter.** Several past candidates that cleared this gate would no
longer clear it. Nothing that failed would start passing.

**Recommendation: fix it.** This is the single most misleading number in our
records, and it is misleading in the flattering direction.

---

## 2. The minimum trade count cannot be reached by a slow strategy

**What it does now.** A candidate needs at least 100 observations before we
believe it.

**What goes wrong.** The rule counts *decisions*, and a strategy that rebalances
once a month only gets twelve decisions a year. Our entire price history contains
128 monthly rebalances, and we only score the second half of it, so a monthly
strategy tops out around 70. **It would take about 17 years of history to reach
100.** Every monthly strategy fails this gate automatically, regardless of whether
it is any good.

This is not a threshold that is set too high. It is the wrong unit of counting.

**What it would do instead.** Judge the *statistical* evidence rather than the
raw count — how confident we are that the result isn't luck, given how much data
there is. A monthly strategy with 70 rebalances over eleven years and a very
consistent result may be better evidence than a daily strategy with 5,000 trades
that all happened in one month.

**Direction: neutral.** It would let genuinely well-evidenced slow strategies
through, and would fail fast strategies whose many trades are all crammed into a
short window — which the current rule lets pass.

**Recommendation: fix it.** But note this is the hardest of the five to get right,
and I would want to write it carefully rather than quickly.

---

## 3. The luck-correction trusts a trade count that isn't really independent

**What it does now.** Because we test many configurations, some will look good by
chance. We correct for that, and the correction gets more confident the more
observations there are.

**What goes wrong.** A8 passed this test at **P = 1.0000** — apparently certain.
But the same calculation gives **P = 0.9822 at 100 observations** and 1.0000 at
700. A8 had 6,975. So the near-certainty came almost entirely from the *number* of
observations, not from the strength of the result.

And those 6,975 observations are not 6,975 independent events. Indian companies
report in four clustered seasons a year. Thousands of those trades share the same
few dozen market-wide days — if something odd happened in one reporting season,
it moved hundreds of "independent" observations at once.

**What it would do instead.** Count clusters, not trades. For an event strategy,
ask how many distinct *periods* the evidence spans, and use that.

**Direction: stricter**, and specifically stricter on our best-looking candidate.

**Recommendation: fix it.** This is the flaw most likely to let something through
that shouldn't be.

---

## 4. An event strategy is punished for holding cash

**What it does now.** A buy-only strategy must beat simply owning its whole
universe, equally weighted.

**What goes wrong.** The comparison is right for a strategy that is always fully
invested. It is unfair to one that only trades when something happens. A8's
earnings strategy holds nothing between reporting seasons; the benchmark is
invested every single day. So A8's buy-only cells "lose" by 1,584 to 2,969 basis
points a year — but most of that gap is simply the days it wasn't playing, not
bad stock picking.

**What it would do instead.** Compare like with like: measure the strategy against
the benchmark *over the days it was actually invested*, and separately report how
often it was invested at all. A strategy that beats the market while deployed but
sits idle 70% of the time is a real thing — it just needs the idle capital doing
something else, which is a portfolio question, not a signal question.

**Direction: neutral.** It stops unfairly failing event strategies, but it also
stops a strategy hiding poor deployment behind a good headline.

**Recommendation: fix it.** Note I have a conflict here: this change helps A8,
which I ran. The current number goes in the record either way.

---

## 5. Capacity was judged on the single worst stock — DECIDED, and done

**You delegated this one to me.** Here is what I decided and why.

**What it did.** "How much money can this handle?" was answered by finding the
least liquid stock the strategy touches and using that. One stock set the limit
for the whole book.

**What went wrong.** That is not conservative, it is *backwards*. A strategy
holding 300 stocks is more likely to contain one thin stock than one holding 30 —
so **spreading risk more widely made the score worse.** Diversification is
supposed to help. For A8, the typical stock could absorb ₹2.2M and the worst could
take ₹39,000, and the whole strategy was judged on the ₹39,000.

**What it does now.** The thinnest stock *after setting aside the least tradable
10%* — on the reasoning that a book can drop its worst tenth and still be the same
book. Both figures are always recorded, so the looser number never hides the
strict one.

**Guards, because this is the lenient one:**

- Only applies to books of **30 or more** holdings. Below that, a "tenth" is one
  or two stocks and dropping them changes the strategy. A two-stock pair trade is
  still judged on its worse leg, as it must be.
- It is bounded: the strategy that trades genuinely illiquid names still fails.
  A8's never-top-500 variant has ₹616 of capacity and fails either way.
- Every result recorded before today keeps its old verdict. History is not
  rewritten.

**The consequence you should know about.** A8 was failing capacity at ₹39,104
against ₹140,056 needed. Under the new rule it has **₹449,575 against ₹140,056 —
it passes at 3.2×**, and A8 goes from 6/8 to 7/8.

I want to be plain that the person who proposed this rule is the same one who ran
the study it helps. I believe the diversification argument stands on its own, and
it was the reason I chose this rule rather than the more permissive "typical
stock" option. But you should weigh who is telling you.

**It does not make A8 tradable.** It still fails the survivorship test, and A8b
showed its effect is almost entirely post-2020 and vanishes where the book gets
big enough to fill. No capacity rule touches either of those.

---

## The sixth thing: survivorship, which turned out to be smaller than I said

**I have to correct something I told you earlier today.** I reported that 41% of
the companies trading in January 2016 were missing from our database and called it
"survivorship, measured". That was wrong, and the error was mine.

Here is what happened. Our database keys companies by ISIN. **An ISIN changes when
a company splits its shares** — Bajaj Finance went from INE296A01016 to
INE296A01032, HDFC Bank from ...026 to ...034, and the same for Tata Steel,
Britannia and Kotak Bank. Every one of those companies is alive, enormous, and
sitting in our database under its *new* ISIN. Counting them as "missing" counted a
share split as a corporate death.

The archive itself is real and worth having. The number I attached to it was not.

**What the corrected measurement says.** Taking the 100 most liquid companies as
of mid-2016 and asking which ones no longer trade under any name at all:

| universe, mid-2016 | members | ISIN not in our data | genuinely gone |
|---|---|---|---|
| top 100 | 108 | 25 (23%) | **~5 (≈4.6% over ten years)** |
| top 500 | 554 | 171 (31%) | smaller, same reason |

Of the 25 "missing" top-100 names, most are share splits (alive), mergers where
shareholders received stock rather than nothing (Cairn into Vedanta, HDFC into HDFC
Bank, Bharat Financial into IndusInd), or plain renames. The genuine failures are
about five: Jet Airways, HDIL, Reliance Communications, Reliance Capital, Dish TV.

**That works out near 0.45% a year — which is what A2c assumed when it argued
survivorship could not explain momentum's returns.** So that argument stands. I
had briefly undermined a correct earlier conclusion with a wrong new number.

**Is the archive still worth having? Yes, for two reasons.**

1. It is the only point-in-time record of what was tradable on a given date, and
   liquidity rankings built from it need no survivorship caveat. That is worth
   having whatever the attrition rate turns out to be.
2. It makes the attrition rate *measurable* rather than assumed. Before today,
   "well under 1%" was a reasonable guess. It is now a number.

**What it still needs before returns can be used.** Two things, and neither is
done:

- **A company-identity map.** Because ISINs churn on splits, following one company
  through ten years needs a chain linking its old and new identifiers. Without it,
  every split looks like a delisting followed by a new listing.
- **Corporate-action adjustment.** These are raw as-traded prices. On Reliance's
  bonus date the file shows 2,655.70 then 1,334.35 — a naive −49.8% "return" that
  is really a share split. Our existing price data is adjusted; this is not, and
  the two must never be mixed.

Neither is hard, but neither is free, and I would want your go-ahead before
building them now that the payoff looks smaller than I first reported.

## What was implemented

All four were approved and are in `agents/research/alpha_candidate_ranker.py`:

- **#1** — the hurdle is now `max(10 bps, risk-free over the holding period)` at
  6.5%/yr. One session still faces 10 bps; 21 sessions faces 54; 60 sessions
  faces 155. Applies to existing records too, because the holding period was
  already recorded — nothing new had to be measured, so re-judging them is
  correcting a misreading rather than rewriting history. It is stricter, so it
  cannot wrongly promote anything.
- **#2** — the count falls from 100 to 30, **and** the evidence must span at
  least 3 out-of-sample years. A monthly strategy with 70 rebalances over five
  years now passes; 5,000 trades inside one month now fails, which the old rule
  allowed.
- **#3** — where a study reports how many distinct periods its evidence covers,
  the luck-correction is given that instead of the pooled trade count. A8 reports
  the number of months in which an earnings event actually landed.
- **#4** — where a study reports its exposure and an exposure-matched excess, the
  benchmark comparison is made over the sessions the book was invested. The
  always-invested figure stays in the report beside it.

**Backward compatibility, deliberately.** #2, #3 and #4 need fields that only a
fresh run produces. A document written before today keeps the rule it was judged
under, so re-ranking the archive cannot silently move a recorded verdict — a study
has to be re-run to be re-scored, and then the change is visible and dated.

The bhavcopy archive was built; see the section above for what it did and did not
show.

---

## Gate defect #15 (PROPOSED 2026-09-26, MFT-148; not approved, not implemented)

**`deflated_sharpe` mixes units, and the error flatters every candidate.** `alpha_statistics.deflated_sharpe_ratio` is the Mertens/Lo statistic `(SR − SR*)·√(n−1) / √(1 − γ₃·SR + (γ₄−1)/4·SR²)`. The statistic is only valid when SR is measured per observation and n counts those same observations. The ranker passes an **annualised** SR with n = decision dates (months for momentum, windows for event books). That inflates the z-score by √(observations per year): √12 ≈ 3.5 for a monthly book, √130–190 for A8's daily event books. It is also why the gate "saturates at P = 1 above n ≈ 700".

**The fix.** Pass SR/k and SR*/k, where k = √(n / test_span_years), so that both are per observation. The same k scales the benchmark, so the pooling logic is unchanged.

**Direction: STRICTER.** This does not loosen anything.

**Impact, measured.** This is a sensitivity run, not a rescoring; the full output is in `docs/mft_readiness/evidence/mft-148-dsr-units-sensitivity-2026-09-26.txt`. Of the 10 documents that pass `deflated_sharpe` today, **none passes after the fix**. `a2mom_12m1_quintile_longonly` moves from P = 0.9995 to **0.9410** against a required 0.99722. Its confirmation moves to 0.9631. The best document, `tom_m1p3_long_niftyfut`, moves to 0.9794. The only `PAPER_TRADE` recommendation in the programme would be demoted.

**Why this session did not apply it.** It changes a measurement rule that decides the one live candidate, which the standing rules forbid for the session that found it. It needs the Head of Trading's decision. It also needs no new measurement, so if approved it can be applied retroactively (like defects #3, #11 and #14).

**Open question for the approver.** Whether k should come from `test_span_years`, which is what was measured here, or from each study's declared observation frequency. For every document above the two agree within rounding.

**Correction, same day.** The measurement above covered only documents that report `test_span_years`. Eight more pass `deflated_sharpe` today without it:
- **Six A2b beta-hedged momentum cells.** These rebalance monthly, so the per-observation basis is known by construction and was estimated at 12 per year (`mft-148-a2b-estimates-2026-09-26.txt`). All six fail after the fix; the best is `a2bhedge_12m1_quintile_unit` at 0.9924.
- **Two A8b h21 era cells.** These cannot be rescored without a re-run.

So "none passes after the fix" holds for every document that can be rescored. It is unproven for those two A8b cells. Neither is a `PAPER_TRADE` candidate. If approved, the fix is retroactive only where the basis is known, and the other documents keep their rule until re-run.

---

## Gate change: false-discovery rate instead of family-wise error (MFT-150: APPROVED and IMPLEMENTED 2026-09-26)

**Approved** by Deepak Chauhan, Head of Trading, 2026-09-26 (BH at q = 0.05); record `docs/mft_readiness/evidence/mft-150-153-decision-brief-2026-09-26.md`. **Implemented** in `alpha_statistics.fdr_required_probability` and the ranker. Two findings from the implementation:
- it is floored at Bonferroni, so it is never stricter;
- two pre-#15 documents at p = 0 hold BH ranks 1–2 until they are re-run. The original proposal follows.

**Today.** Each family must reach `1 − 0.05/F` (Bonferroni). That bounds the chance of even ONE false promotion across the whole programme at 5%. It is the right bound for a desk that will ever run exactly one strategy. It is conservative for a desk that means to run several, where the relevant risk is the *share* of promoted strategies that are false.

**Proposal.** Benjamini–Hochberg at q across families. Take each family's best document with p = 1 − P_deflated, sort them, and admit the k smallest where p₍ₖ₎ ≤ k/F · q. Within a family nothing changes: the deflated Sharpe's selection benchmark still charges for every trial.

**Direction: LOOSER.** BH admits everything Bonferroni admits and possibly more. Under the standing rule it needs named approval, and the session that proposes it may not apply it.

**Measured impact today: none** (`docs/mft_readiness/evidence/mft-150-fdr-sensitivity-2026-09-26.txt`).
- Under the current deflated-Sharpe rule, the six family leaders that pass Bonferroni all have p ≈ 0, and BH at q = 0.05 or 0.10 admits exactly the same six.
- Under gate defect #15, the best family leader has p = 0.0076 (A2b, estimated), then turn-of-month at 0.0206. Nothing passes either correction, even at q = 0.10.

The switch only matters once several families have moderate evidence. That is the situation a multi-strategy desk is aiming for, so this is a decision about the future rather than about any current candidate.

**Recommendation.** Decide #15 first. If approved, adopt BH at q = 0.05 as the cross-family rule, recorded before any candidate sits in the band it would change.

---

## New gate: a declared portfolio of candidates (MFT-151: APPROVED as a framework 2026-09-27, Head of Trading, in session chat; MFT-171 framework implemented; no portfolio declared)

**The gap.** Every gate judges one document. Two strategies that are each too weak alone can make a significant book if they are uncorrelated: Sharpe grows roughly with √N. And some failures are properties of a single-strategy INR 5M book, not of the signal. Turn-of-month's 2.9 NIFTY lots per leg is one of these. The gate set has no way to ask either question.

**Proposal: a portfolio document**, `study.portfolio_of: [<alpha_name>, ...]`, emitted by a study that declares all of the following before computing any combined return:
- the components;
- the capital split and sizing rule;
- the rebalance calendar;
- the combined book size.

It is scored in two tiers:
- **Every component must pass, on its own document:** `point_in_time`, `net_edge_bps`, `capacity`, `sample_size`, and both era halves positive. These are honesty gates, and combining cannot repair a biased or unprofitable piece.
- **The combined return series must pass:** `deflated_sharpe`, `purged_walk_forward`, `universe_benchmark` (each component against its own benchmark, weighted), `era_stability` and `signal_half_life` (per component, at the declared hold). `position_granularity` is judged at each component's allocated capital within the combined book.

**The trial pool** for the portfolio's deflated Sharpe is the union of its components' family pools. Combining must not launder the selection each component already paid for. A portfolio is never a new family of zero trials: that is the gate defect #11 bypass again.

**Correlation is reported, never assumed.** It is the pairwise correlation of component returns over the overlapping sample.

**The unavoidable problem with today's candidates.** Any combination of existing documents is chosen after their results are known (A2f's ensemble failed for this reason). So history can only REJECT a declared portfolio. A pass must come from data the choice never saw, meaning forward data such as the shadow ledgers (MFT-149). For that reason no combined series was computed for this proposal, not even as a sensitivity.

**Direction: LOOSER** for components that fail statistical gates alone. Needs named approval. The first use should be declared in the research log before any combined return exists.

**MFT-171 evidence contract.** The first supported `study.sizing_rule` is `fixed_capital_weights`. A portfolio document names at least two existing `alpha_name`s in `study.portfolio_of`; it also supplies `study.capital_weights` (name-to-positive-target-weight map summing to one), `study.holding_period_minutes` (name-to-positive-hold map), `study.rebalance_calendar` (`daily` or `monthly`), `study.declared_at` (timezone-aware ISO timestamp), and the combined `gross_notional`. Between monthly rebalances, weights drift with component returns; at the first observed date of each month, they reset to target. Its `portfolio_evidence` supplies `component_daily_returns`, `component_daily_benchmark_returns` (each a name-to-date-to-fractional-return map), and `combined_daily_returns` (date-to-fractional-return map). All maps must cover the same dates after the declaration, and the combined returns must reconcile to the rebalance calendar. `n_observations` and `deflation_series.n` must match the daily series length. The deflation series uses basis `portfolio daily returns`; its Sharpe, standard deviation, skewness and kurtosis must match those returns. The ranker computes the weighted benchmark and pairwise correlations; it reports both without treating the portfolio as a new hypothesis family. A missing or historical combined series fails the forward gate. No portfolio is declared by this framework.

---

## Pilot tier: a way for a well-evidenced candidate to earn its first rupee (MFT-153: APPROVED, option A, and IMPLEMENTED 2026-09-26)

**Approved** by Deepak Chauhan, Head of Trading, 2026-09-26, with two details:
- the relative stop freezes the book and recommends exit;
- each scaling stage needs his sign-off.

**Implemented** as `pilot_assessment` in the ranker (`PILOT_ELIGIBLE`, `FROZEN_RECOMMEND_EXIT`, `stage_eligible`) and in the promotion-pack README's pilot route. The original proposal follows.

**Why.** After gate defect #15, a strategy that survives costs here (days-to-months holds, so ~12–50 observations a year) needs deflated P ≥ 0.997 at 18 families. a2mom's evidence is real by any conventional standard:
- +8–10%/yr over its own universe, point-in-time;
- 3 universes and a disjoint confirmation;
- survives 20 bps of slippage;
- capacity 89× the book.

It reads P = 0.941, and would need ~222 months to reach 0.997. Under the current rule no slow strategy can ever be deployed, which is not a policy anyone chose on purpose: the 0.997 bar was set while the gate was inflated √(obs/yr)-fold.

**Direction: LOOSER** for deployment, **not** for belief. Nothing is marked `PAPER_TRADE` by this tier, and the research gates are unchanged.

### Eligibility (all required, measured by the ranker as it stands)
1. Passes **every** gate except `deflated_sharpe`, including `point_in_time`, `universe_benchmark`, `era_stability` and `confirmation`.
2. `deflated_sharpe` P ≥ **0.90** on the per-observation basis.
3. **Long-only, or otherwise with a bounded failure mode.** If the edge is zero, the book must still hold something close to its benchmark rather than bleed costs. a2mom qualifies: zero edge still means holding ~100 liquid names, and the loss relative to the universe is ~1.6%/yr of costs plus tracking error. A dollar-neutral book does not qualify through this tier.
4. A **frozen forward holdout** is running (for a2mom, `momentum_forward_holdout.py`, scheduled since MFT-154).
5. The execution path can hold the book (ADR 0002, portfolio mode), and MFT-102's held-basket paper sessions have passed.

**What it admits today:** `a2mom_12m1_quintile_longonly` only. Turn-of-month (P 0.979) fails era_stability, half-life and granularity. The A8 cells fail other gates.

### Size: the tested configuration, not a shrunk one
Delivery brokerage is a flat INR 20 per order, so a smaller book is a different strategy. At the declared 106 legs and 4.8× annual turnover:

| book | per leg | delivery round trip | cost drag |
|---|---|---|---|
| INR 10L | 9,434 | 72.3 bps | ~3.5%/yr |
| INR 25L | 23,585 | 42.2 bps | ~2.0%/yr |
| **INR 50L (tested)** | 47,170 | 32.2 bps | **~1.6%/yr** |

At INR 10L the costs eat nearly half the ~8.5%/yr edge. **The pilot runs the tested cell at the tested INR 5M.** The protection is the stop rules, not the size. Scaling *above* INR 5M is what the stages gate.

### Stops (checked at every rebalance and daily)
- **Relative stop (edge gone).** Trailing-12-month excess over the equal-weighted universe below **−12.5%** → demote and recommend exit. *Revised 2026-09-26 from −10%:* −10% would have fired once historically (18 Mar 2021, a false alarm while the edge was real). −12.5% never fired, and it fires within 3 years in 8% of simulated paths if the edge is real versus 42% if it is zero (`mft-152-step4/`). The backtested excess tracking error is ~7.3%/yr (8.5%/yr at t = 2.76 over 5.63 years). If the edge is what the backtest says, this fires with ~0.6% probability a year; if the edge is zero, ~8.5% a year.
- **Absolute stop (capital review).** Book drawdown from peak of **25%** of capital → **freeze and review, not sell** (proposed 2026-09-26, pending approval). Measured daily, the book's worst drawdown was −49.7% (universe −62%), and absolute stops barely separate a real edge from a zero one. Every liquidating stop below ~50% would have sold into a market drawdown. *(The earlier "31.8%" figure was the backtester's rupee drawdown on a different basis.)* Values: `docs/mft_readiness/evidence/mft-046-portfolio-limits-2026-09-26.md`.
- **Malfunction circuit.** A single-day loss of **7%** of capital (≈ 5σ; 5 days in 10 years, all market-wide crash days) → freeze and review, no auto-liquidation.

### Stages
Deflated P is recomputed on the backtest plus forward record (the forward months enter as a `confirms` document of the parent, pooled with it):

| stage | condition | book |
|---|---|---|
| Pilot | eligibility above | INR 5M (tested size) |
| 2 | P ≥ 0.98 **and** ≥ 24 forward months **and** forward excess > 0 | up to 2× |
| Full | P ≥ 0.997 (the standing research bar) | per capacity |

A forward record that contradicts the backtest demotes the candidate out of the tier (the relative stop, or forward excess t ≤ −1.5 after 12 months).

### What approval would change
A new document class, `PILOT_ELIGIBLE`, computed by the ranker beside the recommendation, never replacing it. MFT-022 would accept an evidence pack against `PILOT_ELIGIBLE`, with the pilot's stops written into the pack. The Head of Trading still approves the pack by name. Registration still needs five clean sessions, and those must now hold the basket across days.

---

## Proposed gate: drawdown, judged on the strategy's own series (MFT-168: APPROVED, option A, 2026-09-27, Head of Trading, in session chat; not implemented)

**Status: PROPOSED 2026-09-27, MFT-168, decision needed.** Nothing is implemented. The ranker and every study module are unchanged. The only candidate this could decide is a2mom, so the session that wrote it may not apply it.

**Today.** `max_drawdown` is loaded into `CandidateEvidence` and printed in `key_metrics`, but no gate reads it. What it measures (`bar_backtester.max_drawdown`):
- rupees, not a fraction;
- peak to trough of the **cumulative** test-period net P&L of the **whole book**;
- additive on fixed capital, not compounded, at the panel's bar frequency (daily for every held book).

For a long-only book that number is mostly the market. a2mom's is INR 1.59M, **31.8% of INR 5M**. Measured daily over 2016–2026 and compounded, it is 49.7% (MFT-046).

**The consistency argument, and why it has to be split by book type.** A strategy whose backtest breaches a live limit is one the engine will act on. But the approved limits do not all mean the same thing, and MFT-046 already said which ones test the strategy:

| limit (approved) | value | engine action | what MFT-046 calls it |
|---|---|---|---|
| `portfolio_max_drawdown_pct` | 25% from peak | freeze, review, never auto-sell | a capital-review trigger, **not a strategy test**; expected 3–4 times in 10 years on a2mom |
| `portfolio_max_day_loss_pct` | 7% | freeze, review | a malfunction circuit; 5 days in 10 years, all market-wide |
| relative stop (MFT-153) | −12.5% trailing-12-month excess | demote, recommend exit | **the edge test** |
| `daily_loss_limit` (intraday) | INR 15,000 = 0.30% at INR 5M | kill **and flatten** | liquidating |

A research gate is a strategy test. So it should mirror the limit that tests the strategy, measured on the series the strategy is judged on. That is the series gate 2 already deflates (defects #16/#17): the selection excess for a long-only book, and the net book return for every other book.

**Rule.** Call that series S. Cumulate it additively as a fraction of the tested capital, daily, out of sample.
- **Relative books** (`deflation_series` is a selection excess over the book's own universe): the worst trailing-252-session change in S must be **above −12.5%**. In other words, the approved relative stop would not have fired out of sample.
- **Absolute books** (everything else, where S is the book): max drawdown of S **below 25%**, and worst single session **below 7%** (delivery) or **below INR 15,000 at the tested capital** (intraday). The intraday limit liquidates, so a backtest that breached it recorded a path the engine would not have allowed.
- **No haircut.** The relative stop was calibrated with its own false-alarm budget: it fires within 3 years in 8% of paths if the edge is real. A margin on top would charge that twice. The backtest's selection bias is charged by `deflated_sharpe`. Halving each threshold is option D below.

**Why not the obvious test, book drawdown ≤ 25% for every book.** It fails **every long-only A2 cell, a2mom included** (31.8%; its confirmation 35.2%), for exactly the reason MFT-046 approved: a market drawdown, which the book freezes through rather than sells into. Adopting it would reverse that decision without saying so. It is option D, and the effects are measured below.

**Considered and not proposed as gates** (report them, do not gate on them):
- **Calmar** (annual net return / max drawdown). Expected max drawdown grows with the span, so this is a function of Sharpe and sample length. It duplicates `deflated_sharpe`, and it penalises the long backtests that `sample_size` asks for.
- **CVaR / expected shortfall of the deflation series.** Gate 2's Mertens/Lo error already widens for negative skew and fat tails of that same series, so a CVaR bar would charge the tail twice.
- **Drawdown duration.** No approved limit maps to it. The 12-month window already catches a slow bleed.

**Document fields.** A new `risk` block from `build_evidence_document`:

| field | meaning | gated |
|---|---|---|
| `risk.series_basis` | must equal `deflation_series.basis` | — |
| `risk.book_class` | `relative` or `absolute` | selects the rule |
| `risk.capital_inr`, `risk.product` | tested capital; `delivery` or `intraday` | selects the limit |
| `risk.worst_trailing_252_frac` | of S | relative books |
| `risk.max_drawdown_frac` | of S | absolute books |
| `risk.worst_session_frac` | of the book | absolute books |
| `risk.longest_underwater_sessions`, `risk.cvar_5pct`, `risk.book_lock_events` | S's time under water; tail of the deflation series; count of 25% / 7% breaches of the whole book | report only |

`book_lock_events` is how often the approver should expect to be asked for a review. That is information, not a verdict.

**Silence: fails, for documents written after adoption.** The ranker's contract is that a missing field fails its gate. Gate defect #12 was scored only when reported because `build_evidence_document` derives `min_position_inr` for every cash study, so silence never happened in practice. Here only the study knows S (the long-only excess needs its universe path), so a study that forgot would pass silently.

**Documents keep the rule they were judged under.** A document written before adoption is not scored, with one exception, which needs nothing new measured. For an absolute book the recorded `max_drawdown` / `gross_notional` is S's daily drawdown, so that part can apply retroactively, as #1 did. Recommended. It demotes nothing; see below.

**How a re-run populates it.**
- Absolute books: `build_evidence_document` computes everything from `outcome.test_net_pnl`.
- Relative books: the study passes the daily excess path, the daily analogue of `deflation_series`. For A2 that is the MFT-152 step-4 drift construction.
- The A2 re-run is pinned (`--end-date`). Its test period reproduces to 1e-9 (log 101), and a re-run supersedes its document, so it spends no trial.

**Simulation on the current corpus.** 149 documents, 118 newest per `alpha_name`, re-read 2026-09-27 after a parallel session added `a2res_12m1_quintile_longonly` (14:15). Scratch only: `.../scratchpad/mft168/simulate.py`, not committed.
- **Absolute books, 100:**
  - 83 scorable from recorded fields: 55 pass, 28 fail. **All 28 are already `REJECT`.**
  - 18 cannot be scored (the pre-`study` A1/A1b documents carry no capital).
  - The worst session is absent everywhere, so the 7% / INR 15,000 half is unscored until re-run.
- **Relative books, 18:** no document carries S's drawdown, so none can be scored until re-run. **a2mom was measured** by rebuilding the MFT-152 step-4 daily excess path in scratch; the book leg of that rebuild reproduces the document's 31.8% as 32.7%.

| a2mom selection excess | out of sample (2021-01-18 → 2026-09-04) | 2016-08 → 2026-09 |
|---|---|---|
| worst trailing-12-month (**the gated number**) | **−6.9%** (2025-07) | −10.8% (2021-04) |
| max drawdown | −10.1% | −14.1% |
| longest under water | 377 sessions | 377 sessions |
| book max drawdown / worst session (report only) | −32.7% / −11.4% | −63.0% additive, −49.7% compounded / −12.7% |

**a2mom passes, with 5.6 points of margin.** On the whole history the margin is 1.7 points. A rule on the excess's peak-to-trough drawdown at 12.5% would fail it on the full history (14.1%) and pass it out of sample.

| `MORE_RESEARCH` document | class | reading | proposed | option D (half, or book ≤ 25%) |
|---|---|---|---|---|
| a2mom_12m1_quintile_longonly (20260927) | relative | worst 12-month excess −6.9% | pass | **fails both**: book ≤ 25% (31.8%), and −6.25% halved |
| a2conf_a2mom_12m1_quintile_longonly (20260927) | relative | not recorded | not scored | **fails** (35.2%) |
| other long-only A2 cells, a2rav, a2ens (20260927) | relative | not recorded | not scored | **all fail** (27.4–35.6%) |
| a2mom_12m1_quintile_neutral (20260927) | absolute | book drawdown 8.0% | pass | pass |
| a8pead_h5_graded_neutral (20260907) | absolute | book drawdown 6.7% | pass | pass |

**Effect on the ranking.**
- **Proposed rule: none.** No `MORE_RESEARCH` document fails it.
- **Option D (book ≤ 25% on every book):**
  - `a2ens_longonly_equal` goes `REJECT` (a third failure);
  - a2mom stays `MORE_RESEARCH` at two failures, but the pilot route (every gate except `deflated_sharpe`) closes to it for good, whatever its deflated P becomes.

---

## Proposed gate: cost-assumption stress (MFT-168: APPROVED, option A, 2026-09-27, Head of Trading, in session chat; not implemented)

**Status: PROPOSED 2026-09-27, MFT-168, decision needed.** Not implemented. It is subject to the same rule as the drawdown gate.

**Today.** Studies charge two kinds of cost:
- statutory costs, from `strategies/costs/india_transaction_costs.h` through `data/research/india_costs.py`;
- a flat `DEFAULT_SLIPPAGE_BPS` = 2.0 per side on every fill (`bar_backtester.py` L580: `cost + notional * slippage_bps / 10000`).

**2.0 is an assumption.** Candles carry no bid/ask, and the only valid spread bound is the tick floor. A half-tick is 0.40 bps at the median and 1.06 mean across A8's 550 names, and 12% of names sit above 2.0 (log, A8 spread entry). Gate 1 (`net_edge_bps`) and the net deflation series both depend on it, and both are judged at 2.0 only.

**The stress needs no re-run.** Slippage is linear per fill, and positions do not depend on costs, so net P&L is exactly linear in slippage. MFT-132 confirms it: a2mom's `net_edge_bps` fell a constant 1.669 bps per bp per side from 2 to 20 bps. So two ratios on the document let the ranker price any stress itself:

| field | definition | use |
|---|---|---|
| `cost_sensitivity.slippage_bps_per_side` | s₀, what the run charged | base point |
| `cost_sensitivity.fill_per_entry_notional` | F = Σ fill notional / Σ round-trip entry notional | `net_edge_bps` falls F bps per bp |
| `cost_sensitivity.fill_turnover_per_observation` | T = Σ fill notional / capital / `deflation_series.n` | the deflation series' mean falls T bps per bp |
| `cost_sensitivity.statutory_bps_per_round_trip`, `.slippage_bps_per_round_trip`, `.instrument_class` | the split of the cost stack | report only |

**Statutory rates are not stressed.** They come from the header, and they are known rather than assumed; changing one is a header edit. The exception is commodity and currency brokerage, which is still unverified (CLAUDE.md). No current study in those classes is near a pass; verify it before one is.

**Threshold: s\* = 10 bps per side (5× the assumption), two tests.**
- **(a)** `net_edge_bps − (s* − s₀)·F` must beat the same holding-period hurdle as gate 1. Equivalently, breakeven slippage `s₀ + (net_edge − hurdle)/F ≥ 10`.
- **(b) No cost-bearing verdict may flip.** If `deflated_sharpe` passes at s₀, it must also pass at s\*. The candidate's per-observation Sharpe is shifted by `(s* − s₀)·T/σ`; the family benchmark is held, because stressing every trial moves the trials' means but not their dispersion. The pilot floor (P ≥ 0.90) is read at s\* too.

**Why 10.**
- **It is a stress, not an estimate.** It is 5× the assumption and ~9× the mean tick floor.
- **The execution path cannot be passive.** The broker round trip is 45 ms and the order budget is 500 a minute. The delivery pacer is 60 a minute, so a 106-leg rebalance takes about two minutes, and every leg crosses the spread.
- **2× (4 bps) is too weak.** It adds 4 bps a round trip, which moves nothing held longer than a few sessions.
- **20 bps is the top of the only measured sweep (MFT-132).** At 20, two `MORE_RESEARCH` cells fail, so the choice matters there. That is shown below rather than chosen.

**Why not "net t ≥ 2.0 at the stress"** (MFT-132's statistic)? Several long-only A2 cells are below t = 2 on the net out-of-sample excess before any stress; `a2mom_12m1_zscore_longonly` reads 1.64. That rule would fail them on significance, which gate 2 already charges. The no-flip rule charges only what the assumption changes.

**Silence: fails, for documents written after adoption.** Four of today's 20260927 documents (`a2rav`, its confirmation, `a2ens`, `a2res`) do not even record `study.slippage_bps`, so a reader cannot tell what they were charged.

**Documents keep the rule they were judged under.** No retroactive scoring. The F = 2 approximation below is not exact (a2mom's F is 1.669), and an estimate must not decide a verdict.

**How a re-run populates it.** `build_evidence_document` computes F and T from the backtester's cost arrays. That needs slippage kept apart from statutory cost: today both are one expression at L580, so the change is a one-line split. On re-run, the A2 documents' `net_edge_bps` must reproduce exactly.

**Simulation on the current corpus** (118 newest documents; scratch as above):
- **F:** 2 (estimated) everywhere except a2mom, whose 1.669 is measured.
- **T:** estimated as F × (`total_pnl` / `net_edge_bps`) / capital / n. For a2mom that gives 5.8× capital a year, against 5.3× measured by MFT-132.
- **s₀:** `study.slippage_bps`, or 2.0 where it is unrecorded.

| stress per side | (a) passes | pass at s₀ but fail at the stress |
|---|---|---|
| s₀ (today's gate 1) | 31 | — |
| 5 bps | 30 | 1 (A4, already `REJECT`) |
| **10 bps (proposed)** | **29** | **2 (both A4, already `REJECT`)** |
| 20 bps | 22 | 9, including **a2mom_12m1_quintile_neutral** (breakeven 15.1) and **a8pead_h5_graded_neutral** (breakeven 13.5), both `MORE_RESEARCH` 8/10 |

**(b) is inert today:** nothing passes `deflated_sharpe` at s₀.

| document | breakeven s (bps/side) | deflation-series t at 2 / 10 / 20 | deflated P at 2 / 10 / 20 | (a) at 10 | proposed gate |
|---|---|---|---|---|---|
| a2mom_12m1_quintile_longonly (20260927) | 389 | 2.50 / 2.35 / 2.16 | 0.885 / 0.852 / 0.802 | pass | pass |
| a2conf_a2mom_12m1_quintile_longonly (20260927) | 302 | 2.49 / 2.31 / 2.08 | 0.849 / 0.810 / 0.753 | pass | pass |
| a2mom_12m1_quintile_neutral (20260927) | 15.1 | 2.67 / 2.46 / 2.20 | 0.908 / 0.869 / 0.806 | pass | pass (fails at 20) |
| a8pead_h5_graded_neutral (20260907) | 13.5 | no series (pre-#16) | 0.790 at s₀ | pass | pass (fails at 20) |
| other `MORE_RESEARCH` A2 long-only cells (20260927) | 149–593 | ≤ 2.01 at s₀ | ≤ 0.734 | pass | pass |

**Effect on the ranking.**
- **At 10 bps: none.**
- **At 20:** the two 8/10 cells above go to `REJECT`.
- **a2mom:** its slippage risk is in significance, not in net edge. Each 8 bps per side costs ~0.03 of deflated P. It already sits below the 0.90 pilot floor at s₀. Note: its P reads 0.885 today against 0.8805 in log 101, because the parallel `a2res` document joined the A2 pool (17 trials; benchmark 0.1610 → 0.1583).

---

## MFT-168 decision: what each option does

**Both gates only remove passes.**
- `recommend()` gives `PAPER_TRADE` only when every gate passes, and `MORE_RESEARCH` when at most two fail. A gate a document passes changes neither its failure count nor its verdict. The display does change: 9/10 becomes 11/12.
- The ranking order is by deflated P, which neither gate touches.
- A new failure can remove pilot eligibility, which needs every gate except `deflated_sharpe`.
- Through gate 11, a confirmation that fails a new gate its parent passes demotes the parent.

**None of this can promote anything.**

| option | what it does | effect today |
|---|---|---|
| **A** | Adopt both as proposed: drawdown split by book type at the approved limits, and the cost stress at 10 bps per side with no-flip. Silence fails for new documents. The absolute-book drawdown part applies retroactively. | No verdict moves. The 28 retroactive failures are all `REJECT` already. |
| **B** | Drawdown gate only. | None. |
| **C** | Cost stress only. | None. |
| **D** | Stricter variants, any of: book drawdown ≤ 25% on every book; thresholds halved; s\* = 20 bps. | Book ≤ 25%: a2ens → `REJECT`, and the pilot route closes to a2mom. s\* = 20: a2mom_12m1_quintile_neutral and a8pead_h5_graded_neutral → `REJECT`. Halving: a2mom fails the relative test (−6.9% against −6.25%), so it stays `MORE_RESEARCH` but loses the pilot route. |
| **E** | Neither. | — |

**Recommendation: A.** Both gates are stricter, and neither changes a verdict today. They close two ways a future candidate could pass for the wrong reason:
- a strategy that would trip its own approved stop on arrival;
- an edge that exists only at an unmeasured 2 bps.

Decide it now, while no candidate sits on either line. If approved, the approval goes in the research log first. A separate session implements it, then re-runs the A2 cells so the relative-book half is scored on recorded fields rather than on this scratch rebuild.

---

## Proposed gate: promotion on a pre-registered forward holdout (MFT-181: APPROVED 2026-09-30; MFT-182 implementation in progress)

**Approved** by Deepak Chauhan, Head of Trading, 2026-09-30, in session chat: "approve MFT-181 with the pilot tier for slow books". Open question 1 is settled as recommended: a book that cannot reach 30 forward decisions within 12 months (rebalanced monthly or slower) keeps the MFT-153 pilot tier, unchanged, as its deployment route, and its forward ledger still runs and is judged at 30 decisions. Questions 2 and 3 are taken as drafted (q = 0.05; the family count becomes the register of approved forward strategies). Record: `docs/mft_readiness/evidence/mft-181-2026-09-30.md`. Implementation: MFT-182, a separate session. The proposal follows.

**Implementation status (2026-10-01, MFT-182):** the shared ledger/assessment engine and ranker gate are implemented; a per-cell timer template is staged, not enabled. No strategy has been registered. Existing a2mom monitoring remains advisory pending an approved producer and protocol amendment. Details and validation: `docs/mft_readiness/evidence/mft-182-2026-09-30.md` and research-log entry 125.

**Why.** The desk wants to run many strategies (the 2026-09-30 review of an HFT strategy list left ~15 that can be tested here). Today each new family raises the cross-family bar for every other candidate, so adding ideas makes promoting any one of them harder. That charge is real and cannot simply be dropped: 38 strategies with **zero** edge, each tested at the 5% level, give ~2 passes by luck, and **at least one pass 86% of the time** (1 − 0.95³⁸). What can change is *where* the evidence comes from. A single rule fixed before the data exists, then tested on that new data, owes nothing for the trials that produced it. The backtest pool stops mattering; only the strategies being forward-tested at the same time compete.

**Proposal.** Each strategy has its own pipeline and is decided by its own forward ledger.

1. **Registration.** One rule per strategy (signal, universe, sizing, rebalance calendar, cost basis), written into its module and frozen by source hash before the forward start date, as `momentum_forward_holdout_20260918/protocol.json` does today. Each registration needs a named, dated Head of Trading approval, as a family does now.
2. **Screen: the backtest decides only whether a strategy may start.** Required: `point_in_time`, `net_edge_bps`, `capacity`, `position_granularity`, `sample_size`, and positive point estimates for `universe_benchmark` and both era halves. These are the honesty gates of MFT-151; combining or waiting cannot repair a biased or unprofitable rule. **Advisory** (reported, not required): `deflated_sharpe`, `purged_walk_forward`, `era_stability` significance, `signal_half_life`, `confirmation`.
3. **Forward ledger.** A shadow ledger, no orders. A decision on bar t earns bar t+1. The cost header in force at the decision date is charged, plus `DEFAULT_SLIPPAGE_BPS`. Inputs are data published by the decision time, with source hashes verified on every run. Long-only books record their net selection excess over their own universe (gate defect #17); others record the net return per decision.
4. **Fixed horizon.** The ledger is judged once, at **≥ 30 decisions and ≥ 6 months**, whichever comes later. No early promotion: looking repeatedly and stopping on a good reading inflates false passes.
5. **Promotion test.** Mean forward net return > 0 at one-sided **t ≥ 2.0**, **and** it survives Benjamini–Hochberg at q = 0.05 across every strategy judged in the preceding 12 months (the MFT-150 rule, applied to forward p-values instead of backtest families).
6. **Stops.** Interim looks may only stop a ledger, never promote it. Breaching the MFT-168 drawdown limits (relative: worst trailing-12-month excess below −12.5%; absolute: drawdown 25%) ends it as `REJECT`. A failed rule cannot be re-registered; a modified rule is a new strategy with its own approval, and it enters the BH count.
7. **What a pass buys.** `PAPER_TRADE` eligibility and nothing more. MFT-022 (an approved evidence pack, then five clean paper sessions) is unchanged.

**Direction: LOOSER to start, STRICTER to promote.** A strategy that fails `deflated_sharpe` on its backtest can now start a forward ledger. It can be promoted only on data that did not exist when it was chosen. Needs named approval; the proposing session may not apply it.

**Measured impact today: none.**
- a2mom's holdout (cutoff 2026-09-17) counts as its ledger. `status.json` on 2026-09-29: 7 post-cutoff sessions, **0 complete decisions**.
- A17 turn-of-month (shadow ledger since 2026-09-26) **does not qualify**: it fails `position_granularity` at a ₹5M book, a screen gate.
- Nothing can promote under this rule before **2027-03-30** (6 months), and a monthly book needs 30 months.

**Open questions for the Head of Trading.**
1. **Slow books.** A monthly book needs ~30 months to reach 30 decisions; a2mom would be judged around 2029-03. Options: accept it and keep the MFT-153 pilot route as the path for slow books (recommended); or allow ≥ 20 decisions for books rebalanced monthly or slower, which barely moves the false-pass rate (t ≥ 2.0 is one-sided p = 0.030 at 19 degrees of freedom against 0.027 at 29) but makes a real edge less likely to reach it.
2. **q.** Keep 0.05, matching MFT-150.
3. **The family freeze.** `FROZEN_HYPOTHESIS_FAMILY_COUNT` becomes the register of approved forward strategies: each approval raises it by one, and the backtest ranker keeps scoring as today, for information.

**Implementation (a separate session, after approval).** One shared forward-ledger module generalising `momentum_forward_holdout.py` and `tom_shadow_ledger.py`; a `forward_assessment` in the ranker next to `pilot_assessment`; one systemd user timer per registered strategy (the MFT-154 pattern).

## Proposed: one measurement package for the A2 pool and its sibling studies (MFT-199–202; APPROVED and IMPLEMENTED 2026-10-01; re-score log 135: the kill criterion fired)

**Why.** The MFT-198 research debate (log 128, `docs/mft_readiness/evidence/mft-198-2026-10-01.md`) measured four defects. Each moves a2mom's deflated P by about ±0.02, which is the size of its margin over the pilot floor. They are not independent of each other's direction, so fixing one at a time would let the order of fixes choose the verdict.

1. **Warmup and fold placement (gate defect #18, revised).** `WARMUP_SESSIONS` is formation + 5 in `momentum_study.py`, `beta_hedged_momentum_study.py`, `residual_momentum_study.py` and `delivery_study.py`, and in the studies that import the constant. `purged_walk_forward_splits` (`bar_backtester.py:440`) places fold edges at equal session counts. A test window starting more than 5 sessions after a month-end leaves the book in cash until the next month-end while the benchmark is charged. This biases P **down**. It explains most of MFT-197's end-date swing; the fold-free reading in MFT-197 overstated, because it held SR0 fixed.
2. **`EQ`-only PIT panel (MFT-199).** Names moved to `BE` book 0%. Biases P **up**, by about 0.45%/yr of a2mom's excess.
3. **Demergers, rights issues and arrangements unadjusted (MFT-200).** Net about 0 on a2mom; it mis-ranks parents for 12 months.
4. **ETF unit splits unadjusted (MFT-201).** No effect on a2mom; it blocks any ETF cell.

**Proposal.** One change, approved once, applied together and prospectively:
- the panel rebuilt with every tradable series, demerger/rights/arrangement factors and ETF-split factors;
- warmup ≥ formation + skip + one rebalance interval, with every test window starting on a rebalance date;
- a new invariant test: for a parameter-free rule, the walk-forward P&L equals the continuous P&L;
- **one** whole-pool re-score of A2 (and the sibling studies' pools) at the 10 end dates MFT-197 pre-declared, reported as median and range, not one pinned reading.

It needs a frozen-holdout protocol amendment in the same change, because `momentum_study.py` and `pit_panel.py` are pinned.

**Scratch reading, post hoc and not applied:** both main fixes give a2mom P 0.934–0.936 and stressed 0.909–0.911 at 2026-09-04. The band across end dates is 0.90–0.94, and 0.87–0.92 stressed.

**Kill criterion, stated before the re-score.** If the stressed P at the executing broker's rates is below 0.90 at the pinned end date, or below 0.87 at most of the 10 end dates, the a2mom pilot route ends. No further re-scoring.

**Universe decision taken first (Head of Trading, session chat, 2026-10-01):** ETF/MF units stay in a2mom's universe. The metals ETFs are declared and counted as one position for concentration (MFT-210). Excluding them would have been a new cell.

**Who may approve.** It moves a2mom's own score, so it cannot be approved by the session that proposed it. **APPROVED 2026-10-01 by Deepak Chauhan, Head of Trading, in session chat** (`docs/mft_readiness/evidence/mft-199-204-approval-2026-10-01.md`).

## Proposed: group-sequential forward boundaries for monthly books (MFT-203; APPROVED 2026-10-01; implemented 2026-10-01 after the block-bootstrap check, log 137)

**Why.** Under MFT-181's single test (t ≥ 2.0 at ≥ 30 decisions), a true IR-1.1 monthly book passes 40.7% of the time and IR 0.7 19.8%, after 2.5 years (MFT-198, `process_agent/fwd.py`).

**Proposal**, for slow (monthly or slower) books only. Look at 12, 24, 36 and 60 decisions:

| Decisions | Stop for futility if | Pass if |
|---|---|---|
| 12 | t < −1.0 | never at 12 |
| 24 | t < 0 | never at 24 |
| 36 | t < 0.5 | t ≥ 2.7 |
| 60 | — | t ≥ 2.0 |

**Simulated** (200k Gaussian paths, `process_agent/gsd.py`):
- false pass at true IR 0: 2.6%, against 2.8% today;
- 72% of null books stop early, at about 34 decisions on average;
- pass at true IR 1.1: 66.7% (11% wrongly stopped for futility), against 40.7% today;
- pass at true IR 0.7: 33%.

Fat tails are not modelled. Re-run with a block bootstrap of a2mom's own series before adoption. BH across forward strategies (MFT-181) is unchanged.

**The −12.5% relative stop stays a risk brake, not evidence.** Its block-bootstrap false-fire rate is 4–8% over 30 months at IR 1.1, and it catches a zero-edge book only 11–12% of the time within 12 months.

**APPROVED 2026-10-01 by Deepak Chauhan, Head of Trading, in session chat** (`docs/mft_readiness/evidence/mft-199-204-approval-2026-10-01.md`).

## Proposed: pool membership checked in code (MFT-204; APPROVED 2026-10-01; implemented `90b6528bb`; effective-trial count RETIRED 2026-10-01 after simulation, MFT-213, log 136)

**Why.** Under MFT-185 a cell is deflated only against its own pool. A variant of an existing signal registered as a new strategy escapes that benchmark (the defect-#11 pattern). `test_strategies.py` checks only that every document has an owning strategy.
- Measured: pooling A2b into A2 moves SR0 0.1445 → 0.1429.
- A failing or big-winning cousin can push a2mom's stressed P below 0.90.
- The expected-max benchmark treats correlated trials as independent.

**Proposal**, checked at registration, before any outcome exists:
- a new cell joins an existing pool if its mean cross-sectional rank correlation with any registered cell's signal is ≥ 0.5 over shared rebalance dates;
- or if it uses the same input series and the same transform family (for example, any trailing-return window);
- the pool's trial count becomes an effective number of trials from the signal correlation matrix.

A2b and A2h belong in A2. Applies prospectively; existing verdicts are re-scored only under MFT-202.

**APPROVED 2026-10-01 by Deepak Chauhan, Head of Trading, in session chat** (`docs/mft_readiness/evidence/mft-199-204-approval-2026-10-01.md`).
