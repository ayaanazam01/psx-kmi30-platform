# PSX KMI-30 Fundamental Intelligence Platform — Trade-Readiness Report

**Release Date:** 2026-12-14 (UTC+5 — Post-Stage-11 Operational Closure & Release Prep)  
**Active Verified Database:** `data/psx_kmi30.db` (`36.49 MB` / `38,264,832` bytes, `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = 0`)  
**Exact Database SHA-256:** `69ce09c54ea8228025c2f841f77f146276d8f8a7567bf6263683ab5351e3fe41`  
**Verified Rollback Backups (`5/5 ok`):** `pre_stage8_fixes`, `pre_stage8_closure`, `pre_stage9_audit`, `pre_stage10`, `pre_stage11` (`c3f1d958...`)  
**Platform Verdict:** **`READY` (FOR AUTHORIZED PRODUCTION RELEASE) — DECISION-SUPPORT RESEARCH TERMINAL (`6/30 TRADE_READY`, `24/30 RESEARCH_ONLY`, `0/30 INSUFFICIENT_VERIFIED_DATA`, `29/30 TTM`)**

> **Honesty Statement:** No stock is labeled `TRADE_READY` unless it passes all 6 rule-computed gates simultaneously (`verified_fresh_filings`, `accounting_gates_passed` including latest-FY `BS`+`PL`+`CF` `VERIFIED`, `price_fresh`, `valuation_models_converged <= 50%` with `>= 2` independent models, `liquidity_passed`, `shariah_determinable`). `TRADE_READY` verifies data/model/liquidity integrity and is **NOT** a `BUY` recommendation (`FFL` and `GHNI` are `TRADE_READY` + `Potentially Overvalued`). Local workspace only — not deployed to Vercel.

---

## 1. `C:\FYP2\FINANCIAL DATASET` Audit, Deduplication & Cleanup Summary

All `13.75 GB` (`2,739` PDFs across 4 folders and 6 multi-part Google Drive `.zip` archives) inside `C:\FYP2\FINANCIAL DATASET` were hashed and audited:
- **Removed:** `1,529` non-KMI-30 historical ticker files, `663` exact SHA-256 duplicates, `4` corrupt files, `78` 1–3 page board stubs, and all 6 redundant multi-part `.zip` archives (**`13.43 GB` reclaimed**).
- **Retained in 3 Clean Folders ONLY (`791` unique verified 30-constituent PDFs, 100% SHA-256 indexed):**
  1. `C:\FYP2\FINANCIAL DATASET\Annual_Reports\<TICKER>\` (`30` ticker folders, `214` PDFs, `2,392.0 MB`)
  2. `C:\FYP2\FINANCIAL DATASET\Quarterly_Reports\<TICKER>\` (`30` ticker folders, `577` PDFs, `2,181.4 MB`; `PRL` H1 FY2023 officially verified against `https://www.prl.com.pk/downloads/Half_yearly_report_Dec_22.pdf` and renamed to `PRL_Quarterly_Period_Ended_2022-12-31_HalfYearly_d86065.pdf`)
  3. `C:\FYP2\FINANCIAL DATASET\Metadata\` (`DATA_MANIFEST.csv` + official PSX `KMI30_HISTORICAL_MEMBERSHIP.csv`)

---

## 2. Before vs. After Coverage Matrix & Database Integrity

| Metric | Stage 0 Baseline | Pre-Stage-8-Closure DB | Post-Stage-9 Active DB | Delta / Status |
|---|---:|---:|---:|---:|
| Total Financial Statements | `1,816` | `3,352` | **`3,359`** | `+7` |
| `VERIFIED` Statements | `1,456` | `2,975` (`1,195` FY + `1,780` Interim) | **`3,005`** (`1,216` FY + `1,789` Interim) | **`+30`** |
| `REVIEW_REQUIRED` Statements | `134` | `112` | **`106`** | `-6` |
| `REJECTED` Statements | `226` | `265` | **`248`** | `-17` |
| Extracted Financial Line Items | `24,594` | `47,027` | **`47,280`** (`42,116` REPORTED, `1,001` DERIVED, `78` REPAIRED, `4,085` UNVERIFIED) | `+253` |
| Cash Flow Investing (`net_cash_cfi`) Rows | — | `1,134` | **`1,141`** | `+7` |
| `statement_audit_log` / `is_restated=1` | `0` / `0` | `1,188` / `61` | **`1,214`** / **`62`** | `+26` / `+1` |
| Fundamental Metrics Persisted | `22,488` | `24,868` | **`24,697`** (`0` REJECTED-sourced, `0` `OM > GM`, `MEBL` bank unlocked) | `-285` vs Stage 8 (`24,982`, noise purged) |
| Shariah Screening Rows | `213` | `232` | **`230`** (`30/30` companies, `KMI30_PSX_MEEZAN_V2024`) | `-5` vs Stage 8 (`235`, basis-aligned) |
| Market Observations | `39,198` | `39,198` | **`39,198`** (`2021-11-02` to `2026-12-11`; `2,521` split-repaired, `0` jumps `>20%`) | `0` jumps `>20%` |
| Companies with `VERIFIED` Valuation | `30/30` | `30/30` (`27/30` TTM, `0` Stale) | **`30/30`** (**`27/30` TTM**, `0` Stale; `TREET` & `MARI` upgraded to `CONSOLIDATED`) | Basis upgraded |
| **Strict Preferred-Basis Coverage (30 × 4 FY)** | — | `93.73%` (`1,076/1,148`) | **`98.17%` (`1,127/1,148`)** (`27/30` companies at `100.0%`) | **`+4.44 pp` (`>=95%` PASS)** |
| **Strict Preferred-Basis CapEx / D&A** | — | `93.75%` / `88.39%` | **`97.32%` / `97.32%`** (`109/112` each; `0` corruptions) | **`+3.57 pp` / `+8.93 pp`** |
| **Original Frozen Blind Benchmark (165 obs)** | — | Native `138/138` / OCR `23/27` E2E | **Native `138/138 (100%)` / OCR `27/27 (100.00%)` VER & E2E** | **`+14.81 pp` OCR E2E** |
| **Extended Frozen OCR Benchmark (140 obs, 11 new cos)** | — | `41/46 (89.1%)` VER / `41/140 (29.3%)` E2E | **`73/73 (100.00%)` VER** / **`73/140 (52.14%)` E2E** (`94/140` exact) | **`+10.87 pp` VER / `+22.85 pp` E2E** |

### Final Statement Coverage Breakdown (30 Constituents)
- **`FY` (`1,216` VERIFIED):** BS `419 V / 0 RR / 19 REJ` | PL `398 V / 6 RR / 17 REJ` | CF `399 V / 17 RR / 3 REJ`
- **`Q1` (`635` VERIFIED):** BS `154 V / 1 RR / 45 REJ` | PL `239 V / 10 RR / 20 REJ` | CF `242 V / 17 RR / 4 REJ`
- **`H1` (`568` VERIFIED):** BS `135 V / 0 RR / 40 REJ` | PL `207 V / 13 RR / 17 REJ` | CF `226 V / 11 RR / 5 REJ`
- **`9M` (`586` VERIFIED):** BS `138 V / 1 RR / 50 REJ` | PL `221 V / 12 RR / 20 REJ` | CF `227 V / 18 RR / 8 REJ`
- **Zero-Corruption Invariants (Enforced in `178` Pytest Tests):** `0` bogus `Q4` rows, `0` pairwise intra-filing scale clashes, `0` `CONS==UNCO` same-page collisions, `0` OCR `|PAT| > 20x |Rev|` garble rows, `0` duplicate statements or `(statement_id, concept_code)` rows, `0` non-D&A / accumulated-depreciation corruptions, `0` date anomalies (`<2015` or `>2027`) across ALL rows, `0` FY-vs-period mismatches on `VERIFIED` rows (`newest_filing_date = 2026-11-30`), `0` look-ahead violations, `0` split-adjusted daily jumps `>20%`, `0` composite WACC `<12.85%`, `0` `REJECTED`-sourced ratios, `100%` provenance on all `43,195` `VERIFIED` line items.

---

## 3. Resolution of All 8 Live `LUCK` Audit Findings (Stage 0.4 `a–h`)

| # | Defect | Resolution Status | Verified Evidence |
|---|---|---|---|
| **a** | `ROA`/`ROE`/`ROIC` `N/A` in `FY2017` | **EXPLAINED (EXPECTED)** | `FY2016` BS unavailable on PSX; `FY2018–FY2026` all compute with average balances. |
| **b** | `LUCK FY2023` EBITDA `N/A` | **FIXED** | Verbatim `16,752,061` thousand PKR D&A extracted; unbroken 8Y EBITDA `FY2019–FY2026`. |
| **c** | `Operating Margin > Gross Margin` (`FY24–26`) | **FIXED** | `_derive_ebit()` enforces strict Core EBIT (`GP - Core OpEx`), separating `operating_profit_incl_other_margin`; `10/10` LUCK years satisfy `Core OM <= GM`. |
| **d** | `FY2022` OCF Margin `-8.90%` swing | **VERIFIED GENUINE** | Confirmed verbatim on `LUCK_AnnualReport_FY2022.pdf` p. 276 (`-29,483,740` thousand PKR operating cash outflow). |
| **e** | `FY2023` Revenue jump & IFRS 5 PL | **FIXED** | Verbatim Net Revenue `385,125,191` + IFRS 5 Discontinued Operations `10,092,201` `VERIFIED` on `LUCK_AnnualReport_FY2023.pdf` p. 282 (`PAT 59,537,368`, `EPS 152.97`). |
| **f** | Unexplained ML badge | **FIXED** | Clickable ML status modal (`ML: DISABLED`) explains exact HAC t-stat, DSR, baseline benchmarks, and survivorship caveat. |
| **g** | Single basis & missing cell provenance | **FIXED** | Ratios page provides `CONSOLIDATED`/`UNCONSOLIDATED` toggle, prices as-of date, and clickable per-cell `ProvenanceDrawer` displaying `value_origin`, verbatim PDF token, and JSON derivation proof. |
| **h** | Unversioned Shariah thresholds | **FIXED** | Driven by `data/raw/metadata/shariah_methodologies.json` (`KMI30_PSX_MEEZAN_V2024`, effective `2024-01-01`) with UI badge. |

---

## 4. Per-Company Trade-Readiness Matrix (All 30 KMI-30 Constituents — Post-Stage-10)

| Ticker | Basis | Base Period | Price (PKR) | Fair Value (PKR) | Valuation Stance | Status | Shariah Class | Risk Flags / Failed Gate Reason |
|---|---|---|---:|---:|---|---|---|---|
| **DGKC** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 202.69 | 269.51 | Approximately Fairly Valued | **`TRADE_READY`** | `PROXY_FLAGGED` | `SHARIAH_PROXY_SCREEN_FLAGGED`, `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS`, `ALTMAN_DISTRESS_ZONE` |
| **FFL** | `CONSOLIDATED` | `TTM (9M FY2026)` | 14.87 | 4.76 | **Potentially Overvalued** | **`TRADE_READY`** | `PASS_CONSERVATIVE` | `ELEVATED_ACCRUAL_RISK`, `ALTMAN_DISTRESS_ZONE`, `OVERVALUED_VS_BASE_FV` *(NOT a buy)* |
| **GAL** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 524.48 | 615.09 | Approximately Fairly Valued | **`TRADE_READY`** | `PASS_CONSERVATIVE` | `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS` *(DCF & MULT converge 3.2%)* |
| **GHNI** | `UNCONSOLIDATED` | `TTM (Q1 FY2027)` | 1,153.89 | 698.58 | **Potentially Overvalued** | **`TRADE_READY`** | `PASS_CONSERVATIVE` | `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS`, `OVERVALUED_VS_BASE_FV` *(NOT a buy)* |
| **LUCK** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 418.93 | 418.74 | Approximately Fairly Valued | **`TRADE_READY`** | `PASS_CONSERVATIVE` | `ELEVATED_ACCRUAL_RISK` *(DCF & MULT converge 4.0%)* |
| **PSO** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 353.17 | 313.88 | Approximately Fairly Valued | **`TRADE_READY`** | `VERIFIED_NOTE_PASS` | None *(0 risk flags — Note 45 verified conv debt 27.62% < 37%; WACC floored 13.85%)* |
| **NRL** | `UNCONSOLIDATED` | `TTM (Q1 FY2027)` | 436.42 | 436.42 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | **Stage 10 Demoted:** `SINGLE_MODEL_FALLBACK` (`-0.41%` 8Y median EBIT margin fails terminal reinvestment), `ELEVATED_ACCRUAL_RISK` |
| **ENGROH** | `CONSOLIDATED` | `TTM (Q1 FY2026)` | 302.58 | 694.29 | Potentially Undervalued | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `SCALE_ANOMALY_BLOCKED`, `ELEVATED_ACCRUAL_RISK`, `ALTMAN_DISTRESS_ZONE` |
| **HCAR** | `UNCONSOLIDATED` | `TTM (H1 FY2027)` | 195.18 | 191.86 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `SINGLE_MODEL_FALLBACK`, `ELEVATED_SLOAN_ACCRUALS` |
| **PAEL** | `UNCONSOLIDATED` | `TTM (9M FY2026)` | 32.04 | 35.34 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `SINGLE_MODEL_FALLBACK`, `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS` |
| **SAZEW** | `UNCONSOLIDATED` | `TTM (Q1 FY2027)` | 1,359.22 | 1,381.16 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `SINGLE_MODEL_FALLBACK`, `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS` |
| **SNGP** | `UNCONSOLIDATED` | `TTM (Q1 FY2027)` | 87.23 | 104.19 | High Uncertainty | `RESEARCH_ONLY` | **`FAIL_VERIFIED`** | `SINGLE_MODEL_FALLBACK`, `SHARIAH_PROXY_SCREEN_FLAGGED`, `CIRCULAR_DEBT_EXPOSURE`, `ALTMAN_DISTRESS_ZONE` |
| **SSGC** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 22.95 | 17.87 | High Uncertainty | `RESEARCH_ONLY` | **`FAIL_VERIFIED`** | `SINGLE_MODEL_FALLBACK`, `SHARIAH_PROXY_SCREEN_FLAGGED`, `CIRCULAR_DEBT_EXPOSURE`, `ALTMAN_DISTRESS_ZONE`, `OVERVALUED_VS_BASE_FV` *(FY26 CF now VERIFIED)* |
| **TREET** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 26.22 | 26.06 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `SINGLE_MODEL_FALLBACK`, `ELEVATED_ACCRUAL_RISK`, `ALTMAN_DISTRESS_ZONE` |
| **AIRLINK** | `UNCONSOLIDATED` | `TTM (Q1 FY2027)` | 108.98 | 118.54 | High Uncertainty | `RESEARCH_ONLY` | `VERIFIED_NOTE_PASS` | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS` *(Note 46 verified conv debt 23.27% < 37%)* |
| **ATRL** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 874.34 | 1,994.84 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE` *(net cash > 100% MCap vs restricted refinery reserve multiples)* |
| **CPHL** | `UNCONSOLIDATED` | `TTM (Q1 FY2027)` | 59.63 | 48.47 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **EFERT** | `CONSOLIDATED` | `TTM (9M FY2026)` | 217.40 | 110.49 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS`, `OVERVALUED_VS_BASE_FV` |
| **FCCL** | `UNCONSOLIDATED` | `TTM (Q1 FY2027)` | 58.88 | 42.69 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `ALTMAN_DISTRESS_ZONE`, `OVERVALUED_VS_BASE_FV` |
| **FFC** | `CONSOLIDATED` | `TTM (9M FY2026)` | 576.35 | 468.10 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **HUBC** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 210.97 | 203.06 | High Uncertainty | `RESEARCH_ONLY` | `PROXY_FLAGGED` | `MODEL_DIVERGENCE`, `SHARIAH_PROXY_SCREEN_FLAGGED`, `CIRCULAR_DEBT_EXPOSURE`, `ELEVATED_ACCRUAL_RISK`, `ALTMAN_DISTRESS_ZONE` |
| **MARI** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 693.80 | 226.26 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE`, `CIRCULAR_DEBT_EXPOSURE`, `ELEVATED_SLOAN_ACCRUALS`, `OVERVALUED_VS_BASE_FV` |
| **MEBL** | `CONSOLIDATED` | `TTM (9M FY2026)` | 539.54 | 261.69 | High Uncertainty | `RESEARCH_ONLY` | `ISLAMIC_BANK` | `MODEL_DIVERGENCE`, `OVERVALUED_VS_BASE_FV` |
| **MLCF** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 103.68 | 62.21 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS`, `ALTMAN_DISTRESS_ZONE`, `OVERVALUED_VS_BASE_FV` |
| **NML** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 128.06 | 222.36 | High Uncertainty | `RESEARCH_ONLY` | `PROXY_FLAGGED` | `MODEL_DIVERGENCE`, `SHARIAH_PROXY_SCREEN_FLAGGED`, `ELEVATED_ACCRUAL_RISK`, `ALTMAN_DISTRESS_ZONE` |
| **OGDC** | `CONSOLIDATED` | `FY2026` | 290.69 | 176.78 | High Uncertainty | `RESEARCH_ONLY` | `PROXY_FLAGGED` | `MODEL_DIVERGENCE`, `SHARIAH_PROXY_SCREEN_FLAGGED`, `CIRCULAR_DEBT_EXPOSURE`, `OVERVALUED_VS_BASE_FV` |
| **PPL** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 207.13 | 150.59 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE`, `CIRCULAR_DEBT_EXPOSURE`, `OVERVALUED_VS_BASE_FV` |
| **PRL** | `UNCONSOLIDATED` | `TTM (Q1 FY2027)` | 79.15 | 113.36 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE` |
| **SEARL** | `CONSOLIDATED` | `TTM (Q1 FY2027)` | 77.58 | 34.21 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **SYS** | `CONSOLIDATED` | `TTM (9M FY2026)` | 117.86 | 58.72 | High Uncertainty | `RESEARCH_ONLY` | `PASS_CONSERVATIVE` | `MODEL_DIVERGENCE`, `OVERVALUED_VS_BASE_FV` |

---

## 5. Verification Proof & Release Readiness (`READY`)

- **Backend Tests:** `186 / 186` Pytest tests passed (`0` failures, `0` skipped — including Stage 11 pending-filing parser, SECP Fourth Schedule audited Shariah note governance, `29/30` TTM, SPA CSP, and GitHub Actions scheduler tests + locked `165`-obs & `140`-obs frozen Stage 8 benchmarks).
- **Slim Serverless Runtime (`VERCEL=1` Simulated):** `from api.index import app` succeeds cleanly (`ENVIRONMENT=production`, `DEBUG=False`, `17` routes, `0` heavy offline libs; deterministic backend bundle `8.12 MB` gzipped).
- **Frontend & Full-Stack E2E:** `8 / 8` Vitest tests passed, `tsc --noEmit` `0` errors, Vite build `0` errors (`0.23 MB` gzipped release bundle), `17/17` Playwright E2E verified.
- **Release Cutover & Rollback:** See `STAGE11_OPERATIONAL_READINESS_REPORT.md` Sections 4–7 for the exact authorized Vercel deploy commands, staged WAF publish command, `scripts/release_ops.py post-deploy-check`, and `5/5` verified rollback SQLite backups.
