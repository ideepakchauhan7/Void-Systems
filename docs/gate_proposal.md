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

## New gate: a declared portfolio of candidates (PROPOSED 2026-09-26, MFT-151; not approved, not implemented)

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
