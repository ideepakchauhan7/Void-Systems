# Successor-share reconciliation — 18 September 2026

[Certain] **Six verified predecessor events are now represented by seven successor legs, but the momentum strategy remains research-only.** The replay snapshots record-date inventory once, supports multi-leg schemes, carries the predecessor mark through the blackout, grants only whole successor shares, and permits later sales only on a scheduled rebalance with an archived EQ execution price.

| Verified successor leg | Record date | Release used | Ratio |
|---|---:|---:|---:|
| [3i Infotech capital reduction](https://www.3i-infotech.com/wp-content/uploads/downloads/2021/10/Intimation-under-Regulation-30-of-SEBI-LODR-Recommencement-of-trading-in-equity-shares-of-the-Company-after-implementation-of-Scheme-of-Arrangement.pdf) | 2021-08-31 | 2021-10-22 | 1 new : 10 old |
| [Tata Steel BSL merger](https://www.tatasteel.com/media/14740/tata-steel-limited.pdf) | 2021-11-16 | 2021-11-24 | 1 Tata Steel : 15 BSL |
| [PEL/Piramal Finance merger](https://www.piramalfinance.com/content/dam/piramalfinance/pdf/stakeholder/composite-scheme-of-arrangement-2024/pfl-se-intimation-20092025-sd.pdf) | 2025-09-23 | 2025-11-07 | 1 : 1 |
| [JB Pharma/Torrent Pharma merger](https://www.torrentpharma.com/docs/1_d208f60742.pdf) | 2026-07-17 | 2026-07-28 | 51 Torrent : 100 JB |
| [MEGH to new Meghmani Organics](https://meghmani.com/wp-content/uploads/2021/08/Information-Memorandum-dated-03-08-2021-MOL.pdf) | 2021-05-19 | 2021-09-02 | 1 MOL : 1 MEGH |
| [MEGH to Meghmani Finechem](https://meghmani.com/wp-content/uploads/2021/08/Information-Memorandum-dated-03-08-2021-MOL.pdf) | 2021-05-19 | 2021-09-02 | 94 MFL : 1,000 MEGH |
| [INOX Leisure/PVR merger](https://nsearchives.nseindia.com/corporate/PVR_23022023152037_PVRReg30IntimationletterShareallotment.pdf) | 2023-02-17 | 2023-03-08 | 3 PVR : 10 INOX |

[Certain] MOL and MFL were listed on 18 August 2021, but the adjusted point-in-time panel first marks both on 2 September, so the diagnostic delays release until that date. [Certain] A signed exchange disclosure records PVR share credit on 7 March 2023; the panel's next archived session is 8 March.

| Next-close / 4 bps | Raw | Risk-adjusted | Benchmark |
|---|---:|---:|---:|
| CAGR | 28.16% | 26.56% | 16.30% |
| Annualized mean monthly excess | 10.39 pp | 8.78 pp | 0.00 pp |
| Missing-price holding-days | 346 | 501 | 9,636 |
| Successor-blackout holding-days | 145 | 90 | 164 |
| Remaining unliquidated mark | ₹11.69 lakh | ₹12.55 lakh | ₹3.26 lakh |

[Certain] MEGH no longer remains as a raw-book terminal stale position, and INOX Leisure no longer remains in the risk-adjusted book. [Certain] JPASSOCIAT has no verified successor entitlement; the successor-only run retains its raw stale mark, while the later BE-exit layer can liquidate it from archived trade-to-trade evidence. [Certain] Tata Motors DVR remains excluded because issuer trust sales, withholding, tax, and fractional proceeds make the account-level distribution holder-specific.

[Certain] Fractional successor shares receive zero cash and zero NAV until registrar settlement is verified. Conversion creates no order or trading cost. The global `PARTIAL` data-quality status and forward validation remain promotion blockers.

[Certain] Verification: all nine frozen execution ledgers and nine BE-valuation ledgers reproduced; all generated ledgers are finite and cash-funded; every event released; **47 targeted tests passed**; peak RSS was **1,033 MiB** under the 3 GiB cap.

Artifacts: [machine-readable result](successor_reconciliation.json), [frozen successor protocol](../successor_protocol.json).

```bash
PYTHONPATH=research:intelligence .venv/bin/python -u -m data.research.momentum_reconciliation
PYTHONPATH=research:intelligence .venv/bin/python -m pytest -q tests/unit/test_momentum_reconciliation.py tests/unit/test_momentum_be_exits.py tests/unit/test_momentum_net_validation.py tests/unit/test_momentum_signal.py
```
