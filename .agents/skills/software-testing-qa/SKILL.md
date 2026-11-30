---
name: software-testing-qa
description: >-
  Use this skill for designing, implementing, and running automated testing suites (Pytest,
  Vitest, Playwright), financial invariant audits (Balance Sheet equality, Cash Flow reconciliation),
  deterministic test fixtures, static type checking (Mypy, Ruff, ESLint), and data provenance
  verification across the entire PSX KMI-30 platform.
---

# Software Testing & Quality Assurance Skill

This skill defines the verification protocols, test automation architectures, financial invariant assertion suites, and code quality standards for the PSX KMI-30 platform.

In financial software, a bug is not merely a defect—it is an inaccurate valuation, an illegal Shariah classification, or a flawed investment conclusion. **Quality assurance in this project is an active financial audit gate.**

---

## 1. Activation Criteria

### When to Activate
Activate this skill whenever the task involves:
- Writing, executing, or debugging Python backend test suites using `pytest` and `httpx`.
- Writing, executing, or debugging frontend unit and component tests using `vitest` and `@testing-library/react`.
- Creating end-to-end (E2E) browser automation tests using Playwright.
- Writing financial arithmetic invariant tests (e.g., verifying Balance Sheet identity, Cash Flow delta, and retained earnings continuity across all ingested companies).
- Creating clean, deterministic test fixtures and mock datasets independent of any prior legacy files.
- Configuring and executing static analysis, linting, and type checking (`ruff`, `mypy --strict`, `eslint`).
- Auditing the repository for data provenance compliance, lookahead leaks, and zero data fabrication.

### When NOT to Activate
- Do NOT activate for qualitative equity research reports or investment theses $\rightarrow$ Activate `psx-kmi30-equity-research`.
- Do NOT activate for primary PDF OCR or table extraction scripts $\rightarrow$ Activate `financial-data-engineering`.
- Do NOT activate for formulating quantitative valuation formulas or factor algorithms $\rightarrow$ Activate `quantitative-finance`.
- Do NOT activate for database schema migrations or production FastAPI routes $\rightarrow$ Activate `python-data-engineering`.
- Do NOT activate for machine learning model development or feature selection $\rightarrow$ Activate `machine-learning-research`.
- Do NOT activate for building React UI components or Tailwind layouts $\rightarrow$ Activate `full-stack-development`.

---

## 2. The Financial QA Testing Pyramid

```
                ▲
               / \
              /   \
             / E2E \       <-- Playwright: Complete User Flows (Provenance, DCF Sliders)
            / Tests \
           /─────────\
          /   API     \    <-- FastAPI TestClient: HTTP Status, Schemas, Error Envelopes
         / Integration \
        /───────────────\
       /   Domain Unit   \  <-- Valuation Engines, Shariah Screening, Forensic Scores
      /     Algorithms    \
     /─────────────────────\
    /  Financial Invariant  \ <-- Balance Sheet Equality, Cash Flow Delta, No Lookahead
   /       Audit Gate        \
  /───────────────────────────\
```

---

## 3. Financial Invariant & Arithmetic Test Suite

These invariant tests run on all ingested financial statements. Any violation fails the build:

```python
import pytest
from backend.domain.models import FinancialStatement

class TestFinancialInvariants:

    def test_balance_sheet_identity(self, audited_statements: list[FinancialStatement]):
        """
        Verify Total Assets == Total Liabilities + Total Equity
        Tolerance is set to <= 1.0 unit to account solely for published unit rounding.
        """
        for stmt in audited_statements:
            assets = stmt.get_metric("total_assets")
            liabilities = stmt.get_metric("total_liabilities")
            equity = stmt.get_metric("total_equity")

            discrepancy = abs(assets - (liabilities + equity))
            assert discrepancy <= 1.0, (
                f"Balance sheet invariant violated for {stmt.ticker} FY{stmt.fiscal_year}: "
                f"Assets={assets}, Liab+Equity={liabilities + equity}, Discrepancy={discrepancy}"
            )

    def test_cash_flow_continuity(self, audited_statements: list[FinancialStatement]):
        """
        Verify Net Change in Cash == Cash Ending - Cash Beginning
        """
        for stmt in audited_statements:
            cfo = stmt.get_metric("net_cash_cfo")
            cfi = stmt.get_metric("net_cash_cfi")
            cff = stmt.get_metric("net_cash_cff")
            net_change = stmt.get_metric("net_change_in_cash")

            calc_net_change = cfo + cfi + cff
            assert abs(calc_net_change - net_change) <= 1.0, (
                f"Cash flow sum mismatch for {stmt.ticker} FY{stmt.fiscal_year}: "
                f"Calculated={calc_net_change}, Reported={net_change}"
            )

    def test_gross_profit_arithmetic(self, audited_statements: list[FinancialStatement]):
        """
        Verify Gross Profit == Net Turnover - Cost of Sales
        """
        for stmt in audited_statements:
            turnover = stmt.get_metric("turnover_net")
            cost_of_sales = stmt.get_metric("cost_of_sales")
            gross_profit = stmt.get_metric("gross_profit")

            assert abs((turnover - cost_of_sales) - gross_profit) <= 1.0, (
                f"Gross profit mismatch for {stmt.ticker} FY{stmt.fiscal_year}"
            )
```

---

## 4. Quantitative & Shariah Logic Verification

Automated unit tests must assert the boundary conditions of financial algorithms:

### A. Shariah Screening Boundary Tests
```python
from backend.domain.shariah import evaluate_kmi30_compliance

def test_kmi30_debt_to_assets_boundary():
    # Boundary: Exactly 37.0% is non-compliant (< 0.37 required)
    result_pass = evaluate_kmi30_compliance(debt=369_000, total_assets=1_000_000)
    assert result_pass.debt_screen_passed is True

    result_fail = evaluate_kmi30_compliance(debt=370_000, total_assets=1_000_000)
    assert result_fail.debt_screen_passed is False

def test_kmi30_illiquid_assets_boundary():
    # Boundary: > 25.0% required
    result_fail = evaluate_kmi30_compliance(illiquid_assets=250_000, total_assets=1_000_000)
    assert result_fail.illiquid_screen_passed is False

    result_pass = evaluate_kmi30_compliance(illiquid_assets=251_000, total_assets=1_000_000)
    assert result_pass.illiquid_screen_passed is True

def test_dividend_purification_calculation():
    result = evaluate_kmi30_compliance(non_compliant_income=50_000, gross_revenue=2_000_000)
    assert result.purification_factor == pytest.approx(0.025, abs=1e-5)
```

### B. Valuation Monotonicity Tests
```python
from backend.domain.valuation import calculate_dcf_intrinsic_value

def test_dcf_wacc_monotonicity(sample_fcf_forecast):
    """
    Higher discount rates (WACC) must strictly yield lower or equal intrinsic value.
    """
    val_low_wacc = calculate_dcf_intrinsic_value(sample_fcf_forecast, wacc=0.18, terminal_growth=0.03)
    val_high_wacc = calculate_dcf_intrinsic_value(sample_fcf_forecast, wacc=0.24, terminal_growth=0.03)

    assert val_low_wacc.per_share_value > val_high_wacc.per_share_value
```

---

## 5. Temporal Integrity & Anti-Lookahead Audit

A dedicated test suite audits the database for any temporal ordering violations:

```python
from backend.domain.models import FinancialStatement

def test_anti_lookahead_filing_dates(db_session):
    """
    Verify that every financial statement filing_date occurs AFTER the period_end_date.
    Filing date cannot precede fiscal year end.
    """
    violations = (
        db_session.query(FinancialStatement)
        .filter(FinancialStatement.filing_date < FinancialStatement.period_end_date)
        .all()
    )
    assert len(violations) == 0, f"Found {len(violations)} lookahead violations where filing_date < period_end_date."
```

---

## 6. End-to-End (E2E) Testing with Playwright

E2E tests verify the full financial analyst workflow in a headless browser:

```typescript
import { test, expect } from '@playwright/test';

test.describe('Financial Analyst User Journey', () => {
  test('Inspect KMI-30 company, adjust DCF slider, and view provenance', async ({ page }) => {
    await page.goto('http://localhost:5173');

    // 1. Search for company
    await page.fill('input[placeholder*="Search ticker"]', 'LUCK');
    await page.click('text=Lucky Cement');

    // 2. Verify Shariah Badge is visible
    await expect(page.locator('text=Shariah Compliant')).toBeVisible();

    // 3. Click on Reported Revenue to verify Provenance Drawer
    await page.click('[data-testid="metric-turnover_net"]');
    await expect(page.locator('text=Source Document Provenance')).toBeVisible();
    await expect(page.locator('text=SHA-256 Checksum')).toBeVisible();

    // 4. Adjust DCF WACC Slider and assert value update
    const initialValue = await page.locator('[data-testid="intrinsic-value-pkr"]').innerText();
    await page.fill('input[type="range"][name="wacc"]', '24');
    const updatedValue = await page.locator('[data-testid="intrinsic-value-pkr"]').innerText();

    expect(initialValue).not.toEqual(updatedValue);
  });
});
```

---

## 7. Static Code Analysis & Verification Commands

All code in the repository must pass static analysis without errors before merging:

```powershell
# 1. Python Code Formatting & Linting
ruff check backend/ tests/
ruff format --check backend/ tests/

# 2. Strict Type Checking
mypy --strict backend/

# 3. Backend Test Suite with Coverage (minimum 85% requirement)
pytest -v --cov=backend --cov-report=term-missing tests/

# 4. Frontend Type Checking & Tests
cd frontend
npm run type-check
npm run test:run
```

---

## 8. Validation Checklist

Before declaring testing and quality tasks complete:
- [ ] Balance Sheet equality invariant test passes across 100% of ingested statements.
- [ ] Cash flow reconciliation invariant test passes with zero unexplained deviations.
- [ ] Shariah compliance boundary test cases (pass/fail thresholds) are fully covered.
- [ ] Monotonicity tests confirm valuation models behave mathematically as expected.
- [ ] Temporal integrity audit confirms no `filing_date < period_end_date` lookahead violations.
- [ ] No Devin test data, mock CSVs, or legacy snapshots are used; all test fixtures are self-contained and independently generated.
- [ ] Static type checks (`mypy --strict`, TypeScript) and linters exit with zero errors.

