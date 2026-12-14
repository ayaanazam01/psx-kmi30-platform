# STAGE 10: PRE-PRODUCTION VALIDATION & DEPLOYMENT READINESS REPORT

**Validation Date:** 2026-12-14 (PKT / UTC+5)  
**Platform:** PSX KMI-30 Fundamental Intelligence & Equity Valuation Platform (`C:\FYP2`)  
**Production Deployment Action:** **NONE** *(Production was NOT modified; awaiting explicit deployment authorization)*  
**Stage 9 Rollback Backup (Preserved):** `data/backups/psx_kmi30_pre_stage9_audit_20261214_040433.db` (`37,834,752` B)  
**Pre-Stage-10 Rollback Backup (Preserved):** `data/backups/psx_kmi30_pre_stage10_20261214_043940.db` (`37,904,384` B, `SHA-256: 9c81a8dc344010f44ee26b3dc5272e07377202e9104f3c2136f1ddda50d307cd`)  
**Final Post-Stage-10 Active DB:** `data/psx_kmi30.db` (`37,969,920` B / `36.21 MB`, `WAL checkpoint = (0,0,0)`, `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = 0`)  
**Final Active DB SHA-256:** `c3f1d958c848c9a1b9c10bea0677111bc803f41f2da2c2f574c90346c1156156`  
**Protected Stage 8 Frozen Benchmarks (Untouched):**
- `data/golden_set/independent_frozen_blind_benchmark.json`: `0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e` (**MATCH**)
- `data/golden_set/independent_frozen_ocr_extended_benchmark.json`: `a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107` (**MATCH**)

---

## FINAL DEPLOYMENT VERDICT: `CONDITIONALLY READY`

The platform satisfies all financial-integrity, accounting-provenance, corporate-action, macro-reproducibility, Shariah transparency, security hardening, live-sync monitoring, and automated regression/E2E gates locally (`184/184` Pytest, `8/8` Vitest, `tsc --noEmit` `0` errors, Vite build `0` errors, `17/17` headless Chromium Playwright E2E workflows with `0` console/page/API errors). It is rated **`CONDITIONALLY READY`** (rather than unconditionally `READY`) because four operational conditions must be executed at or immediately after release:

1. **Explicit Deployment Authorization:** Deploy both updated Vercel projects (`psx-kmi30-api` with `37.67 MB` slim bundle including DB `c3f1d958...`, and `psx-kmi30` frontend `0.81 MB` `dist/`) only after separate operator approval.
2. **External Daily Scheduler Binding:** Schedule `py scripts/run_pipeline.py --mode daily-sync` (e.g., via GitHub Actions cron after PSX 15:30 PKT close) and ingest the `3` newly detected `Q1 FY2027` PUCARS filings (`AIRLINK` docs `287305`/`287154`, `FCCL` doc `287026`) plus `SSGC FY2026 CF` once reconciled.
3. **Edge Rate-Limiting Complement:** Pair the new FastAPI in-memory sliding-window IP rate limiter (`120 GET/min`, `30 POST/min`) with Vercel Firewall / Edge rate-limit rules so multi-instance serverless cold starts share global burst protection under high public traffic.
4. **Footnote-Level Shariah Extraction (Ongoing Enhancement):** Six constituents (`AIRLINK`, `DGKC`, `HUBC`, `NML`, `OGDC`, `PSO`) remain honestly labeled `PROXY_FLAGGED_FOOTNOTE_REQUIRED` where face-of-statement aggregates conservatively upper-bound conventional vs. Islamic debt/income; footnote note-level extraction is needed before upgrading them from conservative proxy flags to verified passes.

---

## 1. Investigation of All 24 Valuation Model Disagreements (Zero Forced Convergence)

Auditing all `24/30` divergent stocks from Stage 9 uncovered **three structural modeling defects** alongside **genuinely divergent economic signals** across Pakistan's high-Ke (`21.6%–24.5%`) market. Fixing only the genuine defects — **without** tuning thresholds or forcing convergence — moved model status as follows:

### 1.1 Three Confirmed Root-Cause Modeling Fixes (`backend/app/services/valuation.py`)
1. **CFA/Damodaran DDM Suitability Gate (`compute_trailing_dps`):**
   - **Root Cause:** Previously, two-stage DDM (`g1` capped at `8%`, `g2 = 2.5%`, discounted at `22%–24%` nominal Pakistan `Ke`) ran on every company paying any dividend `>= 1%` yield, even growth reinvestors retaining `75%–95%` of earnings (`GAL 9.4%` payout, `GHNI 6.4%`, `LUCK 8.2%`, `PSO 10.6%`, `SAZEW 15.6%`, `ATRL 14.0%`, `FCCL 22.8%`, `NML 18.5%`, `ENGROH 14.2%`, `SNGP 17.5%`, `HCAR 25.4%`, `PRL 0%`). Because an 8%-capped DDM ignores retained earnings compounding, it mechanically valued high-reinvestment compounders at `20%–35%` of DCF/Multiples, creating artificial model divergence.
   - **Fix:** Enforced standard CFA/Damodaran DDM suitability criteria (`payout_ratio >= 30%` AND `trailing_yield >= 2.0%`). Low-payout reinvestors now cleanly exclude `DDM_TWO_STAGE` with reason `UNSUITABLE_LOW_PAYOUT_REINVESTOR` and an explicit UI explanation (`suitability_note`). All `9` genuine dividend payers (`payout >= 30%`: `AIRLINK`, `CPHL`, `EFERT`, `FFC`, `HUBC`, `MARI`, `MEBL`, `OGDC`, `PPL`) continue to run DDM unchanged.
2. **Sustaining Terminal Reinvestment Invariant (`compute_fcff_dcf` cyclical mode):**
   - **Root Cause:** In Stage 9, **`NRL`** had a **negative 8-year median EBIT margin (`-0.41%`)**, yet its cyclical DCF produced a positive `PKR 684.72` terminal value solely because historical `median D&A (1.29%) > median CapEx (0.61%)` created permanent negative reinvestment (perpetual asset liquidation!).
   - **Fix:** Terminal steady-state FCFF now enforces `median_ebit_margin > 0` and `c_term = max(median_capex_ratio, median_da_ratio)` (a going concern cannot liquidate PPE forever to manufacture positive terminal FCFF). As a result, **`NRL` `DCF_FCFF` is now honestly `INVALID (NON_POSITIVE_TERMINAL_FCFF)`**, and **`NRL` was demoted from `TRADE_READY` to `RESEARCH_ONLY (SINGLE_MODEL_FALLBACK)`**.
3. **High-Growth Balance-Sheet NWC Guard (`compute_unlevered_fcff`):**
   - **Root Cause:** For fast-growing export IT firm **`SYS`**, balance-sheet receivables/working-capital expansion (`delta_nwc`) pushed NOPAT-derived FCFF below `40%` of verified Cash-Flow-Statement `fcff_cfo`, distorting DCF to `PKR 11.73`.
   - **Fix:** When verified `fcff_cfo > 0` and balance-sheet `delta_nwc > 0` alone depresses `fcff_nopat < 0.40 * fcff_cfo`, base FCFF uses verified `min(fcff_cfo, pre_nwc_fcff)` (`SYS` DCF moved `11.73 -> 21.02 PKR` while remaining honestly `RESEARCH_ONLY / MODEL_DIVERGENCE` against `RELATIVE_MULTIPLES 104.80 PKR`). Cash-burning firms (`fcff_cfo <= 0`, e.g., `AIRLINK`, `CPHL`, `HCAR`, `SSGC`) remain strictly `INVALID`.

### 1.2 Outcome Across All 30 Constituents (24 Divergent -> 16 Genuinely Divergent + 7 Single-Model + 6 Converged `TRADE_READY` + 1 Scale-Blocked)
- **4 Converged Cleanly After Removing Unsuitable Low-Payout DDM (now `TRADE_READY`):** `GAL` (`DCF 623.19` vs `MULT 603.52`, `3.2%` spread), `GHNI` (`DCF 594.23` vs `MULT 847.66`, `35.2%` spread), `LUCK` (`DCF 425.59` vs `MULT 408.96`, `4.0%` spread), `PSO` (`DCF 283.33` vs `MULT 353.17`, `22.0%` spread).
- **1 Converged Numerically But Still Gate-Blocked:** `ENGROH` (`DCF 634.85` vs `MULT 779.20`, `20.4%` spread; remains `RESEARCH_ONLY` due to `SCALE_ANOMALY_BLOCKED`).
- **4 Moved from False Divergence / Invalid Terminal DCF to Honest `SINGLE_MODEL_FALLBACK` (`RESEARCH_ONLY`):** `HCAR`, `NRL` *(demoted from `TRADE_READY`)*, `SAZEW`, `SNGP` (joining existing `PAEL`, `SSGC`, `TREET` = **`7` total single-model fallbacks**, all forced to `LOW` confidence / `High Uncertainty`).
- **16 Remain Genuinely Divergent (`valuation_divergence_warning = True`, `RESEARCH_ONLY`), Each Persisting a Structured Root-Cause Diagnosis (`divergence_details.category` & `explanation`):**

| Divergence Category | Tickers (`16`) | Exact Economic Explanation |
|---|---|---|
| `CIRCULAR_DEBT_AND_SOVEREIGN_WACC_DISCOUNT` | `HUBC` (`2.10x`), `MARI` (`3.07x`), `OGDC` (`2.77x`), `PPL` (`3.59x`) | DSO-benchmarked circular-debt receivables haircuts (`-PKR 2.69` to `-PKR 60.96/sh` on DCF) plus `20.2%–23.6%` nominal WACC/Ke depress intrinsic cash-flow & DDM values relative to spot energy multiples. |
| `CYCLICAL_MARGIN_FADE_VS_SPOT_MULTIPLES` | `FCCL` (`2.17x`), `MLCF` (`3.43x`), `NML` (`2.28x`), `PRL` (`1.71x`) | 8-year cyclical DCF fades spot peak/trough EBIT margins toward historical through-the-cycle medians (`MLCF 30.3% -> 20.6%`, `PRL 11.8% -> 2.6%`) under `13.9%–21.6%` WACC, whereas Relative Multiples capitalize spot TTM earnings/book. |
| `HIGH_PAKISTAN_KE_DEPRESSES_DDM_VS_MULTIPLES` | `EFERT` (`2.07x`), `FFC` (`1.95x`) | Genuine high-payout fertilizer firms (`>= 30%` payout): `21.6%–21.7%` nominal `Ke` with `8%`-capped Stage-1 dividend growth discounts cash payouts sharply below spot P/E & EV/EBITDA multiples. |
| `NEGATIVE_FCFF_GROWTH_VS_HIGH_KE_DDM` | `AIRLINK` (`2.82x`), `CPHL` (`3.76x`) | `DCF_FCFF` excluded due to negative trailing FCFF (`working capital / expansion CapEx`); remaining `RELATIVE_MULTIPLES` capitalizes earnings while high-`Ke` (`23.4%–23.7%`) DDM discounts dividends heavily. |
| `DISCOUNTED_CASH_FLOW_VS_MARKET_MULTIPLES` | `SEARL` (`10.42x`), `SYS` (`4.99x`) | Market P/E & P/B multiples price multi-year earnings recovery (`SEARL`) or USD export compounding (`SYS`) well above trailing FCFF discounted at `21.5%–22.0%` WACC. |
| `REFINERY_NET_CASH_VS_RESTRICTED_RESERVE_MULTIPLES` | `ATRL` (`2.72x`) | Verified `PKR 139.2B` cash & short-term investments (`>100%` of market cap) lift `DCF_FCFF` (`PKR 2,697.26`), while refinery peers trade at depressed multiples (`PKR 991.39`, `~2x P/E`, `~0.5x P/B`) due to Petroleum Policy special-reserve dividend restrictions and volatile GRMs. |
| `BANK_ROE_REINVESTMENT_VS_DIVIDEND_DISCOUNT` | `MEBL` (`1.79x`) | Islamic bank ROE (`~33%+`) far exceeds `22.1%` `Ke`, so `JUSTIFIED_PB` (`PKR 319.34`) and `RESIDUAL_INCOME` (`PKR 252.84`) capitalize retained equity compounding whereas `DDM_TWO_STAGE` (`PKR 178.84`) values distributed dividends only. |

---

## 2. Independent Official Corporate-Action Verification (`LUCK`, `MARI`, `SYS`)

Independently cross-checked against official PSX corporate-action notices and audited company Annual Reports, persisted in `data/raw/metadata/verified_corporate_actions.json`, reconciled via `reconcile_verified_corporate_actions()` in `backend/app/services/market_data.py`, and audited in `data/processed/market_summary.json`:

| Ticker | Official Event | Official Multiplier | Official PSX Dates & Audited PDF Source | Yahoo `.KA` Vendor Quirk Diagnosed | Raw `close_price_pkr` Preserved | Max Adj. Daily Jump Around Event |
|---|---|---:|---|---|---|---:|
| **`LUCK`** | **5:1 Stock Split** (`PKR 10 -> PKR 2`; `293M -> 1,465M` shares) | `5.0x` | Board `2025-02-20`, Notice `2025-02-21`, EoGM `2025-03-18`, Suspension `2025-04-21..25`, Resumption `2025-04-28`; `LUCK_AnnualReport_FY2025.pdf` pp. 143–144 | Yahoo prematurely applied 5:1 on `2025-04-10` (11 days early) + 3-day glitch pocket `2025-02-26..28` | **YES** (`1` raw cliff intact) | **`6.74%`** |
| **`MARI`** | **800% Bonus Issue** (`9:1`; `133.40M -> 1,200.62M` shares — **NOT a split**) | `9.0x` | Notice `2024-08-08`, Ex-Date `2024-09-16`, Book Closure `2024-09-18..24`, AGM `2024-09-24`, Credit `2024-09-27`; `MARI_AnnualReport_FY2025.pdf` p. 22 | Yahoo mislabeled 800% bonus as `SPLIT` and applied 9:1 drop on `2024-09-05` (11 days early). DB upgraded to `action_type='BONUS_ISSUE'`, `bonus_percentage=800.0` | **YES** (`1` raw cliff intact) | **`10.00%`** *(PSX circuit lock)* |
| **`SYS`** | **5:1 Stock Split** (`PKR 10 -> PKR 2`) | `5.0x` | Notice `2025-04-16`, Suspension `2025-05-29..30`, Book Closure `2025-05-31`, Resumption `2025-06-02`; `SYS_AnnualReport_FY2025.pdf` pp. 20, 137 | Yahoo had 3-day glitch pocket `2025-04-09..11` and split 5:1 into two steps (`2.0x` on `2025-05-19` & `2.5x` on `2025-05-27`; exact product `5.0x`) | **YES** (`2` raw cliffs intact) | **`10.00%`** *(PSX circuit lock)* |
| **`SYS`** | **100% Bonus Issue** (`2:1`) | `2.0x` | Notice `2022-02-28`, Ex-Date `2022-03-31`, Record `2022-04-04` | Cleanly adjusted upstream; verified continuous | **YES** | **`6.64%`** |

All `39,198` `market_observations` rows (`2021-11-02` to `2026-12-11`) maintain **`0` adjusted daily jumps `> 20%`** while keeping raw unadjusted historical closes (`close_price_pkr`) untouched for full auditability.

---

## 3. SBP `12.85%` Risk-Free Rate & `13.85%` WACC Floor Provenance

Audited against official State Bank of Pakistan (`sbp.org.pk`) sovereign auction & MPC records:
- **Verified Current Anchor (`data/raw/market/macro_rates.json`, `schema_version = 2.0.0`):**
  - **Risk-Free Rate (`Rf`):** **`12.85%`** — SBP 10-Year Fixed-Rate PIB auction cut-off yield (`observation_date = 2026-11-04`, `effective_date = 2026-11-04`; Dec 2026 secondary trading `12.77%–12.80%`).
  - **SBP Policy Rate:** **`12.00%`** (`sbp_policy_effective_date = 2026-10-27` MPC).
  - **12-Month MTB Cut-Off:** `12.64%`; Damodaran Pakistan ERP `6.50%` + CRP `4.00%`.
  - **Sovereign WACC Floor:** **`13.85%`** (`10Y PIB + 100 bps`), preventing heavily levered firms from receiving sub-sovereign discount rates from debt tax shields.
- **Point-in-Time Historical Reproducibility:** `load_macro_rates(as_of_date=...)` resolves dated historical macro regimes across a 4-point SBP schedule (`2025-01-15: Rf 11.00% / Floor 12.00%` -> `2025-12-15: Rf 11.35% / Floor 12.35%` -> `2026-06-15: Rf 12.61% / Floor 13.61%` -> `2026-11-04: Rf 12.85% / Floor 13.85%`), verified by unit test `test_stage10_macro_rf_dated_provenance_and_historical_reproducibility`.
- **Full Persistence & UI Display:** Every `ValuationRun` and `/api/v1/valuation/{ticker}` payload persists `macro_provenance` (source, source URL, `observation_date`, `effective_date`, `wacc_sovereign_floor`, `wacc_sovereign_floor_applied`, and `raw_wacc_pre_floor`).
- **4 Companies Where the `13.85%` Sovereign WACC Floor Actively Engaged:** `NML` (`raw 13.76% -> 13.85%`), `PSO` (`raw 10.73% -> 13.85%`), `SNGP` (`raw 9.50% -> 13.85%`), `SSGC` (`raw 12.79% -> 13.85%`). Zero composite valuations operate below `12.85%`.

---

## 4. Revalidation of All 30 Trade-Readiness Classifications

`evaluate_trade_readiness()` (`backend/app/core.py`) was strengthened in Stage 10 with:
- Explicit separation of **`status`** (`TRADE_READY` / `RESEARCH_ONLY` / `INSUFFICIENT_VERIFIED_DATA`), **`valuation_stance`** (`Potentially Undervalued` / `Approximately Fairly Valued` / `Potentially Overvalued` / `High Uncertainty`), and **`investment_recommendation: "NONE_DECISION_SUPPORT_ONLY"`**.
- Two additional forensic warning flags: **`ELEVATED_SLOAN_ACCRUALS`** (`|Sloan Accrual Ratio| > 10%`) and **`ALTMAN_DISTRESS_ZONE`** (`Altman Z' < 1.81`).

### Special Audit of Stage 9's Three `TRADE_READY` Stocks (`DGKC`, `NRL`, `FFL`) & Stage 10 Promotions (`GAL`, `GHNI`, `LUCK`, `PSO`)

| Ticker | Stage 9 Status | Stage 10 Status | Valuation Stance | Exact Stage 10 Audit Finding |
|---|---|---|---|---|
| **`DGKC`** | `TRADE_READY` | **`TRADE_READY`** | `Approximately Fairly Valued` (`FV 269.51` vs `202.69`, `+33.0%`, MoS `24.8%`) | Passes all 6 data/model/liquidity gates (`DCF 217.15` / `MULT 344.31`), but carries **4 explicit risk flags** prominently surfaced: `SHARIAH_PROXY_SCREEN_FLAGGED` (`5.36%` other income upper-bound proxy), `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS`, `ALTMAN_DISTRESS_ZONE`. |
| **`NRL`** | `TRADE_READY` | **`RESEARCH_ONLY` (DEMOTED)** | `High Uncertainty` (`FV 436.42` vs `436.42`) | **Demoted in Stage 10:** `NRL`'s 8-year median EBIT margin is `-0.41%`. Enforcing the sustaining terminal reinvestment invariant (`CapEx >= D&A` & `m_med > 0`) invalidated `DCF_FCFF` (`NON_POSITIVE_TERMINAL_FCFF`), dropping `NRL` honestly to `SINGLE_MODEL_FALLBACK`. |
| **`FFL`** | `TRADE_READY` | **`TRADE_READY`** | **`Potentially Overvalued`** (`FV 4.76` vs `14.87`, `-68.0%`) | Textbook proof that `TRADE_READY != BUY`: `FFL` passes all 6 verification gates (`DCF 4.48` vs `MULT 5.17` converge within `14%`), yet trades at `3.1x` converged intrinsic value and carries `OVERVALUED_VS_BASE_FV`, `ELEVATED_ACCRUAL_RISK`, and `ALTMAN_DISTRESS_ZONE`. |
| **`GAL`** | `RESEARCH_ONLY` | **`TRADE_READY`** | `Approximately Fairly Valued` (`FV 615.09` vs `524.48`, `+17.3%`) | After excluding unsuitable `9.4%`-payout DDM, `DCF_FCFF` (`623.19`) and `RELATIVE_MULTIPLES` (`603.52`) converge within **`3.2%`**; flags `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS`. |
| **`GHNI`** | `RESEARCH_ONLY` | **`TRADE_READY`** | **`Potentially Overvalued`** (`FV 698.58` vs `1,153.89`, `-39.5%`) | After excluding unsuitable `6.4%`-payout DDM, `DCF_FCFF` (`594.23`) and `RELATIVE_MULTIPLES` (`847.66`) converge (`35.2%`); clearly marked **`Potentially Overvalued`** (NOT a buy) with `OVERVALUED_VS_BASE_FV`, `ELEVATED_ACCRUAL_RISK`, `ELEVATED_SLOAN_ACCRUALS`. |
| **`LUCK`** | `RESEARCH_ONLY` | **`TRADE_READY`** | `Approximately Fairly Valued` (`FV 418.74` vs `418.93`, `-0.1%`) | After excluding unsuitable `8.2%`-payout DDM, `DCF_FCFF` (`425.59`) and `RELATIVE_MULTIPLES` (`408.96`) converge within **`4.0%`**; flag `ELEVATED_ACCRUAL_RISK`. |
| **`PSO`** | `RESEARCH_ONLY` | **`TRADE_READY`** | `Approximately Fairly Valued` (`FV 313.88` vs `353.17`, `-11.1%`) | After excluding unsuitable `10.6%`-payout DDM and enforcing `13.85%` WACC floor, `DCF_FCFF` (`283.33`) and `RELATIVE_MULTIPLES` (`353.17`) converge (`22.0%`); flag `SHARIAH_PROXY_SCREEN_FLAGGED` (`38.60%` total debt upper-bound proxy). |

**Result:** **`6/30 TRADE_READY`** (`0` hyped as `BUY`: `4` `Approximately Fairly Valued`, `2` `Potentially Overvalued`), **`24/30 RESEARCH_ONLY`**, **`0/30 INSUFFICIENT_VERIFIED_DATA`**.

---

## 5. Audit of All Nine Stage 9 Shariah Proxy Flags (`backend/app/services/fundamentals.py`)

Auditing all `9` companies previously flagged `is_compliant = False` resolved **two genuine calculation bugs** and separated **verified screen failures** from **conservative face-of-statement upper-bound proxies** via `classify_shariah_provenance()` (`KMI30_PSX_MEEZAN_V2024`, effective `2024-01-01`):

1. **`OGDC` Fixed (`19.34% -> 34.94%` Illiquid Assets — VERIFIED PASS):** Verbatim inspection of `OGDC_AnnualReport_FY2026.pdf` p. 156 proved `OGDC` prints two unlabelled non-current asset subtotals (`331.85B` E&P fixed assets + `289.14B` long-term investments/receivables = `620.99B` = `Total Assets 1,852.83B - Current Assets 1,231.84B`). Enforcing the exact IFRS identity `nca = max(nca_components, total_assets - current_assets)` corrected `OGDC`'s illiquid ratio to `34.94%` (`>= 25%` **PASS**). `OGDC` now flags solely on conservative other-income proxy (`10.80%` — includes Shariah-compliant bank returns/late-payment surcharge requiring Note verification).
2. **`PPL` Fixed (`5.02% -> 4.78%` Non-Compliant Income Proxy — PASS):** Aligned `Total Revenue` denominator to the official `KMI30_PSX_MEEZAN_V2024` rule (`Net Turnover + Other Income` when gross turnover is omitted), bringing `PPL`'s conservative upper-bound proxy below `5.0%` (`4.78%` **PASS**).

### Post-Stage-10 30-Company Shariah Provenance Distribution (`/api/v1/shariah`)

| Classification | Count | Tickers | Exact Basis & Meaning |
|---|---:|---|---|
| **`VERIFIED_ISLAMIC_BANK`** | **`1`** | `MEBL` | Full-fledged SBP-licensed Islamic commercial bank exempt from conventional corporate debt/illiquidity ratios (`non_compliant_inc = 0.55%` charity-purified). |
| **`PASS_CONSERVATIVE_PROXY`** | **`21`** | `ATRL`, `CPHL`, `EFERT`, `ENGROH`, `FCCL`, `FFC`, `FFL`, `GAL`, `GHNI`, `HCAR`, `LUCK`, `MARI`, `MLCF`, `NRL`, `PAEL`, `PPL`, `PRL`, `SAZEW`, `SEARL`, `SYS`, `TREET` | Pass every KMI-30 threshold even under conservative face-of-statement upper bounds (treating all borrowings as conventional debt & all other income as non-compliant). |
| **`PROXY_FLAGGED_FOOTNOTE_REQUIRED`** | **`6`** | `AIRLINK` (`debt 57.75%`), `PSO` (`debt 38.60%`), `DGKC` (`inc 5.36%`), `HUBC` (`inc 9.40%`), `NML` (`inc 5.58%`), `OGDC` (`inc 10.80%`) | Pass all verified balance-sheet screens, but exceed `37%` debt or `5%` income threshold **only under conservative face-of-statement upper-bound proxies** (total borrowings include Islamic Sukuk/Murabaha/Diminishing Musharakah; `other_income` includes compliant dividends/FX/scrap/late-payment surcharges). Footnote-level split required to confirm official PSX/Al-Meezan clearance. |
| **`FAIL_VERIFIED_SCREEN`** | **`2`** | `SNGP` (`illiquid 23.72% < 25%`), `SSGC` (`illiquid 24.82% < 25%` + `inc proxy 6.61%`) | Fail the **verified** Balance-Sheet Illiquid Assets `< 25%` threshold due to circular-debt tariff receivables bloating current assets (PSX/Meezan index committees review sovereign gas-utility circular-debt classification periodically). |

---

## 6. Daily PSX Market-Data Ingestion & PUCARS Filing Monitor (Live Verified)

Implemented `parse_psx_company_page()`, `_classify_pucars_announcement()`, `_extract_period_end_from_announcement()`, `_check_psx_circuit_breaker()`, and `sync_psx_daily_and_pucars()` in `backend/app/services/market_data.py` plus `--mode daily-sync` / `--dry-run` in `scripts/run_pipeline.py`.

**Live Execution Results against Official `https://dps.psx.com.pk/company/<TICKER>` (2026-12-13 23:59 UTC):**
- **Universe Coverage:** **`30 / 30` tickers succeeded (`0` failed, `consecutive_failures = 0`)**.
- **Duplicate Prevention & Dual-Source Cross-Check:** **`30 / 30` existing `2026-12-11` closes cleanly skipped (`duplicates_prevented = 30`, `new_prices_inserted = 0`)**, and **`30 / 30` official PSX closing quotes matched DB closes with `0.00%` difference** (`dual_source_matches_within_2pct = 30`).
- **Circuit-Breaker Guard:** Enforces PSX daily `±10.5%` / `PKR 1.00` price-limit anomaly alerts (`_check_psx_circuit_breaker`) before inserting live bars.
- **PUCARS New-Filing Detection (False-Positive Filtered):** Rejects `"Board Meeting Other Than Financial Results"` noise and skips periods `<= max_verified_period_end`, cleanly detecting **exactly `3` genuinely un-ingested `Q1 FY2027` (`2026-09-30`) filings**:
  1. `AIRLINK` (`2026-10-28`, `QUARTERLY_REPORT`): *Transmission of Quarterly Report for the Period Ended September 30, 2026* (`https://dps.psx.com.pk/download/document/287305.pdf`)
  2. `AIRLINK` (`2026-10-28`, `FINANCIAL_RESULTS`): *Financial Results for the Quarter Ended September 30, 2026* (`https://dps.psx.com.pk/download/document/287154.pdf`)
  3. `FCCL` (`2026-10-27`, `FINANCIAL_RESULTS`): *Financial Results for the 1st Quarter Ended 30th September 2026* (`https://dps.psx.com.pk/download/document/287026.pdf`)
- **Durability & Observability:** Persists `data/processed/live_monitor_checkpoint.json` + SQLite `ingestion_logs` (`stage = "LIVE_PSX_MONITOR"`), exposed live in `/api/v1/health`, `/api/v1/system/status`, and the frontend `/data-quality` Live Monitor card.

---

## 7. Security, Secrets, CORS, Rate Limiting & Deployment Config Audit

| Control Area | Stage 10 Verification & Hardening |
|---|---|
| **CORS Policy (`backend/app/core.py`, `main.py`)** | Eliminated broad `https://.*\.vercel\.app` wildcard; tightened to exact production SPA (`https://psx-kmi30.vercel.app`) + project-scoped preview regex `^https://psx-kmi30(?:-[a-z0-9-]+)?\.vercel\.app$`, `allow_credentials=False`, `allow_methods=["GET", "POST", "OPTIONS"]`, `allow_headers=["Content-Type", "Accept", "X-Requested-With"]`. Verified unauthorized origins (`https://evil-attacker.vercel.app`) receive no `Access-Control-Allow-Origin` header. |
| **Rate Limiting (`backend/app/main.py`)** | Added sliding-window per-client-IP rate limiter (`120 GET/min`, `30 POST/min`) emitting `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and HTTP `429 Too Many Requests` + `Retry-After` on burst abuse. Verified by integration test. |
| **Security Headers (Backend & Frontend)** | Backend enforces `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`, `Strict-Transport-Security`, and `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`. `frontend/vercel.json` enforces SPA security headers (`X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `HSTS`). |
| **Error & Debug Hygiene** | `DEBUG` automatically forces `False` whenever `VERCEL` env is present; production `/api/v1/health` sanitizes internal DB exception strings. |
| **Secrets Audit** | Verified `.env.local` (local Vercel CLI OIDC token) is untracked by git and excluded by both `.gitignore` and `.vercelignore`; `0` hardcoded secrets/API keys in `backend/`, `frontend/`, or `api/`. |
| **Slim Serverless Runtime & Bundle Size** | `from api.index import app` verified `17` routes, **`0` heavy offline libs** (`fitz`, `pytesseract`, `cv2`, `torch`, `xgboost`, `lightgbm`, `shap`, `playwright`). Updated `.vercelignore` excludes offline test benchmarks (`independent_frozen_*.json`, `blind_golden_benchmark.json`): backend deploy payload measured **`37.67 MB`** (including `36.21 MB` SQLite DB); frontend `dist/` measured **`0.81 MB`** (`235.37 kB` gzipped main JS). |

---

## 8. Complete 30-Company Stage 10 Audit Matrix

| Ticker | Sector | Basis | Base Period | Price (PKR) | Fair Value (PKR) | Upside | WACC | Valid Models (PKR) | Excluded Models | Readiness | Valuation Stance | Shariah Class |
|---|---|---|---|---:|---:|---:|---:|---|---|---|---|---|
| **DGKC** | CEMENT | CONS | `TTM (Q1 FY27)` | 202.69 | 269.51 | `+33.0%` | `21.96%` | DCF `217.15`, MULT `344.31` | DDM (non-meaningful) | **`TRADE_READY`** | Approximately Fairly Valued | `PROXY_FLAGGED` (`inc 5.36%`) |
| **FFL** | FOOD | CONS | `TTM (9M FY26)` | 14.87 | 4.76 | `-68.0%` | `23.27%` | DCF `4.48`, MULT `5.17` | DDM (non-meaningful) | **`TRADE_READY`** | **Potentially Overvalued** | `PASS_CONSERVATIVE_PROXY` |
| **GAL** | AUTO | CONS | `TTM (Q1 FY27)` | 524.48 | 615.09 | `+17.3%` | `23.64%` | DCF `623.19`, MULT `603.52` | DDM (low payout `9.4%`) | **`TRADE_READY`** | Approximately Fairly Valued | `PASS_CONSERVATIVE_PROXY` |
| **GHNI** | AUTO | UNCO | `TTM (Q1 FY27)` | 1,153.89 | 698.58 | `-39.5%` | `23.64%` | DCF `594.23`, MULT `847.66` | DDM (low payout `6.4%`) | **`TRADE_READY`** | **Potentially Overvalued** | `PASS_CONSERVATIVE_PROXY` |
| **LUCK** | CEMENT | CONS | `TTM (Q1 FY27)` | 418.93 | 418.74 | `-0.1%` | `23.33%` | DCF `425.59`, MULT `408.96` | DDM (low payout `8.2%`) | **`TRADE_READY`** | Approximately Fairly Valued | `PASS_CONSERVATIVE_PROXY` |
| **PSO** | OMC | CONS | `TTM (Q1 FY27)` | 353.17 | 313.88 | `-11.1%` | `13.85%*` | DCF `283.33`, MULT `353.17` | DDM (low payout `10.6%`) | **`TRADE_READY`** | Approximately Fairly Valued | `PROXY_FLAGGED` (`debt 38.6%`) |
| **ENGROH** | FERT | CONS | `TTM (Q1 FY26)` | 302.58 | 694.29 | `+129.5%` | `22.66%` | DCF `634.85`, MULT `779.20` | DDM (low payout) | `RESEARCH_ONLY` *(Scale Blocked)* | Potentially Undervalued | `PASS_CONSERVATIVE_PROXY` |
| **AIRLINK** | TECH | UNCO | `FY2026` | 108.98 | 110.51 | `+1.4%` | `18.18%` | MULT `126.90`, DDM `44.93` | DCF (neg FCFF) | `RESEARCH_ONLY` *(Divergent `2.82x`)* | High Uncertainty | `PROXY_FLAGGED` (`debt 57.8%`) |
| **ATRL** | REFIN | CONS | `TTM (Q1 FY27)` | 874.34 | 1,994.84 | `+128.2%` | `22.95%` | DCF `2,697.26`, MULT `991.39` | DDM (low payout) | `RESEARCH_ONLY` *(Divergent `2.72x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **CPHL** | PHARMA | UNCO | `TTM (Q1 FY27)` | 59.63 | 48.47 | `-18.7%` | `20.78%` | MULT `62.15`, DDM `16.54` | DCF (neg FCFF) | `RESEARCH_ONLY` *(Divergent `3.76x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **EFERT** | FERT | CONS | `TTM (9M FY26)` | 217.40 | 110.49 | `-49.2%` | `21.11%` | DCF `82.03`, MULT `164.42`, DDM `79.51` | — | `RESEARCH_ONLY` *(Divergent `2.07x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **FCCL** | CEMENT | UNCO | `FY2026` | 58.88 | 37.62 | `-36.1%` | `21.56%` | DCF `25.42`, MULT `55.04` | DDM (low payout) | `RESEARCH_ONLY` *(Divergent `2.17x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **FFC** | FERT | CONS | `TTM (9M FY26)` | 576.35 | 468.10 | `-18.8%` | `20.39%` | DCF `443.99`, MULT `576.35`, DDM `295.86` | — | `RESEARCH_ONLY` *(Divergent `1.95x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **HCAR** | AUTO | UNCO | `TTM (H1 FY27)` | 195.18 | 191.86 | `-1.7%` | `22.73%` | MULT `191.86` | DCF (neg FCFF), DDM (low payout) | `RESEARCH_ONLY` *(Single Model)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **HUBC** | POWER | CONS | `TTM (Q1 FY27)` | 210.97 | 203.06 | `-3.8%` | `20.20%` | DCF `216.52`, MULT `237.33`, DDM `112.79` | — | `RESEARCH_ONLY` *(Divergent `2.10x`)* | High Uncertainty | `PROXY_FLAGGED` (`inc 9.40%`) |
| **MARI** | E_AND_P | CONS | `TTM (Q1 FY27)` | 693.80 | 226.26 | `-67.4%` | `22.29%` | DCF `127.98`, MULT `392.76`, DDM `156.04` | — | `RESEARCH_ONLY` *(Divergent `3.07x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **MEBL** | BANK | CONS | `TTM (9M FY26)` | 539.54 | 261.69 | `-51.5%` | `N/A` *(Ke 22.06%)* | RIM `252.84`, J-PB `319.34`, DDM `178.84` | DCF/EV-EBITDA (Bank) | `RESEARCH_ONLY` *(Divergent `1.79x`)* | High Uncertainty | `VERIFIED_ISLAMIC_BANK` |
| **MLCF** | CEMENT | CONS | `TTM (Q1 FY27)` | 103.68 | 62.21 | `-40.0%` | `17.49%` | DCF `31.11`, MULT `106.63` | DDM (non-meaningful) | `RESEARCH_ONLY` *(Divergent `3.43x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **NML** | TEXTILE | CONS | `TTM (Q1 FY27)` | 128.06 | 222.36 | `+73.6%` | `13.85%*` | DCF `145.70`, MULT `331.87` | DDM (low payout) | `RESEARCH_ONLY` *(Divergent `2.28x`)* | High Uncertainty | `PROXY_FLAGGED` (`inc 5.58%`) |
| **NRL** | REFIN | UNCO | `TTM (Q1 FY27)` | 436.42 | 436.42 | `0.0%` | `22.53%` | MULT `436.42` | DCF (neg term FCFF), DDM (non-mean.) | `RESEARCH_ONLY` *(Demoted: Single Model)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **OGDC** | E_AND_P | CONS | `FY2026` | 290.69 | 176.78 | `-39.2%` | `22.74%` | DCF `120.19`, MULT `290.69`, DDM `104.76` | — | `RESEARCH_ONLY` *(Divergent `2.77x`)* | High Uncertainty | `PROXY_FLAGGED` (`inc 10.8%`; illiq `34.9%` PASS) |
| **PAEL** | ENGIN | UNCO | `TTM (9M FY26)` | 32.04 | 35.34 | `+10.3%` | `17.82%` | MULT `35.34` | DCF (neg EqV), DDM (non-mean.) | `RESEARCH_ONLY` *(Single Model)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **PPL** | E_AND_P | CONS | `TTM (Q1 FY27)` | 207.13 | 150.59 | `-27.3%` | `23.62%` | DCF `123.87`, MULT `233.81`, DDM `65.06` | — | `RESEARCH_ONLY` *(Divergent `3.59x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` (`inc 4.78%`) |
| **PRL** | REFIN | UNCO | `TTM (Q1 FY27)` | 79.15 | 113.36 | `+43.2%` | `21.24%` | DCF `136.63`, MULT `80.12` | DDM (non-meaningful) | `RESEARCH_ONLY` *(Divergent `1.71x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **SAZEW** | AUTO | UNCO | `TTM (Q1 FY27)` | 1,359.22 | 1,381.16 | `+1.6%` | `21.93%` | MULT `1,381.16` | DCF (neg term FCFF), DDM (low payout) | `RESEARCH_ONLY` *(Single Model)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **SEARL** | PHARMA | CONS | `TTM (Q1 FY27)` | 77.58 | 34.21 | `-55.9%` | `21.50%` | DCF `7.01`, MULT `73.07` | DDM (non-meaningful) | `RESEARCH_ONLY` *(Divergent `10.42x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **SNGP** | OMC | UNCO | `TTM (Q1 FY27)` | 87.23 | 104.19 | `+19.4%` | `13.85%*` | MULT `104.19` | DCF (neg EqV), DDM (low payout) | `RESEARCH_ONLY` *(Single Model)* | High Uncertainty | **`FAIL_VERIFIED_SCREEN`** (`illiq 23.7%`) |
| **SSGC** | OMC | CONS | `TTM (Q1 FY27)` | 22.95 | 17.87 | `-22.1%` | `13.85%*` | MULT `17.87` | DCF (neg FCFF), DDM (non-mean.) | `RESEARCH_ONLY` *(No FY26 CF + Single)* | High Uncertainty | **`FAIL_VERIFIED_SCREEN`** (`illiq 24.8%`) |
| **SYS** | TECH | CONS | `TTM (9M FY26)` | 117.86 | 58.72 | `-50.2%` | `22.04%` | DCF `21.02`, MULT `104.80` | DDM (Tech Disabled) | `RESEARCH_ONLY` *(Divergent `4.99x`)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |
| **TREET** | MISC | CONS | `TTM (Q1 FY27)` | 26.22 | 26.06 | `-0.6%` | `17.54%` | MULT `26.06` | DCF (neg EqV), DDM (non-mean.) | `RESEARCH_ONLY` *(Single Model)* | High Uncertainty | `PASS_CONSERVATIVE_PROXY` |

*\* Asterisk marks the 4 levered stocks where the SBP `13.85%` Sovereign WACC Floor (`10Y PIB 12.85% + 100 bps`) actively engaged.*

---

## 9. Complete Regression, E2E Workflow & ML Honesty Gate Proof

| Verification Gate | Executed Command / Tool | Result |
|---|---|---|
| **Backend Pytest Suite** | `py -m pytest -v backend/tests/` | **`184 passed, 0 failed, 0 skipped`** (`18.65s`, including 6 new Stage 10 unit/integration tests + locked Stage 8 frozen blind & extended OCR benchmarks) |
| **Slim Serverless Import** | `from api.index import app` | **`17` routes loaded, `0` heavy offline libs** (`fitz`, `cv2`, `torch`, `xgboost`, `shap`, `playwright` absent) |
| **Frontend TypeScript Gate** | `npx.cmd tsc --noEmit` | **`0` errors** |
| **Frontend Unit Tests** | `npx.cmd vitest run` | **`8 passed, 0 failed`** (`1.04s`, including Stage 10 Shariah provenance & macro metadata tests) |
| **Frontend Production Build** | `npm.cmd run build` | **`0` errors** (`dist/assets/index-CotPNM5Z.js 835.25 kB` / `235.37 kB` gzipped) |
| **Headless Chromium E2E** | Playwright against live local FastAPI + Vite across all `14` routes (`17` realistic analyst workflows) | **`17 / 17 PASSED`**, **`0` console errors**, **`0` page errors**, **`0` 4xx/5xx API responses** (verified Dashboard `6` Trade-Ready, Screener filter + row interaction, Financial PDF Provenance drawer with `172` cells, `OGDC` `PROXY FLAGGED` + Ratio Provenance inspector, `SNGP` `FAIL (VERIFIED SCREEN)`, `LUCK` SBP `12.85%` Rf provenance + live Simulator POST `200 OK` -> `FV 391.78`, `ATRL` divergence diagnosis, `MEBL` bank routing, ML Lab `DISABLED`, `/data-quality` `30/30` Live PSX/PUCARS Monitor, `/reports/LUCK` `TRADE READY` badge) |
| **ML Honesty Gate** | `backend/app/services/ml_pipeline.py` (`n = 510`, `12` purged OOS folds, `37.5 bps` PSX cost) | Strictly **`DISABLED`** (`any_model_beats_baseline = False`; `Quality_Value_Composite` Sharpe `1.6988` beats `XGBRegressor` `1.4868`, `RandomForest` `1.4641`, `ElasticNet` `1.4504`, `RidgeRegressor` `0.8947`; all Mean ICs `-0.0798` to `-0.1626`) |
| **SQLite DB Integrity** | `PRAGMA wal_checkpoint(TRUNCATE)` + `integrity_check` + `foreign_key_check` | `ok`, `0` FK errors, `36.21 MB`, `SHA-256: c3f1d958c848c9a1b9c10bea0677111bc803f41f2da2c2f574c90346c1156156` |

---

## 10. Files Created or Modified in Stage 10

- **New Metadata & Report Artifacts:** `data/raw/metadata/verified_corporate_actions.json`, `data/processed/live_monitor_checkpoint.json`, `STAGE10_PREPRODUCTION_VALIDATION_REPORT.md`
- **Backend Core, API & Services:** `backend/app/core.py`, `backend/app/main.py`, `backend/app/api/fundamentals_and_valuation.py`, `backend/app/api/market_and_research.py`, `backend/app/services/market_data.py`, `backend/app/services/valuation.py`, `backend/app/services/fundamentals.py`, `scripts/run_pipeline.py`, `data/raw/market/macro_rates.json`
- **Frontend UI & Deployment Config:** `frontend/src/api/client.ts`, `frontend/src/components/ui.tsx`, `frontend/src/pages/ValuationSectorPages.tsx`, `frontend/src/pages/CompanyPages.tsx`, `frontend/src/pages/ResearchSystemPages.tsx`, `frontend/vercel.json`, `.vercelignore`
- **Tests & Docs Updated:** `backend/tests/test_engines.py`, `backend/tests/test_integration_and_golden.py`, `frontend/src/__tests__/frontend.test.ts`, `PROGRESS.md`, `TRADE_READINESS_REPORT.md`, `MODEL_VALIDATION_REPORT.md`
