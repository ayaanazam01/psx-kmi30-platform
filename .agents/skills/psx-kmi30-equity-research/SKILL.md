---
name: psx-kmi30-equity-research
description: >-
  Use this skill for conducting fundamental equity research, business model analysis,
  sector-specific competitive evaluations, Shariah compliance verification under KMI-30
  screening criteria, qualitative earnings quality reviews, and defensible investment thesis
  synthesis on Pakistan Stock Exchange (PSX) companies.
---

# PSX KMI-30 Equity Research Skill

This skill guides rigorous, institutional-grade equity research and fundamental investment analysis for companies listed on the Pakistan Stock Exchange (PSX), with dedicated expertise in the KMI-30 (KSE-Meezan Islamic Index) constituent universe.

All research must be grounded strictly in verified primary source documents, transparent valuation assumptions, and sector-aware reality.

---

## 1. Activation Criteria

### When to Activate
Activate this skill whenever the task involves:
- Evaluating the fundamental business quality, competitive position (economic moat), or operational performance of a PSX-listed company.
- Verifying or auditing Shariah compliance against official KMI-30 / Meezan Bank screening criteria.
- Analyzing sector-specific industry dynamics, regulatory impacts, and macroeconomic transmission mechanisms in Pakistan (e.g., SBP policy rates, circular debt, currency devaluation, IMF reviews, commodity price cycles).
- Formulating qualitative investment theses, risk assessments, or bear/base/bull valuation cases.
- Writing or reviewing comprehensive institutional equity research reports, company profiles, or initiation notes.
- Stress-testing corporate earnings quality against accounting anomalies, deferred taxation, and cash flow divergence.

### When NOT to Activate
- Do NOT activate for raw PDF document ingestion, OCR parsing, or table extraction $\rightarrow$ Activate `financial-data-engineering`.
- Do NOT activate for statistical discount rate estimation, factor calculation, or financial math implementation $\rightarrow$ Activate `quantitative-finance`.
- Do NOT activate for database schema design, pipeline execution, or backend API code $\rightarrow$ Activate `python-data-engineering`.
- Do NOT activate for training machine learning models or statistical feature selection $\rightarrow$ Activate `machine-learning-research`.
- Do NOT activate for building web UI components, charts, or pages $\rightarrow$ Activate `full-stack-development`.
- Do NOT activate for test automation scripts or software verification $\rightarrow$ Activate `software-testing-qa`.

---

## 2. KMI-30 Shariah Screening Framework

Any equity research conducted under this skill must evaluate and document compliance with the six core Shariah screening criteria established by the Meezan Bank / PSX KMI Index Technical Committee:

| # | Screening Criterion | PSX KMI-30 Threshold | Calculation / Methodological Detail |
|---|----------------------|-----------------------|-------------------------------------|
| 1 | **Core Business Activity** | $100\%$ Halal | Core operations must be permissible. Conventional banking, conventional insurance, alcohol, tobacco, gambling, adult entertainment, and pork-related activities are strictly disqualified. |
| 2 | **Debt to Total Assets** | $< 37\%$ | $\frac{\text{Total Interest-Bearing Debt}}{\text{Total Assets}} < 0.37$. Includes short-term and long-term interest-bearing loans, leases, and debt securities. Excludes non-interest-bearing trade credit and Islamic debt (Sukuk, Diminishing Musharakah). |
| 3 | **Non-Compliant Investments to Total Assets** | $< 33\%$ | $\frac{\text{Conventional Financial Assets}}{\text{Total Assets}} < 0.33$. Includes investments in conventional fixed-income securities, commercial paper, conventional bank deposits, and shares of non-compliant companies. |
| 4 | **Non-Compliant Income to Gross Revenue** | $< 5\%$ | $\frac{\text{Interest \& Non-Compliant Income}}{\text{Gross Revenue}} < 0.05$. Non-operating interest income must be quantified for dividend purification. |
| 5 | **Illiquid Assets to Total Assets** | $> 25\%$ | $\frac{\text{Illiquid Assets}}{\text{Total Assets}} > 0.25$. Illiquid assets include Property, Plant \& Equipment (PPE), biological assets, capital work-in-progress, and intangible assets. Cash, receivables, and marketable securities are considered liquid. |
| 6 | **Share Price vs. Net Liquid Assets** | Price $>$ NLAPS | Market Price per Share must exceed Net Liquid Assets per Share (NLAPS): $\text{NLAPS} = \frac{\text{Total Assets} - \text{Illiquid Assets} - \text{Total Liabilities}}{\text{Total Shares Outstanding}}$. |

> [!IMPORTANT]
> **Dividend Purification Requirement**: If a compliant company earns non-permissible interest income ($<5\%$), the analyst must compute the exact purification percentage per share:
> $$\text{Purification Factor} = \frac{\text{Total Non-Compliant Income}}{\text{Gross Revenue}}$$
> This percentage of any received dividend must be earmarked for charity.

---

## 3. PSX Sector-Specific Research Playbooks

Equity analysts must apply industry-specific mental models tailored to the Pakistani corporate landscape:

### A. Oil & Gas Exploration & Production (E&P)
- **Key Tickers**: OGDC, PPL, MARI.
- **Key Dynamics**:
  - Exposure to the government circular debt crisis (delayed receivables from SNGPL, SSGC, and refinery offtakers).
  - International oil price (Brent) linkage versus domestic wellhead gas price policies (Petroleum Policy 2012, indigenous gas vs. imported RLNG pricing).
  - Depletion rate of legacy fields (Sui, Qadirpur) vs. reserve replacement ratio (RRR) and exploration success rates.
  - Significant PKR devaluation windfall gains (dollar-indexed contracts with local currency operational costs).

### B. Fertilizer
- **Key Tickers**: ENGRO (Holdings), FFC, EFERT, FATIMA.
- **Key Dynamics**:
  - Feedstock gas allocation and pricing disparities: Mari network (concessionary/fixed pricing) vs. SNGPL/SSGC network.
  - Cash-flow impact of massive government subsidy receivables and sales tax refund backlogs.
  - High dividend payout capacity supported by steady domestic agronomic demand; monitoring debt servicing when interest rates spike.
  - Capital allocation into diversified sectors (energy, telecom infrastructure, chemicals).

### C. Cement
- **Key Tickers**: LUCK, MLCF, DGKC, CHCC, ACPL.
- **Key Dynamics**:
  - Domestic dispatch volumes (linked to PSDP government infrastructure spending and private housing) vs. seaborne export realization.
  - Fuel mix sensitivity: imported Afghan/South African coal vs. local petcoke vs. captive alternative energy (waste heat recovery, solar).
  - Industry pricing discipline and capacity utilization cycles; heavy operating leverage and debt servicing sensitivity during policy rate tightening.

### D. Power Generation & Distribution (IPPs)
- **Key Tickers**: HUBCO, KAPCO, NCPL, NPL.
- **Key Dynamics**:
  - Sovereign guarantees (Power Purchase Agreements) backed by the Government of Pakistan.
  - Circular debt buildup and trade receivable aging; dependence on irregular government circular debt settlement tranches.
  - USD/PKR indexation in capacity purchase price (CPP) formulas protecting equity returns against currency erosion.

### E. Technology & Communication
- **Key Tickers**: SYS, TRG, AIRLINK, PTCL.
- **Key Dynamics**:
  - Dollar-denominated export revenues (offshore software engineering) providing natural hedge against domestic inflation and rupee depreciation.
  - Key cost driver: IT talent retention and dollar-pegged employee compensation.
  - Evaluation of organic revenue expansion vs. acquisition-driven inorganic growth.

---

## 4. End-to-End Equity Research Workflow

```
[Primary Statement Verification]
             │
             ▼
[Shariah Compliance Audit] ─── Fail ───► Flag Non-Compliant & Note Disqualification
             │
            Pass
             ▼
[Macroeconomic & Sector Contextualization]
             │
             ▼
[Moat & Capital Allocation Evaluation]
             │
             ▼
[Earnings Quality & Cash Flow Audit]
             │
             ▼
[Valuation Synthesis & Margin of Safety]
             │
             ▼
[Bear/Base/Bull Thesis & Disconfirmation Analysis]
```

### Step 1: Primary Statement Verification
- Confirm that normalized financial statements were produced by `financial-data-engineering` from verified primary annual reports (Form A/B, audited accounts).
- Verify company ticker, fiscal year-end (e.g., June 30 for most manufacturing vs. December 31 for banks and select conglomerates), and consolidation status (Unconsolidated vs. Consolidated).

### Step 2: Shariah Compliance Audit
- Execute the 6-step KMI-30 screening test using audited balance sheet values and trailing twelve-month (TTM) revenues.
- If any threshold is breached, document the exact failing metric, historical compliance trajectory, and remediation prospects.

### Step 3: Macroeconomic & Sector Contextualization
- Benchmark company performance against domestic indicators: SBP policy rate, headline CPI, USD/PKR exchange rate, current account balance, and sector regulatory actions (NEPRA, OGRA, DRAP).
- Evaluate pricing power: Can the business pass cost inflation to consumers without sacrificing volume?

### Step 4: Business Model & Economic Moat Analysis
- Evaluate competitive advantages: Cost leadership, network effects, intangible assets (patents, brand equity, government licenses), and switching costs.
- Scrutinize management's capital allocation track record over 3–5 years: Return on Invested Capital ($\text{ROIC}$) vs. Weighted Average Cost of Capital ($\text{WACC}$), capex efficiency, working capital discipline, dividend sustainability, and share buybacks.

### Step 5: Earnings Quality & Cash Flow Reality Check
- Compare Net Income against Cash Flow from Operations (CFO). Persistent divergence where Net Income $\gg$ CFO signals aggressive revenue recognition or ballooning uncollected receivables (e.g., circular debt).
- Check one-off non-operating items: foreign exchange gains/losses, government subsidies, revaluation gains on investment properties, and provisions.
- Inspect note disclosures for contingent liabilities, pending tax litigations, and related-party transactions.

### Step 6: Valuation Synthesis & Margin of Safety
- Synthesize intrinsic value estimates received from `quantitative-finance` (DCF, DDM, SOTP, asset replacement value).
- Reject superficial valuation multiples in isolation (e.g., do not declare an E&P company cheap at $2.5\times \text{P/E}$ without discounting unpaid circular debt receivables).
- Require a minimum **Margin of Safety** of at least $25\text{--}35\%$ below conservative intrinsic value before assigning an "Attractively Valued" rating.

### Step 7: Disconfirmation & Pre-Mortem Analysis
- State explicitly: **"What would invalidate this investment thesis?"**
- Detail potential structural risks: sudden regulatory price caps, prolonged interest rate spikes, sharp currency shocks, key management departures, or catastrophic loss of raw material supply.

---

## 5. Deliverable Standards: Institutional Research Note

Every equity research note generated must follow this canonical structure:

1. **Header & Metadata**: Company Name, PSX Ticker, Current Share Price (PKR), Market Cap, Sector, Fiscal Year, Recommendation (e.g., Outperform / Neutral / Underperform / Insufficient Data), Intrinsic Value Estimate (PKR), Margin of Safety (\%).
2. **KMI-30 Shariah Scorecard**: Exact figures for the 6 criteria with pass/fail indicators and purification factor.
3. **Executive Summary & Core Thesis**: 3 key fundamental drivers supporting the conclusion.
4. **Sector & Competitive Analysis**: Market share, competitive moats, pricing power, and regulatory dynamics.
5. **Financial Performance & Accounting Review**: Revenue growth, margin progression, ROE/ROIC breakdown, and working capital cycle.
6. **Earnings Quality & Cash Flow Audit**: CFO-to-EBITDA ratio, accrual quality, and receivable aging analysis.
7. **Valuation Architecture**: Multi-scenario valuation table (Bear, Base, Bull) with stated assumptions (cost of equity, terminal growth rate).
8. **Key Investment Risks & Pre-Mortem**: Explicit disconfirmation triggers and macro vulnerability.
9. **Data Provenance & Source Citations**: Direct references to primary annual reports, page numbers, and release dates.

---

## 6. Validation Checklist

Before finalizing any equity research output, confirm:
- [ ] No data, code, or inferences originate from prior unverified projects or Devin-generated files.
- [ ] Company fiscal year-end and consolidation scope (Consolidated vs Unconsolidated) are clearly specified.
- [ ] All 6 KMI-30 Shariah screening ratios are explicitly calculated with transparent formulas.
- [ ] Dividend purification factor is calculated whenever non-compliant income $> 0$.
- [ ] Cash flow conversion (CFO / Net Income) has been audited for non-cash earnings inflation.
- [ ] Working capital and receivable delays (specifically circular debt where applicable) are accounted for in valuation.
- [ ] Intrinsic value assumptions (cost of equity, growth rates) reflect Pakistan sovereign risk and SBP policy rate realities.
- [ ] An explicit pre-mortem / disconfirmation section is present.
- [ ] Findings cite primary report page numbers and audited note disclosures.

