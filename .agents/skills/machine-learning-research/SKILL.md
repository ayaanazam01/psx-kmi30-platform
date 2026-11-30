---
name: machine-learning-research
description: >-
  Use this skill for conducting empirical machine learning research on PSX KMI-30 financial data,
  including walk-forward purged cross-validation, point-in-time feature engineering, leak-free
  training of tabular models (LightGBM, XGBoost, CatBoost, ElasticNet), SHAP interpretability,
  and mandatory benchmarking against fundamental and quantitative baselines.
---

# Machine Learning Research Skill

This skill defines the empirical methodology, statistical hygiene, and experimental governance required when researching and training machine learning models on Pakistan Stock Exchange (PSX) financial data.

In financial markets—and especially in emerging markets with small cross-sections like the KMI-30—the signal-to-noise ratio is extraordinarily low ($SNR < 0.05$). **Machine learning is strictly an assistive research component to test specific hypotheses, never a replacement for verified accounting facts or fundamental valuation.**

---

## 1. Activation Criteria

### When to Activate
Activate this skill whenever the task involves:
- Designing, training, or evaluating predictive or ranking ML models on PSX financial and market data.
- Implementing financial time-series validation protocols: Walk-Forward splits, Purged Group Time Series Split, and Embargoing.
- Engineering point-in-time tabular features from financial statements, valuation metrics, and price series.
- Computing model explainability and feature attributions using TreeSHAP or Permutation Feature Importance.
- Benchmarking ML models against baseline heuristics (e.g., Buy-and-Hold KMI-30, 12M Momentum, Earnings Yield ranking).
- Detecting information leakage, lookahead bias, or data snooping in model training pipelines.

### When NOT to Activate
- Do NOT activate for primary PDF ingestion, OCR, or table parsing $\rightarrow$ Activate `financial-data-engineering`.
- Do NOT activate for classical DCF, WACC, Beneish M-Score, or multi-factor ranking formulas $\rightarrow$ Activate `quantitative-finance`.
- Do NOT activate for production REST API endpoints, database schemas, or ETL loading $\rightarrow$ Activate `python-data-engineering`.
- Do NOT activate for writing company equity research notes or qualitative industry analysis $\rightarrow$ Activate `psx-kmi30-equity-research`.
- Do NOT activate for frontend web development, React components, or UI charts $\rightarrow$ Activate `full-stack-development`.
- Do NOT activate for authoring test runners, fixtures, or unit tests $\rightarrow$ Activate `software-testing-qa`.

---

## 2. Core Principles of Financial ML Hygiene

1. **Fundamental Analysis Precedes ML**: A high ML prediction score is never sufficient evidence of investment merit. If an ML model recommends a company whose primary financial statements show deteriorating cash flows, high debt, or failing Shariah screens, the fundamental reality overrides the model.
2. **Strict Prohibition of Random K-Fold Cross-Validation**: Random shuffling or standard k-fold cross-validation leaks future information into past predictions and creates catastrophic overconfidence. All validation must be temporal.
3. **No Black-Box Deep Learning on Small N**: With only 30 companies in the KMI-30 and quarterly/annual reporting cadences, observations are severely limited. Deep neural networks will severely overfit. Prefer shallow, regularized Gradient Boosted Decision Trees (LightGBM, XGBoost, CatBoost) or regularized linear models (ElasticNet, Ridge).
4. **Clean-Start & No Legacy Artifacts**: Strictly reject any previously trained pickle files, pre-computed embeddings, or legacy model dumps from prior projects or Devin. All models must be trained from scratch within this workspace.

---

## 3. Temporal Validation: Purged & Embargoed Walk-Forward Split

To prevent lookahead leakage and autocorrelation contamination (as formalized by Marcos López de Prado), all models must use the **Purged Group Time Series Split**:

```
Timeline: ──────────────────────────────────────────────────────────►
Fold 1:  [─── Train ───]──[Purge]──[── Val 1 ──]──[Embargo]
Fold 2:  [────── Train ──────]──[Purge]──[── Val 2 ──]──[Embargo]
Fold 3:  [───────── Train ─────────]──[Purge]──[── Val 3 ──]──[Embargo]
Fold 4:  [──────────── Train ────────────]──[Purge]──[── Val 4 ──]
```

### Protocol Mechanics
1. **Walk-Forward Direction**: Training data must strictly precede validation/test data in chronological time.
2. **Purging**: Drop any training observations whose forward-looking return label overlaps into the start of the validation period.
3. **Embargoing**: Apply an embargo window (minimum 30–60 calendar days) immediately following the validation period before starting the next fold, neutralizing the serial correlation of macro shocks (e.g., SBP interest rate decisions, IMF tranches).

```python
import numpy as np
import pandas as pd
from typing import Generator, Tuple

def purged_walk_forward_split(
    df: pd.DataFrame,
    date_col: str,
    train_years: int = 4,
    val_months: int = 12,
    embargo_days: int = 45
) -> Generator[Tuple[np.ndarray, np.ndarray], None, None]:
    """
    Generates temporal train and validation indices with strict purging and embargoing.
    """
    dates = pd.to_datetime(df[date_col]).sort_values().unique()
    start_date = dates[0]
    total_days = (dates[-1] - start_date).days

    step = pd.DateOffset(months=val_months)
    current_val_start = start_date + pd.DateOffset(years=train_years)

    while current_val_start + step <= dates[-1]:
        val_end = current_val_start + step
        train_end = current_val_start - pd.Timedelta(days=1)

        train_idx = df[(df[date_col] >= start_date) & (df[date_col] <= train_end)].index.values
        val_idx = df[(df[date_col] >= current_val_start) & (df[date_col] < val_end)].index.values

        if len(train_idx) > 0 and len(val_idx) > 0:
            yield train_idx, val_idx

        # Advance with embargo
        current_val_start = val_end + pd.Timedelta(days=embargo_days)
```

---

## 4. Target Formulation & Labeling

Never predict raw, unadjusted stock prices. Raw prices are non-stationary and statistically meaningless for machine learning. Instead, construct stationary, cross-sectionally ranked targets:

### Target Options
1. **Benchmark-Adjusted Forward Return**:
   $$Y_{i, t \to t+h} = R_{i, t \to t+h} - R_{\text{KMI-30}, t \to t+h}$$
   Where $h$ is a multi-month holding horizon (e.g., $h = 6 \text{ months}$ or $h = 12 \text{ months}$).
2. **Cross-Sectional Rank Quintile (Classification)**:
   Assign companies at time $t$ into 5 forward performance quintiles ($Q_1 \dots Q_5$), training models to predict whether a company will rank in the top quintile ($Q_5$) versus bottom quintile ($Q_1$).
3. **Triple-Barrier Labeling**:
   Set upper profit-take barrier ($+15\%$), lower stop-loss barrier ($-10\%$), and time horizon barrier ($6\text{ months}$). Label dynamically by which barrier is touched first.

---

## 5. Point-in-Time Feature Engineering

Every feature fed to an ML model must reflect the exact information state on the decision date:

| Feature Category | Candidate Engineered Features | Strict Temporal Safeguard |
| :--- | :--- | :--- |
| **Valuation Multiples** | Earnings Yield ($E/P$), Book-to-Market ($B/P$), Cash Flow Yield ($CFO/EV$) | Price is taken at market close on $t$; financial figures are taken from the latest filed report as of $t$ (using `filing_date`). |
| **Profitability & Quality** | $\text{ROIC}$, Gross Margin, Beneish M-Score, Sloan Accruals, Asset Turnover | Computed strictly on trailing financial reports available prior to $t$. |
| **Momentum & Trend** | 6-Month Momentum ($R_{t-1M} - R_{t-7M}$), Volatility (60-day standard deviation) | Exclude the immediate prior month ($t-1M$) to avoid short-term microstructure reversal. |
| **Macroeconomic State** | SBP Policy Rate, USD/PKR 90-day rate of change, CPI Inflation Rate | Use official SBP release dates; never leak subsequent revisions. |

---

## 6. Mandatory Baselines & Evaluation Metrics

Any proposed ML model must prove statistical and economic superiority over three mandatory baselines on out-of-sample (OOS) data:

```
[Candidate ML Model]
         │
         ├── VS ──► Baseline 1: KMI-30 Buy-and-Hold Market Benchmark
         │
         ├── VS ──► Baseline 2: 12-Month Momentum Factor Strategy
         │
         └── VS ──► Baseline 3: Earnings Yield (Value Factor) Strategy
```

### Out-of-Sample Evaluation Metrics
1. **Information Coefficient (IC)**: Spearman rank correlation between predicted scores and actual forward returns:
   $$\text{IC} = \text{Corr}_{\text{Spearman}}(\hat{y}_{t \to t+h}, y_{t \to t+h})$$
   *(Target: Mean $\text{IC} > 0.05$ with an $\text{IC Information Ratio} = \frac{\text{Mean}(\text{IC})}{\text{Std}(\text{IC})} > 0.5$).*
2. **Top-Minus-Bottom (Long/Short) Spread**: Annualized excess return of the top predicted quintile minus bottom quintile.
3. **Out-of-Sample Sharpe & Sortino Ratios**: Calibrated net of $35\text{ bps}$ transaction costs.

> [!CAUTION]
> If an ML model fails to outperform the simple Earnings Yield or Momentum baseline on risk-adjusted metrics after transaction costs, the model is rejected. Complexity must earn its keep.

---

## 7. Model Interpretability & Governance (SHAP)

Every model output displayed in the platform must provide feature attribution:
1. **TreeSHAP Implementation**: Run SHAP on LightGBM/XGBoost models to produce:
   - Global feature importance (mean absolute SHAP values across all samples).
   - Local explanation (waterfall plot) for each company's individual prediction.
2. **Economic Sanity Check**: Verify that feature attributions align with economic theory. For example, if an ML model associates rising leverage or accelerating accruals with higher predicted returns, flag it for inspection as likely noise overfitting.

---

## 8. Validation Checklist

Before presenting machine learning research results:
- [ ] No random k-fold splits; validation strictly uses Purged Walk-Forward Time Series Split with an embargo window.
- [ ] Target variables are benchmark-adjusted or rank-ordered forward returns (no raw prices).
- [ ] Features are computed strictly point-in-time using verified filing dates.
- [ ] Model is benchmarked against Buy-and-Hold, 12M Momentum, and Value baselines.
- [ ] Transaction costs ($35\text{--}50\text{ bps}$) are deducted from performance calculations.
- [ ] SHAP values are computed and verified for economic plausibility.
- [ ] Zero reliance on Devin legacy code, pickled artifacts, or pre-computed models.

