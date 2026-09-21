# Feasibility Assessment: Minute-Resolution PIT Price Panel (MFT-020)

## Overview
The goal of this discovery is to determine the feasibility of constructing a point-in-time (PIT) price panel at minute resolution, extending the current daily PIT panel (`data/research/pit_panel.py`).

## Current State
- **Daily PIT**: Successfully implemented. It uses the NSE bhavcopy archive (which contains all traded securities regardless of current listing status) as the foundation and applies corporate action adjustments from the corporate-actions lake.
- **Minute Lake**: Currently constructed using the Upstox V3 historical-candle API. This API relies on the live instrument master, which **holds no delisted names**. Consequently, all intraday research (e.g., A13) fails the `point_in_time` gate because it cannot account for companies that existed during the sample period but have since delisted.

## Constructibility Analysis

### 1. Available Sources
- **NSE Bhavcopy Archive**: Provides a survivorship-free record of daily trades. It does **not** provide minute-resolution data.
- **Upstox V3 API**: Provides minute-resolution data but is constrained by the live instrument master.
- **Upstox Expired Instruments API (`/v2/expired-instruments/`)**: 
  - This API is confirmed to work for **derivatives (Futures/Options)**, as used in `data/research/expired_instruments.py`.
  - It is currently unknown if this API supports `NSE_EQ` (cash equity) keys for delisted companies.

### 2. Technical Path to Implementation
If the Upstox Expired Instruments API supports cash equities:
1.  **Identify Delisted Keys**: Extract ISINs from the daily PIT panel that are absent from the live instrument master.
2.  **Fetch Minute Bars**: Use the `/v2/expired-instruments/historical-candle/` endpoint to pull minute-bars for these keys.
3.  **Adjust Prices**: Apply corporate action adjustments to the fetched bars to ensure continuous returns across splits/bonuses (similar to the logic in `pit_panel.py`).
4.  **Merge**: Join these bars with the existing minute lake.

### 3. Blockers
- **API Support**: If Upstox does not serve historical minute bars for delisted cash equities via the expired-instruments API, there is no known free source for this data.
- **Data Volume**: A full PIT minute lake would be significantly larger than the current one, though likely manageable within current storage limits.

## Cost Assessment
- **Current Sources**: $\text{Cost} = 0$ (Free/included in existing plan).
- **Alternative**: A professional data vendor (e.g., Refinitiv, Bloomberg) would be required if Upstox cannot provide the data. This would involve a significant recurring cost.

## Impact: What it Would Unblock
- **`point_in_time` Gate**: Every intraday strategy currently failing this gate (including the most promising candidates) could potentially pass.
- **Research Validity**: It would remove the "survivorship" bias from all intraday research, preventing the flattery of results where the "losers that kept losing" are absent from the sample.

## Verdict
**Feasibility: Conditional / Low.**
The feasibility depends entirely on whether the Upstox Expired Instruments API supports `NSE_EQ`. Given the existing documentation in `CLAUDE.md` and `docs/research_status.md` stating that this is "fully unavailable at minute resolution", the probability is low. However, a targeted API test using a few known delisted ISINs is the only way to confirm this definitively.
