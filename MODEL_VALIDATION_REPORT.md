# PSX KMI-30 Machine Learning Model Validation & Portfolio Risk Report

**Generated:** 2026-12-13 (UTC)  
**Pipeline Module:** `backend/app/services/ml_pipeline.py`  
**Persisted Artifacts:** `data/processed/ml_experiment_results.json`, `data/processed/risk_analytics.json`  
**Overall ML Promotion Status:** **`EXPLORATORY`** *(Promotion Gate NOT Met — Never Overrides Deterministic Valuation)*

---

## 1. Reality Check & Survivorship-Bias Disclosure

> **Survivorship-Bias Caveat:** All experiments are evaluated on the **30 current KMI-30 constituents** (`data/raw/metadata/KMI30_HISTORICAL_MEMBERSHIP.csv` documents official PSX 2020–2026 semi-annual index recompositions). Backtesting current index members backwards introduces survivorship bias. Furthermore, `N = 30` stocks over `~4.5` years (`17` quarterly cross-sectional signal dates, `504` stock-quarter observations) is a small cross-section where nonlinear models easily overfit. Accordingly, the platform enforces an automated statistical promotion gate and strictly labels ML outputs as **Decision-Support Research Only**.

---

## 2. Leakage Audit (Stage 0.5) & Remediation (Stage 6.1)

Every leakage defect identified during the Stage 0.5 audit was eliminated prior to this evaluation:

| # | Stage 0.5 Defect | Stage 6.1 Fix Verified |
|---|---|---|
| 1 | Historical unadjusted `close * current_shares` split distortion (e.g., `LUCK` 5-for-1 split) | Market capitalization uses split/dividend-adjusted price (`adjusted_close_pkr * shares_outstanding`) |
| 2 | Zero same-day publication lag (`filing_date <= signal_date`) risked after-hours PUCARS look-ahead | Enforced **`PUBLICATION_SAFE_LAG_DAYS = 2`** (`publication_date + 2d <= signal_date`) |
| 3 | Fold-isolated preprocessing verification | `SimpleImputer(strategy="median")` + `StandardScaler()` strictly inside scikit-learn `Pipeline`, fitted on `X_train` per fold only; cross-sectional 5%/95% winsorization computed strictly within each single `signal_date` |
| 4 | Underestimated transaction costs (`35 bps`) | Updated to **`37.5 bps` (`0.00375`)** verified PSX round-trip explicit cost (brokerage + provincial sales tax + CDC/SECP fees per `psx_market_rules.json`) |
| 5 | Ad-hoc promotion rule without autocorrelation / multiple-testing controls | Replaced with config-driven **`PROMOTION_GATE_CONFIG`**: `n_samples >= 80`, **Newey-West HAC `t-stat > 2.0`**, **Bailey–López de Prado Deflated Sharpe Ratio (`DSR >= 0.95`)**, beat all 4 baselines net of costs, and positive IC in both chronological sub-periods |

---

## 3. Experimental Setup

- **Target:** Forward `63`-trading-day (~1 quarter) split/dividend-adjusted excess return relative to the KMI-30 cross-sectional median (`fwd_excess_return_63d`).
- **Validation Scheme:** Expanding-window **Purged Walk-Forward Cross-Validation** (`12` out-of-sample folds from `2023-10-28` through `2026-07-25`, `95`-day horizon purge + `45`-day embargo gap = `140` calendar days between train cutoff and test date).
- **Feature Universe (`17` point-in-time features):**
  - Core Fundamentals & Market (`10`): `earnings_yield`, `book_to_price`, `roe`, `net_margin`, `debt_to_equity`, `cfo_to_net_income`, `revenue_growth_yoy`, `momentum_6m`, `momentum_12m`, `volatility_6m`.
  - Quarterly Momentum, 8-Year Cycle & Circular-Debt (`7`): `qtr_revenue_growth_yoy`, `qtr_eps_acceleration`, `seq_ebit_margin_expansion`, `roe_vs_cycle_median`, `ebit_margin_vs_cycle_median`, `dso_days`, `fcf_to_pat_conversion`.

---

## 4. Mandatory Baselines vs. ML Models (Out-of-Sample, Net of 37.5 bps PSX Costs)

### 4.1 Mandatory Simple Baselines (Identical 12 OOS Folds)

| Baseline Strategy | OOS Net Annualized Sharpe |
|---|---:|
| **Momentum 12M (Top Tercile)** *(Best Baseline)* | **1.5995** |
| Equal-Weight KMI-30 | 1.4236 |
| Quality–Value Composite (50% EY + 50% ROE Rank) | 1.3360 |
| Trailing Earnings Yield (Top Tercile) | 1.2386 |

### 4.2 ML Model Comparison & Promotion Gate Verdicts

| Model | Mean Spearman IC | IC IR | HAC t-stat (Req `> 2.0`) | Sub-Period ICs (`[1st Half, 2nd Half]`) | Hit Rate | Top-Decile Spread | OOS RMSE | Net Sharpe (vs `1.5995`) | DSR Prob (Req `>= 0.95`) | Promotion Verdict |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---|
| **XGBRegressor** | `+0.0099` | `+0.0445` | **`+0.1933`** *(FAIL)* | `[-0.0130, +0.0327]` *(FAIL)* | `52.22%` | `+9.47%` | `0.2659` | **`1.7152`** *(Beat)* | `0.9373` *(FAIL)* | **`EXPLORATORY`** |
| **ElasticNet** | `-0.0111` | `-0.0637` | `-0.2502` *(FAIL)* | `[+0.0157, -0.0378]` *(FAIL)* | `50.00%` | `+8.96%` | `0.2952` | `1.5427` *(Trail)* | `0.9070` *(FAIL)* | **`DISABLED`** |
| **RidgeRegressor** | `-0.0212` | `-0.1472` | `-0.5791` *(FAIL)* | `[-0.0072, -0.0352]` *(FAIL)* | `48.89%` | `+3.81%` | `0.3207` | `1.4896` *(Trail)* | `0.8952` *(FAIL)* | **`DISABLED`** |
| **RandomForest** | `-0.0231` | `-0.1646` | `-0.8153` *(FAIL)* | `[-0.0248, -0.0214]` *(FAIL)* | `51.11%` | `+9.17%` | `0.2678` | `1.4337` *(Trail)* | `0.8814` *(FAIL)* | **`DISABLED`** |

### 4.3 Before (5Y Annual, 10 Features, `n=455`) vs. After (8Y Annual + Quarterly, 17 Features, `n=504`)

| Model | Before Mean IC | After Mean IC | Before Net Sharpe | After Net Sharpe |
|---|---:|---:|---:|---:|
| `XGBRegressor` | `-0.0173` | **`+0.0099`** | `1.0165` | **`1.7152`** |
| `ElasticNet` | `-0.0098` | `-0.0111` | `1.2412` | `1.5427` |
| `RidgeRegressor` | `-0.0405` | `-0.0212` | `1.2222` | `1.4896` |
| `RandomForest` | `-0.0696` | `-0.0231` | `0.9794` | `1.4337` |

**Honest Interpretation:** Adding expanded 8-year cyclical history and verified quarterly filings improved `XGBRegressor` from `-0.0173` IC / `1.0165` Sharpe to `+0.0099` IC / `1.7152` Sharpe (outperforming all four baselines on raw top-tercile Net Sharpe). **However**, rank correlation remains statistically indistinguishable from zero (`HAC t-stat = +0.19 < 2.0`), sub-period stability fails (`-0.0130` in Folds 1–6 vs `+0.0327` in Folds 7–12), and the Deflated Sharpe Ratio (`0.9373`) sits below the `0.95` multiple-testing threshold. Therefore, the automated promotion gate strictly holds `XGBRegressor` at **`EXPLORATORY`** and disables all three other models (`DISABLED`).

### 4.4 Top XGBRegressor Feature Attribution (TreeSHAP Mean `|SHAP|`)

| Rank | Feature | Mean `|SHAP|` | Permutation Importance |
|---:|---|---:|---:|
| 1 | `book_to_price` | `0.01077` | `+0.01529` |
| 2 | `momentum_6m` | `0.00953` | `+0.00530` |
| 3 | `volatility_6m` | `0.00931` | `-0.02489` |
| 4 | `cfo_to_net_income` | `0.00928` | `+0.09554` |
| 5 | `net_margin` | `0.00870` | `+0.02816` |
| 6 | `revenue_growth_yoy` | `0.00723` | `+0.00101` |
| 7 | `momentum_12m` | `0.00524` | `+0.00332` |
| 8 | `ebit_margin_vs_cycle_median` | `0.00263` | `-0.00269` |

---

## 5. Portfolio Risk Layer (Ledoit-Wolf Shrinkage Covariance & Liquidity)

Computed over trailing `252` trading days across all `30` KMI-30 stocks (`data/processed/risk_analytics.json`):

- **Covariance Estimator:** Ledoit-Wolf linear shrinkage (`shrinkage_alpha = 0.0469`).
- **Position & Sector Caps:** Max single-stock weight `10.0%`, max sector weight `25.0%` (inverse-volatility capped portfolio).
- **Equal-Weight / Capped KMI-30 Portfolio Risk:**
  - Annualized Volatility: **`27.97%`**
  - Trailing 1Y Maximum Drawdown: **`-27.94%`**
  - Daily 95% Historical VaR: **`-2.58%`**
  - Daily 95% Historical CVaR (Expected Shortfall): **`-4.44%`**
- **Liquidity Gate Audit (`60`-day ADV):** All `30/30` constituents exceed the `PKR 25.0M` daily traded-value floor (range: `PKR 37.1M` for `FFL` and `PKR 37.3M` for `HCAR` up to `PKR 1,748.5M` for `PRL`) and liquidate a `PKR 5M` position at 10% participation in `0.03–1.35` trading days (well under the `5.0`-day cap).
