# PSX KMI-30 Fundamental Intelligence Platform — Methodology & Formula Reference

**Version:** 2.3 (Extraction Provenance & Benchmark Hardening Release)  
**Last Updated:** 2026-12-13 (UTC)  
**Universe:** 30 Canonical Current PSX KMI-30 Constituents  
**Regulatory & Accounting Basis:** IFRS / ICAP IAS 12 & IFRIC 21 (Levy vs. Income Tax Split), PSX/Meezan KMI-30 Shariah Methodology (`v2024.1`), PSX Trading Rules (`T+2`, `±10%` Circuit Breakers).

---

## 1. Data Extraction, Number-Origin Rule & Accounting Validation Gates

### 1.1 Number-Origin Rule & Explicit `value_origin` Classification
Every stored financial line item carries an explicit `value_origin` enum (`REPORTED`, `DERIVED`, `REPAIRED`, `UNVERIFIED`), verbatim `raw_value_text`, PDF `page_number`, bounding box (`bbox_json`), and `source_doc_sha256` pointing strictly to the originating PDF:
1. **`REPORTED`:** Extracted verbatim from native PDF text via coordinate-aware PyMuPDF word/column clustering (`PYMUPDF_COORDS`) — with wide-landscape table guards, true 2-up spread splitting, custom ligature normalization (`Ɵ`/`Ō`), and sidebar-tab disambiguation — or cleaned 300-DPI OCR (`TESSERACT_OCR_V5`) on scanned filings, passing strict accounting gates.
2. **`DERIVED`:** Deterministic within-PDF accounting aggregations (e.g., multi-line `capex` = PPE + CWIP + Intangibles, multi-line `depreciation_amortisation` from the same-basis CFO Note or Direct-Method Operating Segments note, `total_liabilities = NCL + CL` or `E&L - Equity`, `total_assets = NCA + CA` proved by `NCA + CA == TE + TL`). Every `DERIVED` item persists a machine-auditable JSON `verification_evidence` payload listing the exact `formula` and every constituent component's `label`, verbatim `raw_value_text`, `reported_value`, `page_number`, and `bbox` inside the same PDF.
3. **`REPAIRED`:** Verbatim raw PDF token retained in `raw_value_text`, with either a dot-for-comma typographic repair proved by `< 0.1%` accounting identity closure OR unsigned positive `income_tax` expense sign-canonicalized (`PBT - Tax = PAT`, preserving genuine IAS 12 tax credits where `PAT > PBT`).
4. **`UNVERIFIED`:** Any line item belonging to a `REVIEW_REQUIRED` or `REJECTED` statement (strictly quarantined from downstream valuation, TTM, and Shariah gates).

LLM/vision heuristics never fabricate or originate stored numbers. Missing disclosures (e.g. `MARI`'s by-nature P&L without a Gross Profit subtotal) remain `null` — never `0.0`.

### 1.2 Scale Normalization, Period Integrity & Unit Calibration
Statement scale (`1.0` PKR, `1,000.0` Rs '000, `1,000,000.0` Rs millions) is detected from full-page statement headers (`Rupees in '000`, `Rupees in  000`, OCR `Rs. 'OOOs`, `Rupees in thousands`, `Rupees in millions`) while blocking negative numeric values (`(500,000)`) and prose amounts (`Rs. 73 million`). Scales are cross-checked against PSX Data Portal benchmarks (annual, historical, and annualized interim) and enforced for **pairwise intra-filing coherence** across `{BS, PL, CF}` via weighted majority voting (`0` pairwise clashes permitted on `VERIFIED` statements). Reporting period-end dates reject Board approval / auditor signing dates, mid-month PSX transmission dates, and hex-hash filename substrings, and automatically shift interim comparative prior-year dates back 1 year. Per-share items (`eps_basic`, `eps_diluted`, `dps`) are always stored at `1.0x` PKR/share.

### 1.3 Three-State Accounting Validation Gates
- **Balance Sheet (`BS`):** Requires `|Total Assets - (Total Liabilities + Total Equity)| / |Total Assets| <= 0.1%`, plus `Total Liabilities != Total Assets` (preventing grand-total row collision), supporting standard, bank (`ASSETS`/`LIABILITIES`), reverse 2-page, and Net-Assets (`Represented by:`) layouts.
- **Income Statement (`PL`):** Reconciles `Gross Profit`, `PBT`, ICAP `Levy / Final Tax` + `Income Tax`, and `PAT` within `<= 0.5%`, and enforces sign consistency on unbracketed tax expenses (`PBT - |Tax| == PAT`).
- **Cash Flow (`CF`):** Reconciles IAS 7 cash roll-forward `Opening Cash + Net Change in Cash + FX Effect + Merger/Demerger Cash Transfer == Closing Cash` (or verifies `CFO + CFI + CFF` structure), enforces strict IFRS exclusions blocking non-D&A items (IAS 20 deferred grants, borrowing transaction costs, disposal gains, `EBITDA` subtotals) from `depreciation_amortisation`, and guards against `>= 60%` PPE scale anomalies.
- **Status Assignment & Basis Precedence:** `VERIFIED` (all gates pass), `REVIEW_REQUIRED` (minor tolerance/omission or intra-filing scale clash), or `REJECTED` (identity failure). Downstream valuations and TTM calculations strictly accept `VERIFIED` (or audited `APPROVED`) statements only, never ingest standalone `Q4` rows, and enforce IFRS `CONSOLIDATED` basis precedence once `>= 3` complete verified consolidated years cover the latest fiscal year.

---

## 2. Trailing Twelve Months (TTM) Engine

For any company with matching consolidation basis (`CONSOLIDATED` or `UNCONSOLIDATED`), scale, and `VERIFIED` statements:
$$\text{Flow}_{\text{TTM}} = \text{Flow}_{\text{FY}(t)} + \text{Flow}_{\text{YTD}(t+1)} - \text{Flow}_{\text{YTD}(t)}$$
where `YTD` uses identical cumulative interim periods (`Q1` = 3M, `H1` = 6M, `9M` = 9M) and never mixes standalone 3-month columns with cumulative 6M/9M columns. Balance Sheet stocks (`Net Debt`, `Equity`, `Trade Debts`) use the latest `VERIFIED` point-in-time interim/annual snapshot. When TTM inputs are incomplete, the engine falls back deterministically to the latest `VERIFIED` Annual (`FY`) statement and stamps `base_period` explicitly.

---

## 3. Fundamental Ratios & Single Source-of-Truth Metric Registry

Defined in `backend/app/services/fundamentals.py` (`METRIC_REGISTRY`) and served verbatim to the frontend via `/api/v1/ratios/{ticker}`:

- **Strict Core Operating Profit (EBIT):**
  1. Explicit `operating_profit_ebit` when `<= 1.005 * Gross Profit`, else
  2. `Gross Profit - (Distribution Cost + Administrative Expenses + Other Operating Expenses)` (strictly excluding `Other Income` and `Share of Profit from Associates/JVs`), else
  3. `PBIT - max(Other Income, 0) - Share of Associates/JVs`.
- **PBIT (incl. Other Income & Associates):** `(Profit Before Levy & Tax + |Finance Cost|)` — reported separately (`operating_profit_incl_other_margin`) so holding/conglomerate companies (e.g., `LUCK`, `ENGROH`) never conflate core operations with associate earnings.
- **EBITDA:** `Core EBIT + Depreciation & Amortisation` (non-banks only; `N/A` when D&A is absent, never coerced to EBIT).
- **ICAP Effective Tax Rate:**
  $$t_{\text{eff}} = \text{clamp}\!\left(\frac{|\text{Levy / Final Tax}| + |\text{Income Tax}|}{\text{Profit Before Levy \& Tax}},\; 0.05,\; 0.55\right)$$
  falling back to Pakistan statutory corporate + super tax (`39%`) when `PBLT <= 0`.
- **Return Ratios:** `ROA = PAT / Avg(Assets_t, Assets_{t-1})`, `ROE = PAT / Avg(Equity_t, Equity_{t-1})`, `ROIC = Core EBIT * (1 - t_eff) / Avg(Invested Capital)`. Missing prior-year BS or non-positive denominator returns `null`.
- **Growth & CAGR:** Strictly suppresses YoY growth and 3Y/5Y CAGR whenever base or endpoint is `<= 0`.
- **Forensic Suite:** Beneish 8-variable M-Score (`> -1.78` elevated risk), Emerging-Markets Altman Z'-Score (`0.717 X1 + 0.847 X2 + 3.107 X3 + 0.420 X4 + 0.998 X5`), Sloan Accrual Ratio `(PAT - CFO) / Avg Assets`, and 9-point Piotroski F-Score. Commercial banks (`MEBL`) are explicitly excluded from industrial Beneish/Altman/EBITDA formulas.

---

## 4. Versioned KMI-30 Shariah Screening & Dividend Purification

Stored as versioned data in `data/raw/metadata/shariah_methodologies.json` (Active: **`KMI30_PSX_MEEZAN_V2024`**, effective `2024-01-01`, authority: PSX & Meezan Bank Shariah Supervisory Board):

1. **Core Business Screen:** Primary revenue must be Halal.
2. **Interest-Bearing Debt / Total Assets:** `< 37.0%` (strict `<`).
3. **Non-Compliant Investments / Total Assets:** `< 33.0%` (strict `<`).
4. **Non-Compliant Income / Total Revenue:** `< 5.0%` (strict `<`).
5. **Illiquid Assets / Total Assets:** `>= 25.0%` (where Illiquid = Non-Current Assets + Inventory + Stores & Spares).
6. **Market Price vs. Net Liquid Assets per Share (NLAPS):** `Market Price >= (Total Assets - Illiquid Assets - Total Liabilities) / Shares`. Missing inputs yield `INSUFFICIENT_DATA` (never `PASS`).
7. **Islamic Bank Rule:** Full-fledged SBP-supervised Islamic banks (`MEBL`) are exempt from industrial conventional-debt/illiquid screens.
8. **Dividend Purification:** $\text{Purification (PKR)} = \text{Cash Dividend Received} \times (\text{Non-Compliant Income} / \text{Total Revenue})$, rounded only at settlement.

---

## 5. Valuation Engine (PKR Nominal Framework)

### 5.1 Cost of Capital (`WACC` / `CAPM`)
- **Risk-Free Rate ($R_f$):** Dated 10Y Pakistan Investment Bond (PIB) yield (`data/raw/macro/sbp_rates.json`).
- **Equity Risk & Country Risk Premium:** Sourced Damodaran mature ERP + Pakistan sovereign CRP.
- **Equity Beta ($\beta$):** Weekly regression vs. KMI-30 with Blume shrinkage ($\beta_{\text{adj}} = 0.67\beta_{\text{raw}} + 0.33$), alongside **Hamada Bottom-Up Sector Beta** ($\beta_L = \beta_U [1 + (1 - t)(D/E)]$).
- **Cost of Debt ($K_d$):** Observed `Finance Cost / Total Debt` cross-checked against KIBOR + credit spread.
- **WACC Floor & Terminal Growth Cap:** Corporate WACC is floored above sovereign yield; terminal growth $g_\infty$ is hard-capped at `3.5%` (`MAX_TERMINAL_GROWTH = 0.035`).

### 5.2 Multi-Model Valuation & Pakistan Adjustments
- **Multi-Stage FCFF DCF:** 5-year projection with **through-the-cycle margin & CapEx fade** toward 5-to-8-year verified median margins for cyclical sectors (`CEMENT`, `AUTO_ASSEMBLER`, `REFINERY`, `E_AND_P`, `OMC`, `FERTILIZER`, `TEXTILE_COMPOSITE`). Negative/zero FCFF models are marked `INVALID` (weight `0`, never coerced to `0 PKR`).
- **Circular-Debt Haircut:** For energy & utilities (`SSGC`, `PSO`, `HUBC`, `PPL`, `MARI`, `SNGP`), excess `Trade Debts` above sector DSO benchmark incur a transparent haircut per share (`unadjusted_fair_value - circular_debt_haircut_per_share = adjusted_fair_value`).
- **Bank Routing (`MEBL`):** Excludes `DCF_FCFF` & `EV_EBITDA`; blends **Residual Income Model (55%)**, **Justified P/B = `(ROE - g)/(Ke - g)` (30%)**, and **Two-Stage DDM (15%)**.
- **Independent Diagnostics:** Greenwald **Earnings Power Value (EPV)** no-growth floor (`NOPAT / WACC + Cash - Debt - NCI`), bisection **Reverse DCF Implied 5Y Growth**, and **1,000-draw Monte Carlo simulation** (`seed=42`, outputting P10/P25/P50/P75/P90 and conservative entry range `[P10, P25]`).
- **Dispersion Confidence Gate:** Whenever valid valuation models diverge by `> 50%` (`(max - min) / median > 0.50`), `valuation_divergence_warning = true` and `valuation_confidence = LOW`.

---

## 6. Deterministic 8-Pillar Quant Screener

Completely independent from ML, using PSX-calibrated weights (`sum = 1.00`):
- Cash Flow Quality `20%`, Growth `20%`, Value `16%`, Quality `14%`, Momentum `10%`, Balance Sheet Health `7%`, Dividend Sustainability `7%`, Low Volatility `6%`.
- Cross-sectional 5%/95% winsorization with dynamic weight re-normalization when a pillar is unavailable (`null` metrics are never treated as `0`, and unverified/stale stocks sort below verified fresh rows).

---

## 7. Trade-Readiness Gate (`TRADE_READY` vs. `RESEARCH_ONLY`)

Computed deterministically in `backend/app/core.py:evaluate_trade_readiness()` using `data/raw/metadata/psx_market_rules.json` + `data/processed/risk_analytics.json`:

A stock receives **`TRADE_READY`** *if and only if* all 6 gates pass simultaneously:
1. `verified_fresh_filings`: `valuation_status == "VERIFIED"` with no `STALE_PERIOD_FALLBACK` warning.
2. `accounting_gates_passed`: zero blocked scale anomalies on active valuation periods.
3. `price_fresh`: latest price date within `<= 5` calendar days of latest exchange session.
4. `valuation_models_converged`: `valuation_divergence_warning == False` and `valuation_confidence != "LOW"` (`<= 50%` inter-model spread).
5. `liquidity_passed`: `60`-day average daily traded value `>= PKR 25.0M`, `<= 5.0` days to liquidate a `PKR 5M` position at 10% ADV, and free float `>= 10%` (where disclosed).
6. `shariah_determinable`: KMI-30 Shariah compliance record present.

If critical verified statements are missing, status is **`INSUFFICIENT_VERIFIED_DATA`**; otherwise any single failed gate downgrades the stock to **`RESEARCH_ONLY`** with exact itemized reasons and risk flags (`MODEL_DIVERGENCE`, `CIRCULAR_DEBT_EXPOSURE`, `LOW_LIQUIDITY`, `STALE_PRICE`, etc.).

---

## 8. Machine Learning & Portfolio Risk Methodology

See [MODEL_VALIDATION_REPORT.md](file:///c:/FYP2/MODEL_VALIDATION_REPORT.md) for full walk-forward validation, HAC t-stat (`> 2.0`), Deflated Sharpe Ratio (`>= 0.95`), `37.5 bps` PSX transaction costs, `2`-day publication lag, survivorship caveat, and Ledoit-Wolf shrinkage covariance (`CVaR`, drawdown, inverse-volatility position caps).
