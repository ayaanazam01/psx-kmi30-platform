# PSX KMI-30 Fundamental Intelligence Platform — Trade-Readiness Report

**Release Date:** 2026-12-13 (UTC)  
**Active Verified Database:** `data/psx_kmi30.db` (`29.09 MB`, `PRAGMA integrity_check = ok`)  
**Exact Database SHA-256:** `530754a5fe24e4e8eca6f41be9f5d216b5b2e374eff2af0a5a99b7c1c6176e52`  
**Backend Bundle Size (Measured):** `44` files, **`30.98 MB`** uncompressed (`0` heavy OCR/ML libs bundled)  
**Platform Verdict:** **DECISION-SUPPORT RESEARCH TERMINAL (`6/30 TRADE_READY`, `24/30 RESEARCH_ONLY`, `0/30 INSUFFICIENT_VERIFIED_DATA`)**

> **Honesty Statement:** No stock is labeled `TRADE_READY` unless it passes all 6 rule-computed gates simultaneously (`verified_fresh_filings`, `accounting_gates_passed`, `price_fresh`, `valuation_models_converged <= 50%`, `liquidity_passed`, `shariah_determinable`). The platform as a whole is a **decision-support research terminal**, not an automated capital-execution system.

---

## 1. `C:\FYP2\FINANCIAL DATASET` Audit, Deduplication & Cleanup Summary

All `13.75 GB` (`2,739` PDFs across 4 folders and 6 multi-part Google Drive `.zip` archives) inside `C:\FYP2\FINANCIAL DATASET` were hashed and audited:
- **Removed:** `1,529` non-KMI-30 historical ticker files, `663` exact SHA-256 duplicates, `4` corrupt files, `78` 1–3 page board stubs, and all 6 redundant multi-part `.zip` archives (**`13.43 GB` reclaimed**).
- **Retained in 3 Clean Folders ONLY (`791` unique verified 30-constituent PDFs, 100% SHA-256 indexed):**
  1. `C:\FYP2\FINANCIAL DATASET\Annual_Reports\<TICKER>\` (`30` ticker folders, `214` PDFs, `2,392.0 MB`)
  2. `C:\FYP2\FINANCIAL DATASET\Quarterly_Reports\<TICKER>\` (`30` ticker folders, `577` PDFs, `2,181.4 MB`)
  3. `C:\FYP2\FINANCIAL DATASET\Metadata\` (`DATA_MANIFEST.csv` + official PSX `KMI30_HISTORICAL_MEMBERSHIP.csv`)
- **Net Value Added to DB:** `465` genuinely new unique `>= 4`-page financial reports (`5` Annual + `460` 2020–2026 Quarterly) were ingested non-destructively (`preserve_verified=True`), expanding verified interim statements from **`510` to `1,352`** (`+165%`).

---

## 2. Before vs. After Coverage Matrix & Database Parity

| Metric | Pre-Audit Baseline (Stage 0) | Post-Rebuild Verified DB (Stage 7) | Delta |
|---|---:|---:|---:|
| Total Financial Statements | `1,816` | **`2,944`** | `+1,128` |
| `VERIFIED` Statements | `1,456` | **`2,333`** (`981` FY + `1,352` Interim) | `+877` (`+60.2%`) |
| `REVIEW_REQUIRED` Statements | `134` | **`197`** | `+63` |
| `REJECTED` Statements | `226` | **`414`** | `+188` |
| Extracted Financial Line Items | `24,594` | **`39,075`** | `+14,481` |
| Fundamental Metrics Persisted | `22,488` | **`23,557`** | `+1,069` |
| Shariah Screening Rows | `213` | **`217`** (`30/30` companies) | `+4` |
| Market Observations | `39,198` | **`39,198`** (`2021-11-02` to `2026-12-11`) | `0` |
| Companies with `VERIFIED` Valuation | `30/30` | **`30/30`** (`25/30` TTM, `0` Stale) | `0` blocked |
| Blind-Test Verbatim PDF Accuracy | Untested | **`100.0%`** single-cell (`463/463` Interim, `241/241` Annual) | Verified |

### Final Statement Coverage Breakdown (30 Constituents)
- **`FY`:** BS `326 V / 5 RR / 82 REJ` | PL `323 V / 28 RR / 36 REJ` | CF `330 V / 45 RR / 6 REJ`
- **`Q1`:** BS `104 V / 1 RR / 59 REJ` | PL `192 V / 6 RR / 38 REJ` | CF `190 V / 29 RR / 0 REJ`
- **`H1`:** BS `90 V / 1 RR / 55 REJ` | PL `162 V / 16 RR / 26 REJ` | CF `174 V / 19 RR / 2 REJ`
- **`9M`:** BS `96 V / 1 RR / 64 REJ` | PL `164 V / 16 RR / 40 REJ` | CF `182 V / 30 RR / 6 REJ`
- **Zero-Corruption Checks:** `0` bogus `Q4` rows, `0` intra-filing scale clashes, `0` unbracketed tax-sign violations, `0` look-ahead violations.

---

## 3. Resolution of All 8 Live `LUCK` Audit Findings (Stage 0.4 `a–h`)

| # | Defect | Resolution Status | Verified Evidence |
|---|---|---|---|
| **a** | `ROA`/`ROE`/`ROIC` `N/A` in `FY2017` | **EXPLAINED (EXPECTED)** | `FY2016` BS unavailable on PSX; `FY2018–FY2026` all compute with average balances. |
| **b** | `LUCK FY2023` EBITDA `N/A` | **FIXED** | Verbatim `16,752,061` thousand PKR D&A extracted from `LUCK_AnnualReport_FY2024.pdf` p. 356; unbroken 8Y EBITDA `FY2019–FY2026`. |
| **c** | `Operating Margin > Gross Margin` (`FY24–26`) | **FIXED** | `_derive_ebit()` enforces strict Core EBIT (`GP - Core OpEx`), separating `operating_profit_incl_other_margin`; `10/10` LUCK years now satisfy `Core OM <= GM`. |
| **d** | `FY2022` OCF Margin `-8.90%` swing | **VERIFIED GENUINE** | Confirmed verbatim on `LUCK_AnnualReport_FY2022.pdf` p. 276 (`-29,483,740` thousand PKR operating cash outflow). |
| **e** | `FY2023` Revenue jump (`459.46B -> 411B`) | **FIXED** | Verbatim unlabeled Net Revenue subtotal rescue (`pl_pre_cos_subtotals`) captured `385,125,191` (`385.13B`) on p. 282; `FY21–FY26` revenue now monotonic (`207B -> 331B -> 385B -> 411B -> 450B -> 516B`). |
| **f** | Unexplained ML badge | **FIXED** | Clickable `ML: EXPLORATORY` modal explains exact HAC t-stat, DSR, baseline benchmarks, and survivorship caveat. |
| **g** | Single basis & missing cell provenance | **FIXED** | Ratios page adds `CONSOLIDATED`/`UNCONSOLIDATED` toggle, prices as-of date, and clickable per-cell provenance drawer. |
| **h** | Unversioned Shariah thresholds | **FIXED** | Driven by `data/raw/metadata/shariah_methodologies.json` (`KMI30_PSX_MEEZAN_V2024`, effective `2024-01-01`) with UI badge. |

---

## 4. Per-Company Trade-Readiness Matrix (All 30 KMI-30 Constituents)

| Ticker | Base Period | Price (PKR) | Fair Value (PKR) | Confidence | 60d ADV (PKR M) | Status | Risk Flags / Failed Gate Reason |
|---|---|---:|---:|---|---:|---|---|
| **DGKC** | `TTM (Q1 FY2027)` | 202.69 | 269.87 | `HIGH` | 455.0 | **`TRADE_READY`** | — |
| **FFL** | `TTM (9M FY2026)` | 14.87 | 3.65 | `HIGH` | 37.1 | **`TRADE_READY`** | — |
| **MLCF** | `TTM (Q1 FY2027)` | 103.68 | 97.18 | `MODERATE` | 780.5 | **`TRADE_READY`** | — |
| **PAEL** | `TTM (9M FY2026)` | 32.04 | 39.88 | `MODERATE` | 133.1 | **`TRADE_READY`** | — |
| **SSGC** | `TTM (Q1 FY2027)` | 22.95 | 12.51 | `MODERATE` | 125.2 | **`TRADE_READY`** | `CIRCULAR_DEBT_EXPOSURE` |
| **TREET** | `TTM (Q1 FY2027)` | 26.22 | 22.52 | `MODERATE` | 153.6 | **`TRADE_READY`** | — |
| **AIRLINK** | `FY2026` | 108.98 | 145.20 | `LOW` | 66.9 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **ATRL** | `TTM (Q1 FY2027)` | 874.34 | 1,477.84 | `LOW` | 431.2 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **CPHL** | `TTM (Q1 FY2027)` | 59.63 | 43.37 | `LOW` | 40.5 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **EFERT** | `FY2025` | 217.40 | 130.62 | `LOW` | 279.3 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **ENGROH** | `TTM (Q1 FY2026)` | 302.58 | 688.91 | `LOW` | 428.6 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **FCCL** | `FY2026` | 58.88 | 39.32 | `LOW` | 334.6 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **FFC** | `TTM (9M FY2026)` | 576.35 | 459.27 | `LOW` | 438.5 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **GAL** | `TTM (Q1 FY2027)` | 524.48 | 299.08 | `LOW` | 277.2 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **GHNI** | `TTM (Q1 FY2027)` | 1,153.89 | 770.02 | `LOW` | 129.2 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **HCAR** | `TTM (H1 FY2027)` | 195.18 | 211.74 | `LOW` | 37.3 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **HUBC** | `TTM (Q1 FY2027)` | 210.97 | 215.61 | `LOW` | 449.7 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE`, `CIRCULAR_DEBT_EXPOSURE` |
| **LUCK** | `TTM (Q1 FY2027)` | 418.93 | 313.46 | `LOW` | 413.4 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **MARI** | `TTM (Q1 FY2027)` | 693.80 | 426.75 | `LOW` | 659.0 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE`, `CIRCULAR_DEBT_EXPOSURE` |
| **MEBL** | `TTM (9M FY2026)` | 539.54 | 246.98 | `LOW` | 355.5 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **NML** | `TTM (Q1 FY2027)` | 128.06 | 247.20 | `LOW` | 102.7 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **NRL** | `TTM (Q1 FY2027)` | 436.42 | 259.11 | `LOW` | 861.3 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **OGDC** | `FY2026` | 290.69 | 201.93 | `LOW` | 545.5 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE`, `CIRCULAR_DEBT_EXPOSURE` |
| **PPL** | `TTM (Q1 FY2027)` | 207.13 | 137.14 | `LOW` | 562.4 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE`, `CIRCULAR_DEBT_EXPOSURE` |
| **PRL** | `TTM (Q1 FY2027)` | 79.15 | 78.01 | `LOW` | 1,748.5 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **PSO** | `FY2026` | 353.17 | 373.62 | `LOW` | 652.3 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **SAZEW** | `TTM (Q1 FY2027)` | 1,359.22 | 1,578.77 | `LOW` | 295.5 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **SEARL** | `TTM (Q1 FY2027)` | 77.58 | 53.27 | `LOW` | 112.8 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |
| **SNGP** | `TTM (Q1 FY2027)` | 87.23 | 90.77 | `LOW` | 137.7 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE`, `CIRCULAR_DEBT_EXPOSURE` |
| **SYS** | `TTM (9M FY2026)` | 117.86 | 43.39 | `LOW` | 154.2 | `RESEARCH_ONLY` | `MODEL_DIVERGENCE` (`>50%`) |

---

## 5. Remaining Gaps & Prerequisites Before Live Capital Execution

1. **Inter-Model Valuation Dispersion (`24/30` Stocks):** Under Pakistan's high nominal WACC (`~20–24%`) and `3.5%` terminal growth cap, intrinsic DCF/DDM values diverge by `> 50%` from peer relative multiples across 24 stocks. Analysts should review the side-by-side **DCF, Multiples, EPV, Reverse DCF, and Monte Carlo P10–P90** distributions before acting.
2. **Required-Field Cash-Flow CapEx & D&A Shortfalls (`EXTRACTION_ACCURACY_REPORT.md`):** While blind single-cell verbatim accuracy on `VERIFIED` values is **`100.0%`**, 4-year required-field coverage averages **`89.81%`** (below the `95%` stretch goal) solely because `capex` (`62.1%`) and `depreciation_amortisation` (`76.7%`) sit in footnote disclosures or multi-line sub-schedules on a subset of legacy filings.
3. **ML Signal Status (`EXPLORATORY`):** None of the 4 ML models clears the HAC `t-stat > 2.0` + `DSR >= 0.95` promotion gate; ML scores remain strictly exploratory research and never influence composite fair value or Trade-Readiness.
4. **Live Market Feed & Order Execution Prerequisites:** Before committing live capital, integrate an authenticated live PSX tick/order-book feed (replacing end-of-day batch prices), point-in-time historical KMI-30 constituent backtesting (eliminating survivorship bias), scheduled PUCARS filing auto-ingestion alerts, and broker OMS / compliance pre-trade checks.
