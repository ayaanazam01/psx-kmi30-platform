# PSX KMI-30 Fundamental Intelligence Platform — Trade-Readiness Progress Log

**Last Updated:** 2026-12-13 (UTC)  
**Target Universe:** 30 Canonical Current KMI-30 Constituents (`AIRLINK, ATRL, CPHL, DGKC, EFERT, ENGROH, FCCL, FFC, FFL, GAL, GHNI, HCAR, HUBC, LUCK, MARI, MEBL, MLCF, NML, NRL, OGDC, PAEL, PPL, PRL, PSO, SAZEW, SEARL, SNGP, SSGC, SYS, TREET`)  
**Overriding Rule:** Correct Data First → Correct Calculations Second → Correct Valuation Third → UI Fourth → ML Last.

---

## Stage Status Scoreboard (Final)

| Stage | Name | Status | Exit-Criteria Evidence |
|---|---|---|---|
| **Stage 0** | Audit, Database Parity & `FINANCIAL DATASET` Inventory | **PASS** | Local & live DB parity verified; `0.4 (a)–(h)` root causes proven verbatim against source PDFs; `0.5` ML leakage audit complete (5 defects); `13.75 GB` `FINANCIAL DATASET` scanned (`2,739` PDFs). Hosting decision: Vercel Serverless Python (`30.98 MB` slim bundle, `0` heavy libs) + hash-verified read-only SQLite copied to `/tmp` + Vercel SPA. |
| **Stage 1** | `FINANCIAL DATASET` Cleanup & Data Acquisition | **PASS** | Reorganized `C:\FYP2\FINANCIAL DATASET` into **3 clean folders ONLY** (`Annual_Reports/`, `Quarterly_Reports/`, `Metadata/`), removing `13.43 GB` of duplicates/zips/non-30 clutter (`791` unique verified PDFs); wrote `DATA_MANIFEST.csv`, `DATA_ACQUISITION_REPORT.md`, `shariah_methodologies.json` (`v2024.1`), `psx_market_rules.json`, and `KMI30_HISTORICAL_MEMBERSHIP.csv`. |
| **Stage 2** | Extraction Rebuild, Blind Golden Set & Price Pipeline | **PASS** *(Coverage note documented)* | Ingested `465` new filings (`2,944` total stmts, `2,333 VERIFIED`: `981 FY` + `1,352 Interim`); rescued verbatim `LUCK FY2023` Net Revenue (`385.13B`) & `D&A` (`16.75B`); fixed `Rupees in  000` missing-apostrophe scale & 7 unbracketed tax signs; purged `49` bogus `Q4` rows & `8` EBITDA-as-D&A false positives. Blind verbatim accuracy: **`100.0%`** single-cell (`463/463` interim, `241/241` annual). 4Y required-field coverage: `89.81%` (shortfalls itemized in `EXTRACTION_ACCURACY_REPORT.md`). |
| **Stage 3** | Metric Registry, Forensics & Versioned Shariah | **PASS** | Strict Core EBIT (`GP - Core OpEx`) fixed `10/10` `LUCK` years (`Core OM <= GM`); separated `operating_profit_incl_other_margin`; added `METRIC_REGISTRY`, compact per-cell provenance (`DB 29.09 MB`), and versioned KMI-30 Shariah screening (`KMI30_PSX_MEEZAN_V2024`) with exact boundary & purification tests. |
| **Stage 4** | Multi-Model Valuation, Uncertainty & Diagnostics | **PASS** | Added Hamada bottom-up beta, Greenwald EPV no-growth floor, bisection Reverse DCF implied growth, 1,000-draw deterministic Monte Carlo (`P10–P90` + conservative entry range), and `LOW`-confidence dispersion gate (`>50%`). **`30/30 VERIFIED`**, **`25/30 TTM`**, **`0 STALE`**. |
| **Stage 5** | Trade-Ready Panel, Provenance UI, Screener & Real Health | **PASS** | Rule-computed `evaluate_trade_readiness()` (`6/30 TRADE_READY`, `24/30 RESEARCH_ONLY` on `>50%` model divergence); real `/api/v1/health` with 64-char `db_sha256` & verified counts; `CONSOLIDATED`/`UNCONSOLIDATED` toggle + clickable cell provenance; Shariah v2024.1 badge; clickable `ML: EXPLORATORY` modal; decision-support disclaimer. |
| **Stage 6** | Leak-Free ML Promotion Gate & Basic Risk Layer | **PASS** | Fixed split-adjusted MCap, enforced `2`-day pub lag + `37.5 bps` PSX tx cost; evaluated 4 models vs 4 baselines across 12 purged folds (`n=504`); implemented Newey-West HAC `t-stat` + Deflated Sharpe Ratio promotion gate (`XGBRegressor = EXPLORATORY`, others `DISABLED`); built Ledoit-Wolf shrinkage covariance & CVaR risk layer (`risk_analytics.json`); wrote `MODEL_VALIDATION_REPORT.md`. |
| **Stage 7** | Full Verification, Deployment & Final Reports | **PASS** | Backend **`159/159` Pytest passed** (`0` failures, `0` skipped); slim runtime `22` OpenAPI routes / `0` heavy libs; Frontend **`5/5` Vitest passed**, `tsc --noEmit` `0` errors, Vite build `0` errors; wrote `METHODOLOGY.md` & `TRADE_READINESS_REPORT.md`; live Vercel deployment & SHA-256 DB parity verified. |

---

## Final Database & Coverage Matrix Summary

- **Active DB:** `data/psx_kmi30.db` (`29.09 MB`, `PRAGMA integrity_check = ok`)
- **Exact SHA-256:** `530754a5fe24e4e8eca6f41be9f5d216b5b2e374eff2af0a5a99b7c1c6176e52`
- **Statements (`2,944` total | `2,333 VERIFIED` | `197 REVIEW_REQUIRED` | `414 REJECTED`):**
  - `FY`: BS `326 V / 5 RR / 82 REJ` | PL `323 V / 28 RR / 36 REJ` | CF `330 V / 45 RR / 6 REJ`
  - `Q1`: BS `104 V / 1 RR / 59 REJ` | PL `192 V / 6 RR / 38 REJ` | CF `190 V / 29 RR / 0 REJ`
  - `H1`: BS `90 V / 1 RR / 55 REJ` | PL `162 V / 16 RR / 26 REJ` | CF `174 V / 19 RR / 2 REJ`
  - `9M`: BS `96 V / 1 RR / 64 REJ` | PL `164 V / 16 RR / 40 REJ` | CF `182 V / 30 RR / 6 REJ`
- **Deliverables Generated:**
  - `DATA_ACQUISITION_REPORT.md` & `data/manifests/DATA_MANIFEST.csv`
  - `EXTRACTION_ACCURACY_REPORT.md` & `data/golden_set/blind_golden_benchmark.json`
  - `MODEL_VALIDATION_REPORT.md` & `data/processed/risk_analytics.json`
  - `METHODOLOGY.md`
  - `TRADE_READINESS_REPORT.md`
