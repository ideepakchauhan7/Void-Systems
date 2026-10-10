# A1 overnight stock selection: freeze draft (exploration, not yet frozen)

Status 2026-10-09: prediction approved by Deepak Chauhan (Head of Trading), in session chat.
Freeze deferred until the NSE corporate-announcements test is done. If that test changes the
rule below, the changed draft goes back for re-approval before the holdout is opened.
Pool / registration: to be decided after the holdout screen (Head of Trading's choice).

## Cell (draft): `a1sel_score_cost_k10_overnight`

* Universe each session: point-in-time liquid-500 (`liquid_universe` defaults) minus names with a
  missing, zero-volume or locked (high == low) day in the trailing 126 sessions; impossible-print
  names dropped.
* Score: equal-weight mean of signed percentile ranks of the 10 factors chosen on 2016-2020
  (|IC t| >= 5): trail_gap_12m +, trail_gap_std_12m +, gap_today +, intraday_today -, ret_5d -,
  ret_21d -, close_in_day_range -, price_raw -, turnover_126d -, volume_today_vs_126d +.
* Rank by: 2016-2020-calibrated expected gap (20 score bins) + 16.2 bps if a results board meeting
  is on the next session (intimated before the decision close) - half a tick at the raw price.
* Skips: a stock on its results-meeting day; the whole night if the eligible basket's daytime
  return today is below the 2016-2020 lower tercile.
* Hold the top 10, Rs 1L each (Rs 10L book). Buy at the closing price, sell in the pre-open call auction.
* Costs: delivery statutory + DP per stock at the leg size, half tick on the buy, 2 bps impact a side;
  dividends added back at 36% tax.
* Code: `a1_data.py`, `a1_events.py`, `a1_model.py` in this folder (variant
  "score-cost+eve, skip mtg day+weak", K = 10).

## Prediction (approved 2026-10-09, before the holdout is opened)

On the sealed holdout 2024-01-01 -> 2026-09 (never read by any exploration script):
* net positive but smaller than 2021-2023: +5 to +15 bps per traded night, t >= 2;
* max drawdown < 25% of the book;
* the 2025-26 half weaker than 2024.

Fail condition: net < +10 bps or t < 2 -> the cell is dropped, not tuned.

## Announcements test (2026-10-10): rule unchanged

827,775 NSE corporate announcements 2015-09 -> 2023-12 (now in the platform lake,
`normalized/corporate/announcements_raw`). Filed in session (known at the close): only
"Press Release" is consistent (+5.8 bps t 3.5 / +5.5 t 3.3), below the |t| >= 5 BUILD rule.
Filed 15:30-16:00: nothing reliable. The cell above stands as approved.

## HOLDOUT RESULT (opened once, 2026-10-10; `a1_holdout.py`, output `runtime/a1_holdout_result.txt`)

Holdout 2024-01-01 -> 2026-08-31 (lake end), 662 nights, 69.5% traded:
net +10.9 bps per traded night, t 3.43; Rs 1.91L/yr on Rs 10L; max drawdown 7.1% of book.
By year: 2024 +18.9 (t 3.96) | 2025 +8.4 (t 1.81) | 2026 Jan-Aug +2.7 (t 0.34).
Against the prediction: inside +5..+15 with t >= 2 (yes); drawdown < 25% (yes); 2025-26 weaker
than 2024 (yes, 6.1 vs 18.9). Fail condition (net < 10 or t < 2) not triggered: passes the screen
by 0.9 bps. The edge has decayed to about zero in 2026; a forward ledger started now would
measure the 2026 regime, not 2024's.
Sanity: CHECK 2021-2023 reproduces at +19.5 (exploration +18.5; the difference is ranks taken over
names eligible at the close instead of names with a gap tonight, which removed a mild lookahead).

## Exploration record (all on 2016-2023, check period 2021-2023 seen)

Variants tried so far count as trials: 7 K x 4 cost models (top-K by trailing gap), then
3 K x 8 selection variants x impact {0, 2, 5} x tax {0, 36%}. Macro factors (FRED, lagged) and
insider/delivery factors showed nothing consistent. Known optimism: survivorship (Upstox lake has
no delisted names), unverified auction impact and post-close fills, BTST short-delivery risk.

## Approval 2026-10-10: morning designs (exploration only)

Deepak Chauhan (Head of Trading), in session chat: approve reopening the A3 gap idea, executed in
the NSE pre-open call auction, as EXPLORATION ONLY; formal registration decided later. Designs:
A) buy at the close, at 09:00 decide sell-in-auction vs hold into the day;
B) decide at 09:00 with overnight information, trade in the pre-open auction, flat the same day
(intraday cost, long and short). Same discipline: build 2016-2020, check 2021-2023, 2024+ sealed.

# Strategy 2 (design B, morning auction): frozen 2026-10-10, before its holdout was opened

Requested by Deepak Chauhan (Head of Trading), in session chat: "test strategy 2 on unseen data".
Rule exactly as explored in `a1_morning.py` (2016-2023):
* Universe: names eligible at the close of t-1 (same liquid-500 + clean rule as the overnight cell).
* Score at the pre-open auction of day t: mean of signed percentile ranks (>= 7 present) of the 9
  factors chosen on BUILD (|IC t| >= 5): gap_this_morning -, gap_vs_market_gap -,
  yesterday_close_in_range +, trail_intraday_12m +, trail_gap_12m -, ret_5d_to_yday -, price_raw +,
  turnover_126d +, volume_yday_vs_126d -.
* PRIMARY: long the top 10 and short the bottom 10 in the auction (Rs 50k a leg, Rs 10L book),
  flat at the day's close. Costs: intraday statutory (Flattrade, nil brokerage), half a tick on the
  exit, 2 bps impact each side. SECONDARY (pre-declared): long-only top 10 and short-only bottom 10,
  Rs 1L legs; a Zerodha-brokerage line; an exit-before-15:00 caveat (minute data: 94% of the move).
* Known optimism: entry at the official open assumes the auction price is our price (only the
  indicative price is seen; our order moves it); pre-open MIS shorts unconfirmed with the broker;
  upper-circuit risk on shorts unmodelled; survivorship.
* Minor contamination: the 2024-26 overnight results of the other cell were seen (not open->close).

Prediction (written before the run): PRIMARY long-short net +5 to +20 bps per leg-day, t >= 2,
continuing the decay (2025-26 weaker than 2024); long-only about zero (-5 to +8); short-only
+15 to +35. Fail condition: PRIMARY net < +10 bps or t < 2 -> dropped, not tuned.

## Strategy 2 HOLDOUT RESULT (opened once, 2026-10-10; `a1_morning_holdout.py`, `runtime/a1_morning_holdout_result.txt`)

Holdout 2024-01-01 -> 2026-08-31, 662 days. PRIMARY long-short K=10 (Flattrade costs, 2 bps impact a side):
net +24.4 bps per leg-day, t 8.01, Rs 6.15L/yr on Rs 10L, max drawdown 7.9%. At Zerodha intraday
brokerage: +17.3. By year: 2024 +26.7 (t 5.3) | 2025 +28.3 (t 5.6) | 2026 Jan-Aug +15.0 (t 2.6).
Secondary: long-only +8.9 (t 2.15, Rs 2.25L/yr); short-only +39.9 (t 6.16, Rs 10.05L/yr, DD 19.8%).
Against the prediction: PRIMARY above the predicted +5..+20 band (24.4); 2025-26 weaker than 2024
(26.7 -> 23.0, driven by 2026); long-only 8.9 (band -5..+8, just above); short-only 39.9 (band
+15..+35, above). Fail condition not triggered: passes the screen.
Sanity: CHECK 2021-2023 reproduces at +24.3 (exploration design-B table: +24.7).
Still unmeasured and decisive: our own order's impact on the auction price (recording starts
2026-10-12), pre-open MIS short acceptance at the broker, upper-circuit risk on shorts, survivorship.

## Strategy 2 stress test 1 (2026-10-10): survivorship -> passes

Same frozen rule on survivorship-free bhavcopy panels (`a1_pit.py`: every INE company that traded,
3,193 entities, 593 later stopped trading, 123 of them once eligible; pit_panel adjustment factors;
BE/BZ days untradable). Holdout 2024-01 -> 2026-08 long-short: +23.3 bps (t 7.74), Rs 5.86L/yr,
maxDD 8.6% (Upstox lake: +24.4). 2024 +27.5 | 2025 +24.9 | 2026 +11.5 (t 2.3).
Opens and closes are identical between the two sources (96% / 100% within 0.5 bps). A first run
let ETFs (INF ISINs) into the bhavcopy universe and read +31.0; ETFs are outside the study's INE
universe and outside NSE's pre-open auction, so that run is void.

## Strategy 2 post-hoc variants (2026-10-10, AFTER the holdout was opened; `a1_morning_variants.py`)

Point-in-time F&O list from the previous session's F&O bhavcopy (median 170 of 537 eligible names).
Net bps per stock-day, 2024-26 (seen) / 2026: frozen L/S all +24.4 / +15.0; long all + short F&O only
+14.0 / +5.8; L/S both F&O +12.9 / +3.0; long-only all +8.9 / +1.4; long-only F&O +6.5 / -3.5;
short-only F&O +19.2 / +9.4; short-only all +39.9 / +28.6. Most of the short-side edge is in non-F&O
names (the ones with circuit bands). Any variant chosen from this table is post-hoc and needs fresh
forward (paper) data; the 2024-26 holdout cannot judge it again.
