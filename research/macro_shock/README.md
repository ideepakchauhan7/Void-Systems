# Macro-shock NIFTY F&O pipeline

This pipeline predicts how the NIFTY 50 index reacts to global and domestic macro shocks, at horizons from 1 minute to 6 months. It turns those predictions into trades in NIFTY futures and bought NIFTY options through Upstox.

The index itself is never bought. Index prices are only analysed.

The pipeline is standalone:
- Its own config: `config/default.yaml`.
- Its own Python environment: `.venv/`.
- Its own outputs: `runtime/macro_shock/`.

It shares only data plumbing with the rest of the repo: the candle lake loader and the transaction-cost model `data/research/india_costs.py`.

> Nothing here is a promise of returns. Backtests report out-of-sample results after costs, together with a deflated Sharpe that accounts for every configuration tried. Read those numbers before trading real money.

## Pipeline

```
data/        market.py   NIFTY + India VIX (lake, Upstox public candles), 20 FRED global series
             macro.py    US/India macro releases, release-time availability, surprise z-scores
             flows.py    FII index-futures positioning, NIFTY futures OI/basis, options PCR (NSE bhavcopy)
             nse_fo.py   2026+ F&O bhavcopy and participant OI from NSE archives (the lake stops at 2025-12)
             breadth.py  market breadth from the survivorship-free pit_panel (top 500 by turnover)
             schedule.py days to / since FOMC, RBI, Budget, election count, weekly and monthly expiry
             mospi.py    India CPI, food CPI, IIP, GDP growth from MoSPI (spliced across base years)
             nsdl.py     FPI/FII daily cash flows (equity, debt) and FPI derivative activity, 2015 -> today (NSDL)
             news.py     GDELT 2.0 events -> theme coverage, tone and headline text (15-min, since 2015)
             options.py  NIFTY option chain (2019-2025), expiry calendar, Black-Scholes + VIX-calibrated IV
             events.py   event database: market shocks, news spikes, macro calendar, curated (scenario only)
             store.py    parquet cache + the ONE point-in-time join (as-of, strictly before, staleness limit)
features/    build.py    decision rows (09:10 pre-open, and every event) + ~180 features in 10 groups
             labels.py   returns at m1 m5 m15 h1 h3 d1 d3 d5 d10 d21 d63 d126, 5 vol-scaled buckets
models/      tabular.py  multinomial logit, ordinal logit, XGBoost, LightGBM, CatBoost, ensemble
             sequence.py LSTM and Transformer encoder over the last 20 pre-open feature vectors (GPU)
             text.py     FinBERT (Transformer) sentiment over GDELT headline text, per theme
             train.py    purged walk-forward, out-of-sample probabilities, E[r] and spread, group importance
strategy/    signals.py  per-style signal rules, index stop/target, risk book
             fno.py      futures vs option choice, strike/expiry, adaptive sizing on equity
backtest/    engine.py   event-driven simulation: latency, partial fills, path exits, costs, daily MTM
             analysis.py metrics, deflated Sharpe, scenarios and stress, event study, HTML report
live/        broker.py   Upstox: paper | sandbox | live (gated), pre-trade checks, protective stops
             run.py      near-real-time loop: refresh -> events -> features -> predict -> trade -> log/alert
cli.py       one entry point for all of the above
```

The styles are all set in `config/default.yaml`:

| Style | Decides at | Primary horizon | Confirms with | Instrument |
|---|---|---|---|---|
| scalp | each event | 15 min | 5 min | option, intraday only |
| tactical | each event | 1 session | 3 h | option |
| swing | 09:10 pre-open | 5 sessions | 3, 10 | futures if they fit, else option |
| positional | 09:10 pre-open | 21 sessions | 63 | futures if they fit, else option |

## Setup

```bash
cd research/macro_shock
python3 -m venv .venv
.venv/bin/python -m pip install torch==2.14.0 --index-url https://download.pytorch.org/whl/cu126
.venv/bin/python -m pip install -r requirements.txt
```

This venv is deliberately separate from the repo's `.venv`, so the repo's pinned research stack never moves. The ML stack is about 7.5 GB. PyTorch uses CUDA when a GPU is present, otherwise the CPU.

### FRED API key (recommended, free)

Without a key, macro series come from FRED's public CSV. That data has two problems:
- It is the latest revision, so later corrections leak backwards in time.
- It is dated by reference period. The pipeline guesses a conservative release date and marks those rows `pit=False`.

With a key, each value is its first release, stamped with the date it was actually released (ALFRED).

1. Create a free account at https://fredaccount.stlouisfed.org/login/secure/ (or use "Sign in" on https://fred.stlouisfed.org).
2. Open **My Account → API Keys** (https://fredaccount.stlouisfed.org/apikeys) and click **Request API Key**.
3. Describe the use, for example "personal research on macro data", accept the terms and submit. The key is a 32-character string, shown at once.
4. Put the key in your shell profile. Never commit it:
   ```bash
   echo 'export FRED_API_KEY=your_32_char_key' >> ~/.bashrc && source ~/.bashrc
   ```
5. Refetch so the macro series switch to first-release data:
   ```bash
   research/macro_shock/.venv/bin/python research/macro_shock/cli.py fetch --start 2026-09-01
   ```
   The `--start` limits the GDELT part to recent months; FRED is always refetched in full. The key-based cache lives in `runtime/macro_shock/cache/alfred/`, next to the old `cache/fred/`.
6. The key must be in the environment of whatever runs the pipeline. Non-interactive shells, cron and systemd skip `~/.bashrc`, and without the key the pipeline silently uses the revised data. In scripts, run `eval "$(grep '^export FRED_API_KEY=' ~/.bashrc)"` first.

### Upstox

The pipeline reads market data from Upstox's public endpoints, which need no token. Orders need one of these:

| Mode | Environment variable | What happens |
|---|---|---|
| `paper` | none | Local fills at the latest Upstox price plus slippage |
| `sandbox` (default) | `UPSTOX_SANDBOX_ACCESS_TOKEN` | Orders and protective stops also go to `api-sandbox.upstox.com`. Upstox acknowledges them but never fills sandbox orders, so fills stay paper. |
| `live` | `UPSTOX_ACCESS_TOKEN` plus the four gates below | Real orders to `api-hft.upstox.com/v3` |

1. Create an app at https://account.upstox.com/developer/apps. Use the **Sandbox** tab for a sandbox app and token.
2. For live trading, generate the daily access token through the app's OAuth login (it expires every morning). Export it as `UPSTOX_ACCESS_TOKEN`.
3. Live order APIs may require a whitelisted static IP and algo identification under SEBI's retail-algo framework. See `docs/sebi_algo_registration.md` in this repo and Upstox's current API documentation.

Live orders are refused unless all four gates pass:
1. `live.mode: live` in the config.
2. `export MACRO_SHOCK_LIVE_CONFIRM=I_ACCEPT_REAL_ORDERS`.
3. The file `runtime/macro_shock/LIVE_ENABLED` exists.
4. The file `runtime/macro_shock/KILL` does not exist. `touch runtime/macro_shock/KILL` stops new entries instantly; exits still run.

Every order also passes these pre-trade checks:
- lots per order;
- maximum open positions;
- orders per day;
- one order per second;
- market hours;
- a marketable LIMIT price within `price_band_pct` of the last price. The pipeline never sends a bare MARKET order.

Futures entries get a broker-side SL-M stop. Options carry none, because the premium is the whole risk.

These orders do not pass through the repo's C++ engine or its RiskGate. The checks above are the pipeline's only pre-trade controls.

## Running

```bash
PY=research/macro_shock/.venv/bin/python        # from the repo root
$PY research/macro_shock/cli.py fetch            # FRED, options PCR, GDELT history (about 1.5 h the first time)
$PY research/macro_shock/cli.py encode-text      # FinBERT over GDELT headlines (GPU, incremental)
$PY research/macro_shock/cli.py build            # decision rows, features, labels
$PY research/macro_shock/cli.py train            # every model x horizon, walk-forward (-> runtime/macro_shock/models/)
$PY research/macro_shock/cli.py backtest         # backtest + scenarios + event study -> HTML report
$PY research/macro_shock/cli.py sweep            # declared threshold sensitivity (counted as trials)
$PY research/macro_shock/cli.py live --once --mode paper   # one live cycle
$PY research/macro_shock/cli.py live             # loop every 5 min, 09:05-15:30 IST, weekdays
```

### Backtest options

```bash
$PY research/macro_shock/cli.py backtest --themes geopolitics,energy     # only trades triggered by these themes
$PY research/macro_shock/cli.py backtest --styles swing,positional       # by horizon family
$PY research/macro_shock/cli.py backtest --cost-mult 2 --fill-ratio 0.5  # stress: costs x2, half fills
$PY research/macro_shock/cli.py build --latency 60 && $PY research/macro_shock/cli.py backtest --latency 60
$PY research/macro_shock/cli.py backtest --model xgboost                 # trade another model's predictions
```

The report (`runtime/macro_shock/backtests/report_*.html`) contains:
- equity and drawdown charts;
- results by style, horizon, instrument and triggering theme;
- the scenario and stress grid;
- per-horizon model skill, and which feature groups matter at each horizon;
- the event study (reaction by theme and severity against a matched control);
- the option-pricing error.

### Live outputs (`runtime/macro_shock/live/`)

- `signals.jsonl`: every decision, including why a trade was not taken.
- `orders.jsonl`, `fills.jsonl`, `pnl.jsonl`.
- `predictions.jsonl`: used for model-degradation checks.
- `alerts.jsonl`: drawdown, exposure, stale inputs, model degradation, failed cycles.
- `status.json` and `book.json`.

## Design rules

- **Point in time.** Every input has an `available_at` in IST, and features join with `store.asof`, strictly before the decision. Examples:
  - US closes are usable from 03:00 IST the next day.
  - Bhavcopy data is usable from 20:00 IST.
  - GDELT slots are usable from the end of their hour.
  - Macro prints are usable from their release time.
- **Labels are tradable.** A decision made at time t fills at the first bar after t plus latency. Session horizons run open to open.
- **Walk-forward only.** Every backtested prediction is out-of-sample, from a model trained on labels that ended before the test block, plus a one-day embargo. Penalties and early stopping use the end of the training window, never the test block.
- **Honest sample size.** Overlapping labels are counted as non-overlapping windows (`n_effective`). A horizon below `min_effective_obs` may confirm another horizon but cannot trade on its own. That applies to 63 and 126 sessions.
- **Multiple testing.** Every trained model and every backtest is appended to `runtime/macro_shock/trials.jsonl`. The deflated Sharpe benchmark rises with the number of backtests tried.
- **Curated events are hindsight.** `data/curated_events.yaml` lists well-known shocks chosen because they mattered. They are used for scenario analysis only, never as model inputs.

## Known limitations

- Option prices in the backtest come from Black-Scholes with IV calibrated to India VIX. Against real 2019–2025 closes, the median error is 6–11% of premium, with a p90 of 57–80% within 4 days of expiry. See `runtime/macro_shock/cache/option_pricing_validation.csv`.
- Futures are backtested at the index level. The basis and the roll are ignored.
- `data/scheduled_events.yaml` is maintained by hand: add each year's FOMC and RBI dates when they are published. Off-cycle decisions go in with `scheduled: false`.
- There is no consensus-forecast feed. A macro "surprise" is measured against the mean of the last three prints.
- India CPI, food CPI, IIP and GDP come from MoSPI's API (`data/mospi.py`) and are the latest estimates, not first releases. IIP and GDP revisions are large, so these rows are `pit=False` and use conservative release lags; Aug IIP, out on the 28th of the next month, is only used from the 12th of the month after that.
- Participant OI, futures OI and PCR come from the lake for 2019–2025 and from `nse_fo.py` (runtime/) from 2026; `fetch` and the live loop keep them current. NSDL FPI cash and derivative flows cover 2015 to today and are refreshed daily. NSDL's terms prohibit redistribution, so that data stays in `runtime/`.
- GDELT's own archive has gaps (404 slots), for example in late 2020.
- 1-minute NIFTY data starts in 2022, so intraday horizons have about 4.5 years of history.
- Before 2019 NIFTY had only monthly options, so the calendar uses monthly expiries there.
- The lot size of 65 is used for all history.
- In live mode, global closes come from FRED, which can lag by a day or more; a paid feed would close this gap.

## Extending

- **A data source:** return a frame with `available_at` plus feature columns, and add it as a block in `features/build.py::features`.
- **A news theme:** add a rule to `news_themes` in the config (CAMEO quad/root codes, FIPS action-geo, actor countries, or URL phrases), then re-run `fetch` for the months you want.
- **A shock detector:** add a rule to `market_shocks.rules`.
- **A model:** add a class with `fit` and `predict_proba` (5 columns) to `models/tabular.py::REGISTRY`, then list it under `model.*_models`.
- **A style:** add it under `styles` and give it `fno.prefer` and `fno.otm_steps` entries.
