---
name: financial-data-engineering
description: >-
  Use this skill for acquiring, ingesting, OCR-extracting, tabular parsing, standardizing,
  and validating primary-source corporate financial statements (Balance Sheet, Income Statement,
  Cash Flow, Notes) from PSX annual and quarterly PDF reports into an immutable, audit-trailed
  standardized chart of accounts with strict cryptographic provenance.
---

# Financial Data Engineering Skill

This skill defines the technical and domain standards for processing primary financial documents (audited annual reports, quarterly filings, PUCAR notices) of Pakistan Stock Exchange (PSX) companies into validated, audit-ready financial datasets.

Financial accuracy, zero-hallucination tolerance, complete data provenance, and immutable audit trails are the uncompromising tenets of this skill.

---

## 1. Activation Criteria

### When to Activate
Activate this skill whenever the task involves:
- Ingesting newly obtained PSX company PDF reports, quarterly accounts, or investor disclosures into the project workspace.
- Performing PDF text extraction, OCR preprocessing (Tesseract / pdfplumber / PyMuPDF), and tabular financial extraction.
- Parsing and mapping raw company line items to a standardized Chart of Accounts (COA) / financial taxonomy.
- Extracting specialized disclosures from financial notes (e.g., conventional debt vs. Islamic financing, interest income breakdown, tax contingencies, circular debt receivables).
- Auditing financial arithmetic invariants (Balance sheet reconciliation, cash flow equation, retained earnings roll-forward).
- Enforcing cryptographic data lineage (SHA-256 document hashing, bounding-box coordinates, page number citations).
- Handling accounting restatements, fiscal year-end alignments (e.g., June 30 vs. December 31), and consolidation tiers (Unconsolidated vs. Consolidated).

### When NOT to Activate
- Do NOT activate for general database engine optimization, SQL table indexes, or API route coding $\rightarrow$ Activate `python-data-engineering`.
- Do NOT activate for computing quantitative valuation models (DCF/DDM) or risk-adjusted metrics $\rightarrow$ Activate `quantitative-finance`.
- Do NOT activate for qualitative investment thesis generation or competitive moat analysis $\rightarrow$ Activate `psx-kmi30-equity-research`.
- Do NOT activate for building predictive ML models or feature engineering pipelines $\rightarrow$ Activate `machine-learning-research`.
- Do NOT activate for frontend UI presentation or charts $\rightarrow$ Activate `full-stack-development`.
- Do NOT activate for end-to-end web testing or UI test automation $\rightarrow$ Activate `software-testing-qa`.

---

## 2. Ingestion & Provenance Architecture

```
[Primary PDF Acquisition: data/inbox/ or data/raw/]
                        │
                        ▼
       [Compute SHA-256 Cryptographic Hash]
                        │
                        ▼
      [Document Classification & Metadata Tagging]
       (Ticker, Period, Fiscal Year-End, Consolidated)
                        │
                        ▼
    [Geometric PDF Parsing & Preprocessed OCR Engine]
                        │
                        ▼
      [Raw Table Extraction & Grid Reconstruction]
                        │
                        ▼
    [Standardized Chart of Accounts (COA) Mapping]
                        │
                        ▼
      [Strict Financial Invariant Validation Gate]
      (Assets = Liab + Equity, Cash Flow delta = ΔCash)
                        │
        ┌───────────────┴───────────────┐
      Pass                             Fail
        ▼                                ▼
[Persist Validated JSON/Parquet]    [Quarantine in audit_queue.json]
```

### Immutable Storage Rules
1. **Raw Document Sanctity**: Newly downloaded or supplied source documents must be stored in `data/raw/<TICKER>/<YEAR>/` and marked read-only.
2. **Never Overwrite**: Processing never modifies original files. All extractions produce separate derived artifacts under `data/processed/` or `data/staging/`.
3. **Cryptographic Checksum**: Compute and record the SHA-256 hash of every source file upon intake:
   ```python
   import hashlib

   def compute_sha256(filepath: str) -> str:
       hasher = hashlib.sha256()
       with open(filepath, "rb") as f:
           for chunk in iter(lambda: f.read(65536), b""):
               hasher.update(chunk)
       return hasher.hexdigest()
   ```
4. **Clean-Start Mandate**: Strictly forbid importing or referencing any prior Devin-generated CSVs, extracted OCR dumps, or old project artifacts. All data must originate from verified source documents processed inside this workspace.

---

## 3. Financial Table Extraction & OCR Standards

### A. Format Nuances in Pakistani Financial Statements
Financial statements filed with the PSX and SECP present specific structural quirks that extraction logic must handle:
- **Reporting Units**: Values are almost universally expressed in **"Rupees in '000"** (thousands) or **"Rupees in '000,000"** (millions). The extraction parser must detect and explicitly preserve the `reporting_unit` multiplier ($10^3$ or $10^6$) without premature truncation.
- **Negative Numbers**: Negative values are denoted by parentheses: `(452,190)` $\rightarrow -452190$. Never misinterpret parentheses as footnotes or zeroes.
- **Multi-Year Comparisons**: Standard statements display two columns: current fiscal year and restated prior fiscal year (e.g., `2024` and `2023`). Extractions must capture both and compare against previously extracted prior-year figures to flag restatements.
- **Note References**: Each statement row contains a `Note` column linking to the detailed explanatory notes (e.g., Note 19: Long-Term Borrowings). The parser must retain this note pointer as a first-class relational field.

### B. Extraction Pipeline Rules
1. **Primary Mode (Digital PDFs)**: Use vector-based text extraction (`PyMuPDF` / `fitz`, `pdfplumber`) to retrieve precise character coordinates, bounding boxes, and font properties.
2. **Fallback Mode (Scanned PDFs)**: When digital text streams are absent, trigger image extraction and preprocessing:
   - Convert pages to high-resolution TIFF/PNG ($300\text{--}400 \text{ DPI}$).
   - Apply grayscale conversion, deskewing, and adaptive Otsu thresholding before OCR.
   - Run Tesseract with page segmentation mode optimized for tables (`--psm 6` or `--psm 4`).
3. **Coordinate-Level Provenance**: Every extracted cell must be structured as an atomic entity with complete lineage:
   ```json
   {
     "metric_id": "bs_total_assets",
     "raw_label": "TOTAL ASSETS",
     "standard_label": "Total Assets",
     "value": 142850340,
     "unit": "PKR_thousands",
     "multiplier": 1000,
     "normalized_value_pkr": 142850340000,
     "source_metadata": {
       "file_name": "LUCK_Annual_Report_2024.pdf",
       "file_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
       "page_number": 88,
       "table_bbox": [54.2, 120.4, 540.8, 710.1],
       "note_reference": "Note 18",
       "extracted_at_utc": "2026-11-14T17:30:00Z"
     }
   }
   ```

---

## 4. Standardized Chart of Accounts (COA) Taxonomy

Every company's unique chart of accounts must be mapped deterministically to this canonical PSX taxonomy:

### 1. Statement of Financial Position (Balance Sheet)
- **Non-Current Assets**: Property, Plant & Equipment (PPE), Capital Work in Progress (CWIP), Right-of-Use Assets, Intangibles, Long-Term Investments, Long-Term Loans & Advances, Long-Term Deposits.
- **Current Assets**: Stores, Spares & Loose Tools, Stock-in-Trade (Inventory), Trade Debts (Accounts Receivable), Loans, Advances & Prepayments, Other Receivables (including government subsidies & tax refunds), Short-Term Investments, Cash & Bank Balances.
- **Equity**: Share Capital (Issued, Subscribed & Paid-Up), Capital Reserves (Share Premium), Revenue Reserves (General Reserves, Unappropriated Profit), Non-Controlling Interest.
- **Non-Current Liabilities**: Long-Term Financing (Conventional), Long-Term Financing (Islamic / Diminishing Musharakah / Sukuk), Lease Liabilities, Deferred Taxation, Deferred Liabilities / Employee Benefits.
- **Current Liabilities**: Trade & Other Payables, Unclaimed Dividends, Accrued Interest / Markup, Short-Term Borrowings (Conventional), Short-Term Borrowings (Islamic), Current Maturity of Long-Term Liabilities, Provision for Taxation.

### 2. Statement of Profit or Loss (Income Statement)
- `turnover_gross`: Gross Revenue / Sales.
- `sales_tax_excise`: Sales Tax, Federal Excise Duty, Commissions/Discounts.
- `turnover_net`: Net Sales / Revenue.
- `cost_of_sales`: Cost of Sales / Production.
- `gross_profit`: $\text{turnover\_net} - \text{cost\_of\_sales}$.
- `distribution_cost`: Selling and Distribution Expenses.
- `administrative_expenses`: General and Administrative Expenses.
- `other_operating_expenses`: Workers' Profit Participation Fund (WPPF), Workers' Welfare Fund (WWF), Auditor Remuneration.
- `other_income`: Dividend Income, Non-Financial Gains, Return on Bank Deposits, Government Grants.
- `operating_profit_ebit`: Operating Profit before Finance Costs.
- `finance_cost`: Conventional Interest/Mark-up, Islamic Financing Costs, Bank Charges, Exchange Loss on Foreign Currency Debt.
- `profit_before_tax_pbt`: $\text{EBIT} - \text{finance\_cost} + \text{Share of Profit from Associates}$.
- `taxation`: Current Tax, Prior Year Tax, Deferred Tax Charge / (Credit).
- `profit_after_tax_pat`: Net Profit / Profit for the Year.
- `eps_basic`: Basic Earnings Per Share (PKR).
- `eps_diluted`: Diluted Earnings Per Share (PKR).

### 3. Statement of Cash Flows
- `cfo_before_working_capital`: Cash Generated from Operations before WC changes.
- `working_capital_changes`: Cash flow impact of inventory, receivables, and payables.
- `cash_generated_from_operations`: Operating cash after working capital.
- `finance_cost_paid`: Mark-up/Interest actually paid in cash.
- `taxes_paid`: Income taxes paid in cash.
- `net_cash_cfo`: Net Cash Flow from Operating Activities.
- `capex_purchase_ppe`: Capital expenditure / Additions to PPE and CWIP.
- `net_cash_cfi`: Net Cash Flow from Investing Activities.
- `dividends_paid`: Cash dividends distributed to shareholders.
- `net_debt_change`: Proceeds / (Repayments) of long-term and short-term debt.
- `net_cash_cff`: Net Cash Flow from Financing Activities.
- `net_change_in_cash`: $\text{CFO} + \text{CFI} + \text{CFF}$.
- `cash_beginning`: Cash & Cash Equivalents at Beginning of Year.
- `cash_ending`: Cash & Cash Equivalents at End of Year.

---

## 5. Strict Financial Invariant Validation Gate

Before any extracted financial statement is loaded into staging or analytical datastores, it must pass these programmatic validation gates. A failure halts the pipeline and routes the record to the human audit queue:

### Gate 1: Balance Sheet Equality
$$\left| \text{Total Assets} - (\text{Total Liabilities} + \text{Total Equity}) \right| \le 1.0$$
*(Allowing a maximum discrepancy of $1.0$ due strictly to rounding in published thousands/millions).*

### Gate 2: Cash Flow Statement Continuity
$$\left| (\text{Cash Ending} - \text{Cash Beginning}) - \text{Net Change in Cash} \right| \le 1.0$$

### Gate 3: Gross Profit & Operating Profit Arithmetic
$$\left| \text{Gross Profit} - (\text{Net Turnover} - \text{Cost of Sales}) \right| \le 1.0$$
$$\left| \text{Profit Before Tax} - (\text{Operating Profit} - \text{Finance Cost} \pm \text{Other Items}) \right| \le 1.0$$

### Gate 4: Retained Earnings Roll-Forward
$$\text{Equity}_{t} = \text{Equity}_{t-1} + \text{PAT}_{t} - \text{Dividends Declared}_{t} \pm \text{OCI}_{t} \pm \text{Capital Changes}_{t}$$
Any unexplained deviation must be flagged with a requirement to audit the Statement of Changes in Equity.

---

## 6. Zero Data Fabrication & Missingness Protocol

1. **Explicit Nulls**: If a company does not report a metric or an entire statement is missing for a given year, store `null` (or `None`). **Never fill missing values with zero ($0$), never linearly interpolate, and never invent estimates.**
2. **Audit Quarantine**: Any extraction failure, unmapped account label, or invariant breakdown must generate an entry in `data/quarantine/extraction_errors.json` containing:
   - Document path and SHA-256 hash.
   - Expected invariant vs. calculated discrepancy.
   - Specific row labels and page coordinates where extraction diverged.
3. **No Secondary Synthesis**: Do not substitute Wikipedia, third-party blog numbers, or prior unverified databases. Only audited financial filings from company investor relations or PSX portals are valid.

---

## 7. Validation Checklist

Before promoting extracted financial data to analytical consumption:
- [ ] Source document SHA-256 hash is computed and verified against repository records.
- [ ] Reporting unit multiplier ($10^3$ or $10^6$) has been identified and correctly applied.
- [ ] Negative values formatted as parentheses are parsed to standard negative floats.
- [ ] Every extracted field has traceable metadata (page number, bounding box, table index).
- [ ] Balance Sheet equality ($\text{Assets} = \text{Liabilities} + \text{Equity}$) passes within $\le 1.0$ rounding tolerance.
- [ ] Cash flow delta matches balance sheet cash account delta.
- [ ] Notes for interest-bearing debt, non-compliant income, and receivables are extracted.
- [ ] Zero missing values are imputed or defaulted to zero.
- [ ] Data is stored under `data/processed/` with complete versioning.

