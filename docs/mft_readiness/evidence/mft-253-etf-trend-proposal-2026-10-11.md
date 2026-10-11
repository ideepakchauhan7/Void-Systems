# MFT-253 Proposal: A21 cross-asset ETF trend, one cell (decision needed)

**Date:** 2026-10-11 · **Status:** PROPOSED. Nothing is registered, implemented or run, and no ETF return or trend statistic was looked at. **Asked for by:** Head of Trading (Deepak Chauhan), in session chat ("do it"), after the review of `github.com/paperswithbacktest/awesome-systematic-trading`. **Linear:** MFT-253 (COD-257).

**Recommendation: do not register as declared.** At a realistic edge over its own universe, its gate power is about at or below the MFT-193 20% bar (below). The cell is declared in full anyway, so the decision can be made on paper.

## Why this idea
That repo has 61 coded strategies (Quantpedia ports to QuantConnect). Here is how they map onto this desk:
- **Already tested** (about a dozen): momentum, residual momentum, BAB/low volatility, turn of month, option-expiry week, short-term reversal, pairs, volatility premium, earnings announcement. These are our A2, A2h, A14, A17, A18, A3/A13, A4, A11/A12 and A8.
- **Already judged** in log 128 as A2 variants under 20% power: 52-week high, consistent momentum, momentum combined with volatility.
- **Not buildable:** about ten need point-in-time fundamentals that we do not have.
- **Do not apply:** the rest are crypto, US-only data, FX carry, or MCX with about a year of history.

Asset-class trend following (`static/strategies/asset-class-trend-following.py`, Faber 2007) is the one that is new, buildable from the PIT panel, and not a variant of an existing pool. A6 (time-series momentum) was never tested because F&O history was short; ETFs have daily history back to 2015-06.

## The cell (declared now; one configuration, no sweep)
- **Name:** `a21etf_trend10m_ew4_longonly`; new strategy folder `research/strategies/a21_etf_trend/`. Its pool has one trial and SR0 0, and it touches no other pool (MFT-185).
- **Universe** (fixed, nothing added later):

  | ETF | Asset class | First date in panel | Median turnover, last year |
  |---|---|---|---|
  | NIFTYBEES | large-cap equity | 2015-06 | ₹183 cr/day |
  | JUNIORBEES | next-50 equity | 2015-06 | ₹28 cr/day |
  | GOLDBEES | gold | 2015-06 | ₹364 cr/day |
  | LTGILTBEES | long gilt | 2016-07 | ₹4.8 cr/day |
  | LIQUIDBEES | cash leg only | — | — |

- **Excluded, with the reason:**
  - MON100, HNGSNGBEES, MAFANG and MASPTOP50 trade far above their NAV (table below), so a price trend there is partly a premium trend;
  - SILVERBEES and GILT5YBEES list only from 2022 and 2021;
  - sector ETFs would be cross-sectional cousins of A2.
- **Rule:**
  - at each month's last session, each of the four risky ETFs gets 25% of the book if its close is above the mean of its last 10 month-end closes (including this one); otherwise that 25% goes to LIQUIDBEES;
  - trades go in at the next session's close (a decision on bar t earns bar t+1);
  - closes are `pit_panel` adjusted closes (`--price-source pit`).
- **Sample:**
  - first decision 2017-04-28, the first month-end with 10 month-end closes for every ETF (LTGILTBEES lists 2016-07-14);
  - `--end-date 2026-09-30`, so about 113 decisions;
  - out-of-sample n is 70–100, depending on the walk-forward folds (folds on rebalance dates, MFT-201).
- **Costs:** the ETF delivery class at Flattrade rates, 2.6 bps a round trip, plus `DEFAULT_SLIPPAGE_BPS`, plus DP ₹20 + GST per scrip sold (about 0.2 bps on a ₹1.25M leg). Cost is not the constraint here: a faithful trend book switches a few times a year per asset.
- **Granularity and capacity:**
  - a leg is ₹1.25M on ₹5M; at the 2026-10-09 closes that is 42,000 units of LTGILTBEES (₹29.38) and 1,690 of JUNIORBEES (₹738);
  - the thinnest leg, LTGILTBEES, is about 2.6% of its median daily turnover.
- **Benchmark (gate 9):** a monthly-rebalanced equal-weighted hold of the four risky ETFs.
- **Deflation series (defect #17):** the net out-of-sample excess per month over that benchmark.
- **Drawdown (gate 12):** the relative rule (worst trailing-12-month excess > −12.5%).
- **Code:** `research/data/research/etf_trend_study.py`, reusing `bar_backtester`, `pit_panel` and the cost mirror; no new dependency.

## Gate power (MFT-193), run 2026-10-11
Command: `python -m agents.research.alpha_statistics --power ... --per-year 12` (SR0 0).

| True IR of excess over the EW hold | n 70 at 0.95 | n 70 at 0.90 | n 100 at 0.95 | n 100 at 0.90 |
|---|---|---|---|---|
| 0.1 | — | — | 8.6% | 15.9% |
| 0.2 | — | — | 14.0% | 23.8% |
| 0.3 | 17.4% | 28.5% | 21.4% | 33.6% |
| 0.5 | 32.3% | 46.4% | 41.3% | 55.9% |
| 0.8 | 60.0% | 73.3% | — | — |

**Why the realistic IR is 0.1–0.3, not 0.5+.** Trend timing earns mostly by cutting drawdowns, not by beating its own universe. Against an equal-weighted hold of the same assets, the published excess is close to zero with lower volatility. The gates score excess over the universe, and that is the right test for a timing rule. In that range, power is 9–21% at 0.95. **It reaches the 20% bar only in the best case, so it should not be registered** unless the Head of Trading judges the excess IR to be ≥ 0.3.

## Prediction (written before any run, in case it is approved)
1. Excess over the EW hold is between −1.5 and +1.5 %/yr; `universe_benchmark` fails (70%).
2. Drawdown of the absolute book is below the EW hold's (80%); the relative drawdown gate passes.
3. `deflated_sharpe` fails; verdict REJECT (75%).

## Side finding: ETF close against NAV
Measured as raw bhavcopy close ÷ same-day AMFI NAV − 1, with ISINs linked through `pit_panel/entities.jsonl`. The 2015-06 → 2026-10 files were read on 2026-10-11; this is a data fact, not a strategy result.

| ETF | Days | Median | 95th pct | Max (date) | 2025 median | 2026 median |
|---|---|---|---|---|---|---|
| MON100 | 1,302 | +1.02% | +18.97% | +27.7% (2026-06-05) | +4.9% | **+17.5%** |
| HNGSNGBEES | 1,930 | +3.57% | +18.71% | +26.1% (2020-03-19) | +10.6% | **+13.3%** |
| NIFTYBEES | 2,024 | +0.05% | +0.31% | +7.1% (2020-03-18) | +0.1% | +0.1% |
| JUNIORBEES | 2,792 | +0.14% | +0.46% | +8.8% (2024-06-04) | +0.1% | +0.1% |
| GOLDBEES | 2,024 | −0.12% | +0.61% | +6.3% (2026-01-21) | +0.3% | +0.1% |
| LTGILTBEES | 2,271 | +0.06% | +0.50% | +19.2% (2020-03-16) | +0.1% | −0.0% |

Most likely cause, not verified here: international ETFs cannot create units while the industry is at the SEBI overseas-investment limit, so their price detaches from NAV. **Why it matters beyond this cell:** a2mom's universe keeps ETF/MF units (MFT-210 decision). A momentum book that buys MON100 or HNGSNGBEES pays the premium, and the premium's own run-up looks like momentum. I did not check whether a2mom has held either one; that is a separate question.

NIFTYBEES and GOLDBEES show fewer days because the AMFI files lack rows for their earlier ISINs in 2017–2018. The script is not committed; reproduce it with this, run from the repo root with `PYTHONPATH=research`:

```python
import csv, glob, collections, json, statistics as s
from datetime import date
from data.research.bhavcopy_backfill import DEFAULT_ROOT, parse, raw_path
syms = {'MON100','NIFTYBEES','GOLDBEES','LTGILTBEES','JUNIORBEES','HNGSNGBEES'}
want = {i: e['symbol'] for e in map(json.loads, open('research/data/lake/reference/pit_panel/entities.jsonl'))
        if e['symbol'] in syms for i in e['isins']}
prem = collections.defaultdict(list)
for f in sorted(glob.glob('research/data/lake/reference/amfi_nav/*/nav_*.csv')):
    d = f[-12:-4]; day = date(int(d[:4]), int(d[4:6]), int(d[6:]))
    navs = {}
    for r in csv.DictReader(open(f)):
        try: navs[r['isin']] = float(r['nav'])
        except ValueError: pass
    navs = {k: v for k, v in navs.items() if k in want}
    p = raw_path(DEFAULT_ROOT, day)
    if navs and p.exists():
        for r in parse(p.read_bytes(), day):
            if r['isin'] in navs and r['close'] > 0:
                prem[want[r['isin']]].append((day, r['close'] / navs[r['isin']] - 1))
```

## Decision needed (Head of Trading)
- **A. Decline (recommended).** Record it in the research log as considered and not registered.
- **B. Register `a21etf_trend10m_ew4_longonly` as declared above.** This needs a named, dated approval line in CLAUDE.md before any document is emitted.
- **Either way:** whether to open a check of a2mom's exposure to premium ETFs (MON100, HNGSNGBEES).
