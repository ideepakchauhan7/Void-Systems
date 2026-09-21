# Momentum reconciliation — 17 September 2026

[Certain] **The stale-price repair is complete; profitability remains unverified.** Exchange-series coverage explained a substantial part of the missing valuations. All nine original trading ledgers reproduced, and the repaired runs have identical orders, costs, turnover and cash. Changes in reported returns therefore reflect valuation, not additional realized profit.

[Certain] The diagnostic now fills missing EQ valuations from **429,947 archived BE observations across 1,656 names**, only after independently reconstructing split/bonus factors and matching the original EQ price basis. Seven ambiguous entity mappings remain excluded. BE marks never create orders or enter the signal universe. This separation respects [NSE trade-for-trade settlement restrictions](https://www.nseindia.in/static/regulations/movement-securities-periodic-review).

| Next-session / 2 bps | Raw momentum | Risk-adjusted momentum | Benchmark |
|---|---:|---:|---:|
| Missing-price holding-days before | 8,750 | 7,730 | 22,555 |
| Missing-price holding-days after | 4,318 | 4,071 | 14,517 |
| Remaining marked holdings, ₹ lakh | 14.55 | 17.19 | 4.05 |
| Explicit dividend amounts inventoried, ₹ lakh | 3.89 | 3.80 | 3.54 |

[Certain] The dividend amounts are **unverified gross entitlements, excluded from NAV and cash**. The inventory records shares immediately before each ex-date and rejects ambiguous amounts, duplicate same-day records and fractional eligibility. Payment dates, settled entitlement, tax treatment and revisions remain unreconciled. This audit also catches dividends embedded in combined subject lines, while declining to guess their amounts.

[Certain] The three source discrepancies have different causes:

- **GEOJITFSL:** on all four disputed return dates in March 2017, both endpoint vendor closes equal the archived NSE LAST price, rather than official CLOSE. Raw rows and archive hashes substantiate this finding. Retain official exchange closes; do not force agreement between different price definitions.
- **AKG:** the 16 December 2022 break coincides with a 2-for-1 rights issue priced at ₹12, supported by its [issuer offer document](https://www.akg-global.com/wp-content/uploads/2022/12/LOF-AKG-EXIM-LIMITED.pdf). Subscription or sale of rights requires separate consideration and cash accounting; no free shares or fabricated continuity were added.
- **RELIANCE:** the 20 July 2023 break coincides with the Jio Financial demerger. The [broker listing notice](https://upstox.com/announcements/holdings/listing-details-for-jio-financial-services/) confirms one JFSL share per RIL share. Successor entitlement, listing delay and subsequent cashflows remain outside this price-only replay.

[Certain] Frozen factors, dates, capital and all three scenarios are unchanged. The following are net **price-only valuation diagnostics**, not a promotion score:

| Scenario | Raw excess | Risk-adjusted excess |
|---|---:|---:|
| same close 2bps | 10.81 pp/year | 9.09 pp/year |
| next close 2bps | 10.15 pp/year | 8.56 pp/year |
| next close 4bps | 10.06 pp/year | 8.46 pp/year |

[Certain] Excess means 12 times mean paired monthly strategy-minus-benchmark return, not factor-adjusted alpha or a CAGR difference. The delayed / 4 bps CAGRs are **27.72% raw, 26.13% risk-adjusted and 16.23% benchmark**. Writing off all residual holdings at the terminal date returns those CAGRs to **26.01%, 23.98% and 15.50%**—unchanged from the earlier terminal-cash calculation. Previously inspected dates and assumed closing-price fills do not establish independent or executable performance.

[Certain] A [46-instrument reconciliation queue](reconciliation_queue.json) now prioritizes remaining holdings by marked exposure, separately for each book. Several apparent disappearances are corporate transitions: [PEL merged into Piramal Finance](https://www.piramalenterprises.com/Assets/download/CompositeArrangement/Regulations_30_and_51_Disclosure_Effective_Date_PEL_s.pdf), [Tata Steel BSL received successor shares](https://www.tatasteel.com/media/14740/tata-steel-limited.pdf), and [3i Infotech reduced share capital](https://www.3i-infotech.com/investor-faq/). [Tata Motors’ DVR FAQ](https://www.tatamotors.com/wp-content/uploads/2024/09/FAQs-Cancellation-of-A-Ordinary-Shares.pdf) also describes trust sales for withholding, so applying only its gross exchange ratio would overstate distributed shares. JB Pharma’s issuer index identifies amalgamation disclosures, but the underlying download failed; full terms remain pending.

[Likely] The next bounded implementation is a successor-entitlement ledger, starting with PEL, Tata Steel BSL and 3i Infotech: verify share ratios, effective/allotment/tradability dates and fractional proceeds, then account for later actions on the successor. Dividend payment reconciliation follows the saved event inventory. No candidate is promoted while these accounting and global PARTIAL-quality blockers remain.

[Certain] Verification: **38 tests passed**, all 18 original/repaired ledgers checked, input/source/action hashes verified, and protected quality signals, candidate rankings, requirements and config unchanged. Peak memory was **1,032 MiB** under a 3 GiB address-space cap. The graph was refreshed; its two pre-existing C++ parsing warnings remain. The prior validation source is preserved alongside its original results.

Artifacts: [machine-readable reconciliation](reconciliation.json), [verification and write-off sensitivity](verification.json), [frozen protocol](protocol.json), [GEOJIT raw evidence](geojit_source_rows.json). Scenario-specific CSVs and entitlement JSONs are in this directory.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=research:intelligence .venv/bin/python -u -m data.research.momentum_reconciliation
PYTHONPATH=research:intelligence .venv/bin/python -m pytest -q tests/unit/test_momentum_reconciliation.py tests/unit/test_momentum_net_validation.py tests/unit/test_momentum_signal.py
```
