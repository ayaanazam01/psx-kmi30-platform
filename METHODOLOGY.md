# PSX KMI-30 Fundamental Intelligence Platform — Methodology & Formula Reference

**Version:** 2.2 (Trade-Readiness Release)  
**Last Updated:** 2026-12-13 (UTC)  
**Universe:** 30 Canonical Current PSX KMI-30 Constituents  
**Regulatory & Accounting Basis:** IFRS / ICAP IAS 12 & IFRIC 21 (Levy vs. Income Tax Split), PSX/Meezan KMI-30 Shariah Methodology (`v2024.1`), PSX Trading Rules (`T+2`, `±10%` Circuit Breakers).

---

## 1. Data Extraction, Number-Origin Rule & Accounting Validation Gates

### 1.1 Number-Origin Rule
Every stored reported financial figure must originate verbatim from either:
1. Native PDF text extracted via coordinate-aware PyMuPDF word/column clustering (`PYMUPDF_COORDS`), with automatic 2-up landscape spread splitting and table-header classification, OR
2. Cleaned 300-DPI OCR (`TESSERACT_OCR_V5`) on scanned filings, subject to strict accounting closure gates.

LLM/vision heuristics never fabricate or originate stored numbers. Missing disclosures remain `null` with an explicit reason code — never `0.0`.

### 1.2 Scale Normalization & Unit Calibration
Statement scale (`1.0` PKR, `1,000.0` Rs '000, `1,000,000.0` Rs millions) is detected from full-page statement headers (`Rupees in '000`, `Rupees in  000`, `Rupees in thousands`, `Rupees in millions`) and cross-checked for intra-filing coherence across BS, PL, and CF statements. Per-share items (`eps_basic`, `eps_diluted`, `dps`) are always stored at `1.0x` PKR/share.

### 1.3 Three-State Accounting Validation Gates
- **Balance Sheet (`BS`):** Requires `|Total Assets - (Total Liabilities + Total Equity)| / |Total Assets| <= 0.1%`, plus `Total Liabilities != Total Assets` (preventing grand-total row collision).
- **Income Statement (`PL`):** Reconciles `Gross Profit`, `PBT`, ICAP `Levy / Final Tax` + `Income Tax`, and `PAT` within `<= 0.5%`, and enforces sign consistency on unbracketed tax expenses (`PBT - |Tax| == PAT`).
- **Cash Flow (`CF`):** Reconciles `Opening Cash + Net Change in Cash == Closing Cash` (or verifies `CFO + CFI + CFF` structure) and guards `depreciation_amortisation` against `EBITDA` subtotal false positives and `>= 60%` PPE scale anomalies.
- **Status Assignment:** `VERIFIED` (all gates pass), `REVIEW_REQUIRED` (minor tolerance/omission), or `REJECTED` (identity failure). Downstream valuations and TTM calculations strictly accept `VERIFIED` (or audited `APPROVED`) statements only.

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
