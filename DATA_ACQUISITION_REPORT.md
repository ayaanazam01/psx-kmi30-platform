# PSX KMI-30 Data Acquisition Report (Stage 1)

**Generated:** 2026-12-13 (UTC)  
**Target Universe:** 30 Canonical Current KMI-30 Constituents  
**Immutable Primary Repository:** `C:\FYP2\FINANCIAL DATASET\` (`Annual_Reports/`, `Quarterly_Reports/`, `Metadata/`)  
**Manifest File:** [DATA_MANIFEST.csv](file:///C:/FYP2/data/manifests/DATA_MANIFEST.csv) (`791` unique SHA-256 verified PDFs, `4,573.3 MB`)

---

## 1. Summary of `FINANCIAL DATASET` Audit, Deduplication & Cleanup
- **Before Cleanup:** `13.75 GB` across 4 nested directories + 6 split Google Drive `.zip` archives (`2,739` PDFs including `1,529` non-KMI-30 historical tickers, `663` exact SHA-256 duplicates, `4` corrupt files, and `78` 1–3 page board notices/stubs).
- **After Cleanup:** **`4.47 GB` (`4,573.3 MB`)** organized cleanly into **3 folders only** inside `C:\FYP2\FINANCIAL DATASET\` (**`13.43 GB` of redundant archives & duplicates safely removed**):
  - `Annual_Reports/<TICKER>/`: **`214`** unique Annual Report PDFs (`2,392.0 MB`) across all 30 companies.
  - `Quarterly_Reports/<TICKER>/`: **`577`** unique Quarterly/Half-Yearly/9M Report PDFs (`2,181.4 MB`, all `>= 4` pages, 2020–2026) across all 30 companies.
  - `Metadata/`: `DATA_MANIFEST.csv` (full SHA-256, source URL, period, posting date, pages, file size) and `KMI30_HISTORICAL_MEMBERSHIP.csv` (official PSX 2020–2026 recomposition notices, also copied to `data/raw/metadata/KMI30_HISTORICAL_MEMBERSHIP.csv`).

## 2. Market, Corporate Action, Macro, Shariah & Market-Rule Datasets
- **Daily OHLCV Prices:** `39,198` observations across `30/30` constituents (`2021-11-02` to `2026-12-11`), storing both RAW `close_price_pkr` and split/dividend `adjusted_close_pkr` with circuit-breaker outlier checks.
- **Corporate Actions:** `219` verified dividend & split records in `corporate_actions` (`FFL`, `MLCF`, `PAEL` confirmed 0 cash payouts on official PSX).
- **Shariah Screening Methodologies:** Versioned & dated in [shariah_methodologies.json](file:///C:/FYP2/data/raw/metadata/shariah_methodologies.json) (`KMI30_PSX_MEEZAN_V2024` active + `V2016` reference).
- **Macro & Cost-of-Capital Benchmarks:** Dated Dec 2026 SBP benchmarks in [macro_rates.json](file:///C:/FYP2/data/raw/market/macro_rates.json) (10Y PIB `12.85%`, SBP Policy Rate `12.00%`, 12M MTB `12.64%`).
- **PSX Market & Tax Rules:** Versioned in [psx_market_rules.json](file:///C:/FYP2/data/raw/metadata/psx_market_rules.json) (T+2 settlement, ±10% circuit breakers, brokerage/CDC/SECP fees, 29%/39% corporate/bank tax + Section 4C super tax, ICAP Levy rules, trade-readiness liquidity thresholds).

## 3. 30-Company × Document-Type Completeness Grid

| Ticker | Annual PDFs | Annual Years Covered | Quarterly PDFs | Quarterly Years Covered | Gap / Next-Step Note |
|---|---:|---|---:|---|---|
| **AIRLINK** | 6 | 2021–2026 | 10 | 2023–2026 | Listed 2021 (FY2022–2026 annuals); Q1 FY2027 digital PDF newly unlocked |
| **ATRL** | 7 | 2018–2026 | 21 | 2023–2026 | Complete 2018–2026 |
| **CPHL** | 5 | 2022–2026 | 15 | 2021–2025 | IPO 2021 (no pre-2021 filings); 2025-12-31 PSX link broken (Q1 FY2027 verified) |
| **DGKC** | 7 | 2018–2026 | 47 | 2020–2026 | Complete 2018–2026 |
| **EFERT** | 6 | 2019–2025 | 48 | 2019–2026 | 2026 Q1/H1/9M digital IR & PSX PDFs newly unpacked for Stage 2 TTM unlock |
| **ENGROH** | 7 | 2020–2025 | 11 | 2020–2026 | 2026 Q1/H1/9M PDFs newly unpacked for Stage 2 TTM upgrade |
| **FCCL** | 8 | 2018–2026 | 10 | 2023–2026 | 2026 Q1/H1/9M PDFs newly unpacked for Stage 2 TTM upgrade |
| **FFC** | 7 | 2019–2025 | 13 | 2024–2026 | Complete 2018–2026 |
| **FFL** | 7 | 2019–2025 | 11 | 2024–2026 | Complete 2018–2026 |
| **GAL** | 6 | 2022–2026 | 5 | 2025–2026 | Complete 2018–2026 |
| **GHNI** | 7 | 2018–2026 | 10 | 2023–2026 | Complete 2018–2026 |
| **HCAR** | 7 | 2019–2026 | 6 | 2025–2026 | Complete 2018–2026 |
| **HUBC** | 8 | 2018–2026 | 25 | 2020–2026 | Complete 2018–2026 |
| **LUCK** | 7 | 2018–2026 | 11 | 2023–2025 | FY2017–2026 annuals (FY2016 unavailable on PSX); FY2023 Net Revenue & D&A fixed in Stage 2 |
| **MARI** | 9 | 2018–2026 | 10 | 2023–2026 | Complete 2018–2026 |
| **MEBL** | 6 | 2019–2025 | 10 | 2024–2026 | Complete 2018–2026 |
| **MLCF** | 7 | 2019–2026 | 9 | 2023–2025 | Complete 2018–2026 |
| **NML** | 7 | 2019–2026 | 50 | 2020–2026 | Complete 2018–2026 |
| **NRL** | 7 | 2018–2026 | 32 | 2020–2026 | Complete 2018–2026 |
| **OGDC** | 7 | 2018–2026 | 11 | 2023–2026 | 2026 Q1/H1/9M PDFs newly unpacked for Stage 2 TTM upgrade |
| **PAEL** | 5 | 2021–2025 | 11 | 2024–2026 | FY2019 PSX link timed out (covered via FY2020 comparative); 2020–2026 Qs present |
| **PPL** | 8 | 2018–2026 | 10 | 2023–2025 | Complete 2018–2026 |
| **PRL** | 8 | 2018–2026 | 20 | 2023–2026 | Complete 2018–2026 |
| **PSO** | 7 | 2018–2026 | 29 | 2020–2026 | 2026 Q1/H1/9M PDFs newly unpacked for Stage 2 TTM upgrade |
| **SAZEW** | 7 | 2018–2026 | 17 | 2022–2026 | Complete 2018–2026 |
| **SEARL** | 7 | 2019–2026 | 22 | 2020–2025 | Complete 2018–2026 |
| **SNGP** | 12 | 2018–2026 | 20 | 2022–2026 | Complete 2018–2026 |
| **SSGC** | 8 | 2019–2026 | 30 | 2020–2026 | Complete 2018–2026 |
| **SYS** | 7 | 2019–2025 | 28 | 2020–2026 | Complete 2018–2026 |
| **TREET** | 7 | 2018–2026 | 25 | 2022–2025 | Complete 2018–2026 |

## 4. Resolution Status of the 6 Priority Stale-Filing Tickers
- **ENGROH:** Resolved (FY2025 scale anomaly fixed + Q1 FY2026 verified; H1 FY2026 67-page digital PDF newly unpacked for Stage 2).
- **FCCL:** Resolved (FY2026 curly-apostrophe scale + E&L identity fixed; Q1 FY2027 PDF newly unpacked).
- **LUCK:** Resolved (FY2026 E&L identity + Q1 FY2027 verified; FY2023 unlabeled Net Revenue subtotal & D&A scheduled for Stage 2 rebuild).
- **MARI:** Resolved (FY2026 sidebar auditor guard fixed + Q1 FY2027 digital PDF newly unpacked).
- **NRL:** Resolved (FY2026 levy revenue-deduction guard fixed + Q1 FY2027 TTM verified).
- **PRL:** Resolved (FY2026 PAT alias fixed + Q1 FY2027 TTM verified; `PRL` H1 FY2023 source PDF independently verified via official PRL Investor Relations `https://www.prl.com.pk/downloads/Half_yearly_report_Dec_22.pdf`, HTTP 200, SHA-256 `d860651e3f45f952bae5247c79e610468f02b4155c054c1303fd606d448c3078`, renamed to `PRL_Quarterly_Period_Ended_2022-12-31_HalfYearly_d86065.pdf`, and re-ingested with exact cumulative H1 revenue `130.35B` PKR).

## 5. External Upstream Limitations (Honest Disclosure)
- `dps.psx.com.pk/historical` is protected by Google reCAPTCHA and is NOT scraped; daily OHLCV is fetched via `yfinance` and cross-checked against live PSX company-page quotes (`dps.psx.com.pk/company/<TICKER>`).
- `CPHL` interim `2025-12-31` (`doc 270508`) returns a broken 29-byte upstream response on PSX.
- `PAEL` `FY2019` (`doc 147636`) persistently times out upstream on PSX.
- Pre-listing years do not exist for recent PSX IPOs (`AIRLINK` 2021, `CPHL` 2021).
