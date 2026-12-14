# STAGE 9: TRADING DECISION READINESS & PRODUCTION AUDIT REPORT

**Audit Date:** 2026-12-14 (PKT / UTC+5)  
**Platform:** PSX KMI-30 Fundamental Intelligence & Equity Valuation Platform (`C:\FYP2`)  
**Deployment Action:** **NONE** *(Production deployment explicitly prohibited in Stage 9; local workspace & DB audited only)*  
**Pre-Stage-9 DB Backup:** `data/backups/psx_kmi30_pre_stage9_audit_20261214_040433.db` (`SHA-256: 09013445d933614945ea4c1eb81977f82322c8ac0e63675dd3ed351d5019e2c0`)  
**Post-Stage-9 Active DB:** `data/psx_kmi30.db` (`37,904,384` bytes / `36.15 MB`, `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = 0`)  
**Exact Post-Stage-9 DB SHA-256:** `9c81a8dc344010f44ee26b3dc5272e07377202e9104f3c2136f1ddda50d307cd`

---

## 1. Executive Audit Verdict

| Audit Dimension | Status | Reproducible Evidence |
|---|---|---|
| **Protected Stage 8 Benchmarks** | **PASS (UNTOUCHED)** | `independent_frozen_blind_benchmark.json` (`0c4c421e...`, 165 obs) & `independent_frozen_ocr_extended_benchmark.json` (`a56540a3...`, 140 obs) SHA-256 hashes verified identical. |
| **Market Data & Split Continuity** | **PASS (REPAIRED)** | `2,521` `adjusted_close_pkr` rows repaired across `LUCK` (5:1), `MARI` (9:1), and `SYS` (2.5:1 / 2.0:1) plus Yahoo `.KA` glitch pockets; **`0`** `\|daily_return\| > 20%` jumps remain across `39,198` observations (`30/30` stocks, `2021-11-02` to `2026-12-11`). |
| **Financial & Forensic Correctness** | **PASS (REPAIRED)** | **`0`** `FundamentalMetric` rows sourced from `REJECTED` statements; **`0`** `Core OM > GM` violations across all 30 stocks; `MEBL` bank margins unlocked via `total_bank_income`; `SEARL FY2019` `1,948.8%` scale-clash dividend yield eliminated; `0.0` percentile floor preserved in `factor_scores`. |
| **Valuation & Cost-of-Capital Rigor** | **PASS (REPAIRED)** | Pakistan Sovereign WACC Floor (`Rf + 1.0% = 13.85%`) enforced (`0` composite runs `< 12.85%`); single-year tax credit spikes normalized (`MARI 4.6% -> 29.97%`, `OGDC 6.5% -> 34.02%`); single-model fallbacks forced to `LOW` confidence / `High Uncertainty`; Beneish M-Score decoupled from valuation classification into explicit risk flags. |
| **Trade-Readiness Gate Integrity** | **PASS (HARDENED)** | **`3/30 TRADE_READY`** (`DGKC`, `FFL`, `NRL`), **`27/30 RESEARCH_ONLY`**, **`0/30 INSUFFICIENT_VERIFIED_DATA`**. Eliminated `3` false-positive `TRADE_READY` stocks (`PAEL`, `SSGC`, `TREET` were single-model fallbacks; `SSGC` also lacked `VERIFIED` `FY2026 CF`). Explicitly separates `TRADE_READY` (data/model/liquidity verified) from `BUY` (`FFL` is `TRADE_READY` + `Potentially Overvalued`). |
| **Frontend / Backend Consistency** | **PASS (`0` MISMATCHES)** | All 30 stocks verified across `/universe`, `/screener`, `/companies/{t}`, `/valuation/{t}`, `/ratios/{t}`, `/financials/{t}`, and `/compare`: **`0`** basis, status, or fair-value discrepancies. Fixed `/compare` `None` margins, `185%` ratio formatting bug, misleading `classificationLabel`, and stale `Rf = 15.5%` UI default. |
| **ML Promotion Gate Honesty** | **PASS (`DISABLED`)** | All 4 models (`XGBRegressor`, `RandomForest`, `ElasticNet`, `RidgeRegressor`) remain strictly **`DISABLED`** across 12 purged OOS folds (`n = 510`, `37.5 bps` PSX cost) — simple baselines win (`Quality_Value_Composite` Net Sharpe `1.6988` vs best ML `XGBRegressor` `1.4868`, all Mean ICs negative). |
| **Security & API Performance** | **PASS** | 6 HTTP security & cache headers enforced; CORS restricted; SQLi/path-traversal return `404`; `0` secrets in repo/bundle; 16 core endpoints `200 OK` in `5.4ms–313.2ms`. |
| **Regression & Build Gate** | **PASS (`100%` GREEN)** | Backend **`178/178` Pytest passed** (`0` failed, `0` skipped); slim serverless import (`17` routes, `0` heavy libs); Frontend **`7/7` Vitest passed**, `tsc --noEmit` **`0` errors**, Vite build **`0` errors**. |

> **Core Decision-Support Principle:** `TRADE_READY` certifies **verified primary-source financial statements, accounting identity closure, fresh market pricing, multi-model valuation convergence ($\le 50\%$ spread), sufficient PSX liquidity, and determinable Shariah screening** — it is **NOT** a `BUY` recommendation. For example, `FFL` passes all 6 verification gates (`TRADE_READY`) while trading **68.0% above** its converged intrinsic value (`Potentially Overvalued`).

---

## 2. Confirmed Defects Discovered & Fixed (Before vs. After Evidence)

### 2.1 Market-Price Split/Bonus Discontinuities (`backend/app/services/market_data.py`)
Yahoo Finance `.KA` historical feeds contained unadjusted split/bonus price cliffs and 3-day pre-split glitch pockets that severely distorted `beta`, `annualized_volatility`, `52-week high/low`, `12M momentum`, and ML forward return targets:

| Ticker | Corporate Action / Glitch Detected | Rows Repaired (`adjusted_close_pkr`) | Post-Repair Continuity | Post-Repair Metrics |
|---|---|---:|---|---|
| **`LUCK`** | 5:1 stock split (`2025-04-10`) + 3-day glitch pocket (`2025-02-26..28`) | `879` | `0` jumps `> 20%` | `beta = 0.9964`, `vol = 38.58%`, `52W = [338.72, 506.43]`, `12M = -15.01%` |
| **`MARI`** | 9:1 bonus/split (`2024-09-05`) | `731` | `0` jumps `> 20%` | `beta = 0.8448`, `vol = 25.83%`, `52W = [530.19, 737.28]`, `12M = +2.29%` |
| **`SYS`** | 2.5:1 (`2025-05-27`) & 2.0:1 (`2025-05-19`) splits + 3-day pocket (`2025-04-09..11`) | `911` | `0` jumps `> 20%` | `beta = 0.8618`, `vol = 34.74%`, `52W = [105.32, 169.04]`, `12M = -28.74%` |
| **All 30 Stocks** | Deterministic idempotent repair (`repair_split_adjusted_series()`; raw `close_price_pkr` untouched) | **`2,521` total** (`0` on repeat run) | **`0` jumps `> 20%` across `39,198` rows** | `52W high/low` computed on split-adjusted series scaled to current close |

### 2.2 Fundamental Ratio & Accounting Hygiene (`backend/app/services/fundamentals.py`)
1. **`REJECTED` Statements Leaking into Ratios:** `_build_facts_by_year_and_basis()` previously loaded `REJECTED` statements when no verified statement existed, causing extreme outliers such as `AIRLINK FY2021` Gross Margin `-11,319%`. **Fix:** Hard-blocked `REJECTED` statements (`0` `FundamentalMetric` rows now reference `REJECTED` statements; `AIRLINK FY2021` Gross Margin is cleanly `None`).
2. **Cross-Statement Scale Clash (`SEARL FY2019` `1,948.8%` Dividend Yield):** Consolidated `CF` carried a mismatched `reporting_scale` vs `BS`/`PL`, inflating DPS by 1,000x. **Fix:** Blocked `CF` statements whose `reporting_scale` clashes with `BS`/`PL` (`SEARL FY2019` CONSOLIDATED `dividend_yield = None`; UNCONSOLIDATED `= 1.92%`).
3. **Core Operating Margin Exceeding Gross Margin (`ATRL FY2017–2018`):** When `gross_profit` was omitted on the face of PL, `_derive_ebit()` fell back to an EBIT line containing `other_operating_income` / `share_of_profit_associates`. **Fix:** Derived `gross_profit = revenue - abs(cost_of_sales)` and stripped embedded non-operating income when `ebit > gp` (**`0`** `OM > GM` violations remain across all 30 stocks).
4. **Commercial Bank Ratios (`MEBL`):** `MEBL` uses `total_bank_income` rather than industrial `revenue`, leaving bank profitability/growth metrics empty. **Fix:** Added `"total_bank_income"` fallback for bank income denominator — `MEBL FY2025` now cleanly computes `Net Spread / Mark-up Margin = 86.86%`, `Net Profit Margin = 31.21%`, `ROA = 2.08%`, `ROE = 33.49%`, `ADR = 49.69%`, and `OCF Margin = 304.37%` while keeping industrial-only metrics (`Gross Margin`, `EBITDA`, `ROIC`) cleanly `None`.

### 2.3 Valuation & Cost-of-Capital Rigor (`backend/app/services/valuation.py`)
1. **Sub-Sovereign WACC Defect:** Levered companies with low effective after-tax debt costs produced WACC below Pakistan's `12.85%` 10Y PIB sovereign yield (`PSO 10.73%`, `SNGP 9.50%`, `SSGC 12.79%`). **Fix:** Enforced Pakistan Sovereign WACC Floor `Rf + 1.0% = 13.85%` (and `>= Rf = 12.85%` in BEAR/BULL sensitivity runs). Verified **`0`** composite valuations below `12.85%` (`PSO` Base FV calibrated `432.01 -> 261.86 PKR`).
2. **Transient Tax-Credit Distortion in DCF:** Single-year deferred-tax credits (`MARI 4.6%`, `OGDC 6.5%`) were projected across the 5-year DCF horizon. **Fix:** Added `compute_normalized_effective_tax_rate()` to normalize single-year effective tax `< 15%` to the trailing 3–5Y verified median when that median is `>= 25%` (`MARI: 4.6% -> 29.97%`, FV `285.26 -> 226.26 PKR`; `OGDC: 6.5% -> 34.02%`, FV `214.80 -> 176.78 PKR`) while preserving genuine low-tax regimes (`HUBC 19.92%`, `SYS 11.31%`).
3. **Single-Model Fallbacks & Beneish Misclassification:** Stocks with only 1 valid model (`PAEL`, `SSGC`, `TREET` — `RELATIVE_MULTIPLES` only) previously received `HIGH` confidence (0% spread across 1 model), while converged multi-model stocks (`DGKC`, `FFL`, `NRL`) were forced into `"High Uncertainty"` by Beneish M-Score rather than valuation dispersion. **Fix:** Single-model fallbacks now strictly receive `val_confidence = "LOW"` and `classification = "High Uncertainty"`; Beneish M-Score is surfaced as `ELEVATED_ACCRUAL_RISK` in risk flags without corrupting converged valuation stances (`DGKC -> Potentially Undervalued`, `FFL -> Potentially Overvalued`, `NRL -> Approximately Fairly Valued`); forensic lookups strictly filter by `(basis, latest_yr)`.

### 2.4 Trade-Readiness Gate Hardening (`backend/app/core.py`)
Auditing the prior `6/30` `TRADE_READY` classifications revealed **3 false positives** (`PAEL`, `SSGC`, `TREET`):
- **`PAEL` & `TREET`:** Relied solely on `1` valuation model (`RELATIVE_MULTIPLES`), creating artificial 0% dispersion. **Fix:** Gate 4 now explicitly rejects `< 2` independent models (`SINGLE_MODEL_FALLBACK`).
- **`SSGC`:** Both single-model fallback AND missing `VERIFIED` `FY2026` Cash Flow statement (`REVIEW_REQUIRED`). **Fix:** Gate 2 now verifies latest-FY `BS`, `PL`, and `CF` are all `VERIFIED` (`INCOMPLETE_VERIFIED_STATEMENTS`) and handles both `int` and `list` `scale_anomalies_blocked` (`ENGROH` cleanly flagged `SCALE_ANOMALY_BLOCKED`).
- **Additional Hardening:** Missing `free_float_pct` fails liquidity Gate 5 (`LOW_FREE_FLOAT`); `SHARIAH_PROXY_SCREEN_FLAGGED`, `ELEVATED_ACCRUAL_RISK`, and `OVERVALUED_VS_BASE_FV` are explicitly surfaced alongside `readiness_note` (`TRADE_READY != BUY`); `_load_risk_stocks()` is mtime-aware to prevent stale risk cache reads.

### 2.5 Quant Scorer, Sector Intelligence, API & Frontend Fixes
- **`quant_research.py`:** Fixed `net_profit_margin` -> `net_margin` and `gross_profit_margin` -> `gross_margin` across quant scorer, sector medians, and research memos (eliminating `"net margin stands at Not available"` on every company overview); fixed `value_score[t] or 50.0` sentinel bug so legitimate `0.0` percentile scores are preserved (`MIN(value_score) == 0.0`); added `ev_ebitda` & `margin_of_safety` sector medians; filtered `years_covered` to audited annual statements (fixing interim `2027` leakage in `LUCK` annual history); aligned metrics strictly to preferred valuation basis.
- **`api/fundamentals_and_valuation.py` & `api/market_and_research.py`:** Fixed `/api/v1/compare` returning `None` for all `gross_margin` & `net_margin` values; aligned default `basis` across `/ratios`, `/financials`, `/screener`, `/compare`, and `/valuation` (**`0`** cross-endpoint mismatches across all 30 companies); fixed bank `expected_methods` on `/universe`; added `trade_readiness` filter to `/screener`, `trade_readiness_summary` + live `ml_promotion_status` to `/universe/dashboard`, and sovereign WACC floor + cyclical anchors to `POST /valuation/{t}/simulate`.
- **`main.py`:** Added HTTP security & cache headers middleware (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, `Strict-Transport-Security`, `Cache-Control: no-store` on `/health` & POST / `public, max-age=60` on GET).
- **Frontend (`client.ts`, `ui.tsx`, 4 Page Modules):** Fixed `formatFundamentalValue()` so non-percentage multiples/ratios (`current_ratio`, `debt_to_equity`, `cfo_to_net_income`) display as `1.85x` instead of `185.00%`; replaced misleading hardcoded `'Screening Candidates (Valuation Methods Disagree)'` label; added `TradeReadinessBadge` + 6-gate `ReadinessGateChecklist`; added click-to-expand **8-Pillar Factor Attribution & Gate Notes** in Screener and Company Overview; added **Split/Div Adjusted vs. Raw Close** toggle on Price Chart; added transparent **Cost-of-Capital, ICAP Tax & 8Y Cyclical Margin Fade Assumptions** panel on Valuation page; updated interactive DCF simulator `Rf` default (`15.5% -> 12.85%`); updated ML Lab (`37.5 bps`, `DISABLED` gate, HAC t-stat, DSR, 4 baselines) & Methodology docs (`40%/30%/15%` circular-debt haircuts, `13.85%` WACC floor); added `isError` error banners across pages.

---

## 3. Complete 30-Company Trade-Readiness, Valuation & Ranking Matrix

*Verified live from FastAPI `TestClient` against `data/psx_kmi30.db` (`SHA-256: 9c81a8dc...`, prices as of `2026-12-11`, `0` cross-endpoint mismatches):*

| Ticker | Sector | Quant Rank (Score) | Base Period | Basis | Price (PKR) | Base FV (PKR) | Upside | WACC | Valid Models (`n`) | Conf | Readiness | Valuation Stance | Gate Failure / Risk Flags |
|---|---|---:|---|---|---:|---:|---:|---:|---|---|---|---|---|
| **DGKC** | Cement | `#16 (49.9)` | `TTM (Q1 FY2027)` | `CONS` | `202.69` | `272.81` | `+34.6%` | `21.96%` | `DCF, MULT (2)` | `HIGH` | **`TRADE_READY`** | **Potentially Undervalued** | All 6 gates PASS · Flags: `SHARIAH_PROXY_SCREEN_FLAGGED`, `ELEVATED_ACCRUAL_RISK` |
| **FFL** | Food & P. Care | `#23 (43.7)` | `TTM (9M FY2026)` | `CONS` | `14.87` | `4.76` | `-68.0%` | `23.27%` | `DCF, MULT (2)` | `HIGH` | **`TRADE_READY`** | **Potentially Overvalued** | All 6 gates PASS *(NOT a buy)* · Flags: `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **NRL** | Refinery | `#4 (67.4)` | `TTM (Q1 FY2027)` | `UNCO` | `436.42` | `581.26` | `+33.2%` | `22.53%` | `DCF, MULT (2)` | `HIGH` | **`TRADE_READY`** | **Approximately Fairly Valued** | All 6 gates PASS · Flags: `ELEVATED_ACCRUAL_RISK` |
| **PAEL** | Engineering | `#26 (37.5)` | `TTM (9M FY2026)` | `UNCO` | `32.04` | `35.34` | `+10.3%` | `17.82%` | `MULT (1)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | **Demoted:** `SINGLE_MODEL_FALLBACK`, `ELEVATED_ACCRUAL_RISK` |
| **SSGC** | OMC / Gas Util | `#30 (21.3)` | `TTM (Q1 FY2027)` | `CONS` | `22.95` | `17.87` | `-22.1%` | `13.85%*` | `MULT (1)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | **Demoted:** `INCOMPLETE_VERIFIED_STATEMENTS` (`FY26 CF`), `SINGLE_MODEL_FALLBACK`, `SHARIAH_PROXY`, `CIRCULAR_DEBT` |
| **TREET** | Miscellaneous | `#20 (44.5)` | `TTM (Q1 FY2027)` | `CONS` | `26.22` | `26.06` | `-0.6%` | `17.54%` | `MULT (1)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | **Demoted:** `SINGLE_MODEL_FALLBACK`, `ELEVATED_ACCRUAL_RISK` |
| **ENGROH** | Fertilizer | `#1 (70.3)` | `TTM (Q1 FY2026)` | `CONS` | `302.58` | `598.95` | `+98.0%` | `22.66%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `SCALE_ANOMALY_BLOCKED`, `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK` |
| **ATRL** | Refinery | `#2 (68.9)` | `TTM (Q1 FY2027)` | `CONS` | `874.34` | `1,750.85` | `+100.2%` | `22.95%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE` |
| **PRL** | Refinery | `#3 (68.7)` | `TTM (Q1 FY2027)` | `UNCO` | `79.15` | `113.36` | `+43.2%` | `21.24%` | `DCF, MULT (2)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE` |
| **GAL** | Auto Assembler | `#5 (65.0)` | `TTM (Q1 FY2027)` | `CONS` | `524.48` | `536.03` | `+2.2%` | `23.64%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK` |
| **GHNI** | Auto Assembler | `#6 (64.8)` | `TTM (Q1 FY2027)` | `UNCO` | `1,153.89` | `606.03` | `-47.5%` | `23.64%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **OGDC** | E&P | `#7 (62.3)` | `FY2026` | `CONS` | `290.69` | `176.78` | `-39.2%` | `22.74%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `SHARIAH_PROXY`, `CIRCULAR_DEBT`, `OVERVALUED` *(tax norm `34.02%`)* |
| **FFC** | Fertilizer | `#8 (56.9)` | `TTM (9M FY2026)` | `CONS` | `576.35` | `468.10` | `-18.8%` | `20.40%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **SAZEW** | Auto Assembler | `#9 (56.3)` | `TTM (Q1 FY2027)` | `UNCO` | `1,359.22` | `1,068.47` | `-21.4%` | `21.93%` | `MULT, DDM (2)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **MEBL** | Commercial Bank | `#10 (55.8)` | `TTM (9M FY2026)` | `CONS` | `539.54` | `261.69` | `-51.5%` | `N/A (Bank)` | `RIM, JPB, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `OVERVALUED_VS_BASE_FV` |
| **LUCK** | Cement | `#11 (55.2)` | `TTM (Q1 FY2027)` | `CONS` | `418.93` | `360.06` | `-14.1%` | `23.33%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK` |
| **FCCL** | Cement | `#12 (53.6)` | `FY2026` | `UNCO` | `58.88` | `33.17` | `-43.7%` | `21.56%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **SYS** | Tech & Comm | `#13 (53.6)` | `TTM (9M FY2026)` | `CONS` | `117.86` | `48.93` | `-58.5%` | `22.04%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `OVERVALUED_VS_BASE_FV` |
| **HUBC** | Power | `#14 (52.5)` | `TTM (Q1 FY2027)` | `CONS` | `210.97` | `203.06` | `-3.8%` | `20.20%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `SHARIAH_PROXY`, `CIRCULAR_DEBT`, `ELEVATED_ACCRUAL_RISK` |
| **PPL** | E&P | `#15 (52.4)` | `TTM (Q1 FY2027)` | `CONS` | `207.13` | `150.59` | `-27.3%` | `23.62%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `SHARIAH_PROXY`, `CIRCULAR_DEBT`, `OVERVALUED` |
| **MARI** | E&P | `#17 (48.1)` | `TTM (Q1 FY2027)` | `CONS` | `693.80` | `226.26` | `-67.4%` | `22.29%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `CIRCULAR_DEBT`, `OVERVALUED` *(tax norm `29.97%`)* |
| **SNGP** | OMC / Gas Util | `#18 (44.9)` | `TTM (Q1 FY2027)` | `UNCO` | `87.23` | `78.19` | `-10.4%` | `13.85%*` | `MULT, DDM (2)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `SHARIAH_PROXY`, `CIRCULAR_DEBT` |
| **NML** | Textile Comp. | `#19 (44.7)` | `TTM (Q1 FY2027)` | `CONS` | `128.06` | `190.52` | `+48.8%` | `13.85%*` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `SHARIAH_PROXY`, `ELEVATED_ACCRUAL_RISK` |
| **MLCF** | Cement | `#21 (44.0)` | `TTM (Q1 FY2027)` | `CONS` | `103.68` | `62.21` | `-40.0%` | `17.49%` | `DCF, MULT (2)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **EFERT** | Fertilizer | `#22 (44.0)` | `TTM (9M FY2026)` | `CONS` | `217.40` | `110.49` | `-49.2%` | `21.11%` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **HCAR** | Auto Assembler | `#24 (43.5)` | `TTM (H1 FY2027)` | `UNCO` | `195.18` | `149.59` | `-23.4%` | `22.74%` | `MULT, DDM (2)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `OVERVALUED_VS_BASE_FV` |
| **PSO** | OMC | `#25 (42.3)` | `TTM (Q1 FY2027)` | `CONS` | `353.17` | `261.86` | `-25.9%` | `13.85%*` | `DCF, MULT, DDM (3)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `SHARIAH_PROXY`, `OVERVALUED_VS_BASE_FV` |
| **AIRLINK** | Tech & Comm | `#27 (35.5)` | `FY2026` | `UNCO` | `108.98` | `110.51` | `+1.4%` | `18.18%` | `MULT, DDM (2)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `SHARIAH_PROXY`, `ELEVATED_ACCRUAL_RISK` |
| **SEARL** | Pharma | `#28 (29.3)` | `TTM (Q1 FY2027)` | `CONS` | `77.58` | `34.21` | `-55.9%` | `21.50%` | `DCF, MULT (2)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |
| **CPHL** | Pharma | `#29 (28.1)` | `TTM (Q1 FY2027)` | `UNCO` | `59.63` | `48.47` | `-18.7%` | `20.78%` | `MULT, DDM (2)` | `LOW` | `RESEARCH_ONLY` | High Uncertainty | `MODEL_DIVERGENCE`, `ELEVATED_ACCRUAL_RISK`, `OVERVALUED_VS_BASE_FV` |

*\*Indicates Pakistan Sovereign WACC Floor (`Rf + 1.0% = 13.85%`) applied.*

---

## 4. Machine Learning Validation & Portfolio Risk Layer (Post-Split Repair)

- **Overall ML Promotion Status:** **`DISABLED`** (`any_model_beats_baseline = False`, `n = 510`, `12` purged OOS folds, `95d` purge + `45d` embargo, `2d` publication lag, `37.5 bps` PSX cost).
- **Mandatory Baselines (OOS Net Annualized Sharpe):** `Quality_Value_Composite` **`1.6988`** | `Earnings_Yield` **`1.6943`** | `Momentum_12M` **`1.6331`** | `Equal_Weight_KMI30` **`1.5749`**.
- **ML Models (All Strictly `DISABLED`):**
  - `XGBRegressor`: Mean IC `-0.0798`, IC IR `-0.4221`, HAC t `-1.9591`, Sub-Period `[-0.0808, -0.0789]`, Hit `48.33%`, Spread `-17.25%`, RMSE `0.2655`, Net Sharpe `1.4868`, DSR `0.8946` -> **`DISABLED`**
  - `RandomForest`: Mean IC `-0.0965`, IC IR `-0.6193`, HAC t `-2.0566`, Sub-Period `[-0.0649, -0.1281]`, Hit `47.78%`, Spread `-2.33%`, RMSE `0.2629`, Net Sharpe `1.4641`, DSR `0.8891` -> **`DISABLED`**
  - `ElasticNet`: Mean IC `-0.1107`, IC IR `-0.5321`, HAC t `-1.8041`, Sub-Period `[-0.0623, -0.1590]`, Hit `45.00%`, Spread `-3.01%`, RMSE `0.2616`, Net Sharpe `1.4504`, DSR `0.8857` -> **`DISABLED`**
  - `RidgeRegressor`: Mean IC `-0.1626`, IC IR `-0.6680`, HAC t `-2.8909`, Sub-Period `[-0.1478, -0.1775]`, Hit `48.33%`, Spread `-10.19%`, RMSE `0.2814`, Net Sharpe `0.8947`, DSR `0.6596` -> **`DISABLED`**
- **Portfolio Risk Layer (`data/processed/risk_analytics.json`):** Ledoit-Wolf shrinkage (`alpha = 0.0469`), 10% stock / 25% sector caps — Annualized Volatility **`27.97%`**, Trailing 1Y Max Drawdown **`-27.94%`**, Daily 95% VaR **`-2.58%`**, Daily 95% CVaR **`-4.44%`**.

---

## 5. Security, API Performance & Slim Runtime Audit

### 5.1 API Latency Benchmark (FastAPI In-Process `TestClient`, 16 Core Endpoints)

| Endpoint | HTTP | Latency | Endpoint | HTTP | Latency |
|---|---:|---:|---|---:|---:|
| `/api/v1/market/macro` | `200` | `5.4 ms` | `/api/v1/ratios/LUCK` | `200` | `35.4 ms` |
| `/api/v1/sectors` | `200` | `6.3 ms` | `/api/v1/compare?tickers=6` | `200` | `62.8 ms` |
| `/api/v1/ml/experiments` | `200` | `10.1 ms` | `/api/v1/universe/dashboard` | `200` | `99.8 ms` |
| `/api/v1/system/status` | `200` | `11.4 ms` | `/api/v1/universe` | `200` | `108.7 ms` |
| `/api/v1/valuation/LUCK` | `200` | `12.6 ms` | `/api/v1/quality` | `200` | `141.2 ms` |
| `/api/v1/market/LUCK` | `200` | `20.4 ms` | `/api/v1/screener` | `200` | `228.9 ms` |
| `/api/v1/companies/LUCK` | `200` | `22.3 ms` | `/api/v1/health` *(SHA-256 + quick_check)* | `200` | `313.2 ms` |
| `/api/v1/shariah` | `200` | `23.7 ms` | `/api/v1/financials/LUCK` | `200` | `35.0 ms` |

### 5.2 Security & Serverless Controls Verified
- **HTTP Headers Active:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`, `Strict-Transport-Security: max-age=31536000; includeSubDomains`, `Cache-Control: no-store` (`/health` & `POST`) / `public, max-age=60` (`GET`).
- **Input Validation & CORS:** SQLi (`LUCK' OR 1=1--`) and path-traversal (`../../etc/passwd`) probes cleanly return `404` via parameterized SQLAlchemy ORM queries; CORS allows `https://psx-kmi30.vercel.app` and rejects untrusted origins (`https://evil.example.com`).
- **Slim Runtime:** `from api.index import app` mounts `17` API routes with **`0`** heavy offline libraries loaded (`fitz`, `pytesseract`, `xgboost`, `sklearn`, `cv2`, `shap` all absent).
- **Secret Hygiene:** `0` API keys, tokens, or credentials committed in source code or `frontend/dist/`.

---

## 6. Automated Verification & Regression Test Proof

| Suite | Command Executed | Result |
|---|---|---|
| **Backend Pytest** | `py -m pytest -v backend/tests/` | **`178 passed, 0 failed, 0 skipped`** (`25.06s`, including 8 new Stage 9 regressions + both locked Stage 8 frozen benchmarks) |
| **Slim Serverless Import** | `py -c "from api.index import app; ..."` | **`SLIM_RUNTIME_OK`** (`17` routes, `HEAVY_LIBS_LOADED = []`) |
| **Frontend TypeScript** | `npx.cmd tsc --noEmit` | **`0` errors** |
| **Frontend Vitest** | `npx.cmd vitest run` | **`7 passed, 0 failed`** (`5` existing + `2` new Stage 9 tests) |
| **Frontend Production Build** | `npm.cmd run build` | **`0` errors** (`dist/assets/index-DsZbGEbs.js = 830.25 kB` / `234.01 kB` gzip) |
| **Database Integrity** | `PRAGMA integrity_check` & `foreign_key_check` | **`[('ok',)]`**, **`0` FK violations**, `36.15 MB` (`SHA-256: 9c81a8dc...`) |

---

## 7. Unresolved Risks & Deployment Blockers

1. **Live Vercel Drift (Intentional Stage 9 Hold):** Live production (`psx-kmi30-api.vercel.app` & `psx-kmi30.vercel.app`) still serves the pre-Stage-8/9 deployment because production deployment was explicitly prohibited in Stage 9. Once approved, both projects must be redeployed together with the new verified DB (`SHA-256: 9c81a8dc...`).
2. **High Model Divergence (`24/30` `RESEARCH_ONLY`):** Pakistan's elevated nominal cost of equity (`22–24%`) systematically depresses `DDM_TWO_STAGE` relative to `DCF_FCFF` and `RELATIVE_MULTIPLES` on low-payout compounders. Resolving these into `TRADE_READY` requires analyst review of payout/reinvestment assumptions rather than loosening the `>50%` convergence gate.
3. **Shariah Proxy Screen Flags (`9/30` Stocks):** Top-line `other_operating_income` and aggregate debt figures flag `9` official KMI-30 stocks (`AIRLINK`, `DGKC`, `HUBC`, `NML`, `OGDC`, `PPL`, `PSO`, `SNGP`, `SSGC`) because granular footnote splits (Islamic vs. conventional financing/interest income) are not yet machine-extracted; all `9` are transparently surfaced via `SHARIAH_PROXY_SCREEN_FLAGGED`.
4. **Remaining Statement Coverage Gaps:** `SSGC FY2026 CF` remains `REVIEW_REQUIRED` (blocking `SSGC` from `TRADE_READY`); `ENGROH` carries historical scale-anomaly rows blocked by the sanity gate (`SCALE_ANOMALY_BLOCKED`); `AIRLINK`, `FCCL`, and `OGDC` remain anchored on audited `FY2026` pending `Q1 FY2027` interim verification.
5. **ML Survivorship Bias & Sample Depth (`N = 30`):** All 4 ML models remain strictly `DISABLED` until historical delisted/recomposed KMI-30 constituents are ingested and out-of-sample models independently clear HAC `t > 2.0`, `DSR >= 0.95`, and net-of-cost baseline hurdles.
6. **Scheduled Live Feed Automation & Frontend Chunking:** Daily PSX Data Portal price ingestion & PUCARS announcement polling must be scheduled before live capital usage; optional future Vite route code-splitting can reduce the `830 kB` (`234 kB` gzip) JS chunk below `500 kB`.

---

## 8. Stage 9 Changed-Files Summary

- **Backend Core & Services:** `backend/app/main.py`, `backend/app/core.py`, `backend/app/services/market_data.py`, `backend/app/services/fundamentals.py`, `backend/app/services/valuation.py`, `backend/app/services/quant_research.py`, `backend/app/services/ml_pipeline.py`
- **Backend API Routers:** `backend/app/api/fundamentals_and_valuation.py`, `backend/app/api/market_and_research.py`
- **Frontend Modules:** `frontend/src/api/client.ts`, `frontend/src/components/ui.tsx`, `frontend/src/pages/MarketPages.tsx`, `frontend/src/pages/CompanyPages.tsx`, `frontend/src/pages/ValuationSectorPages.tsx`, `frontend/src/pages/ResearchSystemPages.tsx`
- **Tests:** `backend/tests/test_engines.py`, `backend/tests/test_integration_and_golden.py`, `frontend/src/__tests__/frontend.test.ts`
- **Data Artifacts & Documentation:** `data/psx_kmi30.db`, `data/processed/{valuation_summary,sector_intelligence,ml_experiment_results,risk_analytics}.json`, `STAGE9_PRODUCTION_AUDIT_REPORT.md`, `PROGRESS.md`, `TRADE_READINESS_REPORT.md`, `MODEL_VALIDATION_REPORT.md`
