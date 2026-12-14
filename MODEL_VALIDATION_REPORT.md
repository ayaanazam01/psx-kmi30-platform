# PSX KMI-30 Machine Learning Model Validation & Portfolio Risk Report

**Generated:** 2026-12-14 (UTC+5 — Post-Stage-10 Pre-Production Rebuild, `2026-12-13T23:59:26Z`)  
**Pipeline Module:** `backend/app/services/ml_pipeline.py`  
**Persisted Artifacts:** `data/processed/ml_experiment_results.json`, `data/processed/risk_analytics.json`  
**Overall ML Promotion Status:** **`DISABLED`** *(Promotion Gate NOT Met across all 4 models — Never Overrides Deterministic Valuation)*

---

## 1. Reality Check & Survivorship-Bias Disclosure

> **Survivorship-Bias Caveat:** All experiments are evaluated on the **30 current KMI-30 constituents** (`data/raw/metadata/KMI30_HISTORICAL_MEMBERSHIP.csv` documents official PSX 2020–2026 semi-annual index recompositions). Backtesting current index members backwards introduces survivorship bias. Furthermore, `N = 30` stocks over `~4.5` years (`17` quarterly cross-sectional signal dates, `510` stock-quarter observations) is a small cross-section where nonlinear models easily overfit. Accordingly, the platform enforces an automated statistical promotion gate and strictly labels ML outputs as **Decision-Support Research Only**.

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
- **Validation Scheme:** Expanding-window **Purged Walk-Forward Cross-Validation** (`12` out-of-sample folds from `2023-10-28` through `2026-07-25`, `95`-day horizon purge + `45`-day embargo gap = `140` calendar days between train cutoff and test date; **`n = 510`** point-in-time observations following the Stage 8 Final Data Quality Closure).
- **Feature Universe (`17` point-in-time features):**
  - Core Fundamentals & Market (`10`): `earnings_yield`, `book_to_price`, `roe`, `net_margin`, `debt_to_equity`, `cfo_to_net_income`, `revenue_growth_yoy`, `momentum_6m`, `momentum_12m`, `volatility_6m`.
  - Quarterly Momentum, 8-Year Cycle & Circular-Debt (`7`): `qtr_revenue_growth_yoy`, `qtr_eps_acceleration`, `seq_ebit_margin_expansion`, `roe_vs_cycle_median`, `ebit_margin_vs_cycle_median`, `dso_days`, `fcf_to_pat_conversion`.

---

## 4. Mandatory Baselines vs. ML Models (Out-of-Sample, Net of 37.5 bps PSX Costs)

### 4.1 Mandatory Simple Baselines (Identical 12 OOS Folds — Post-Split Repair)

| Baseline Strategy | OOS Net Annualized Sharpe |
|---|---:|
| **Quality–Value Composite (50% EY + 50% ROE Rank)** *(Best Baseline)* | **1.6988** |
| Trailing Earnings Yield (Top Tercile) | 1.6943 |
| Momentum 12M (Top Tercile) | 1.6331 |
| Equal-Weight KMI-30 | 1.5749 |

### 4.2 ML Model Comparison & Promotion Gate Verdicts (`n = 510`, Post-Stage-9 Split-Adjusted Rebuild)

| Model | Mean Spearman IC | IC IR | HAC t-stat (Req `> 2.0`) | Sub-Period ICs (`[1st Half, 2nd Half]`) | Hit Rate | Top-Decile Spread | OOS RMSE | Net Sharpe (vs `1.6988`) | DSR Prob (Req `>= 0.95`) | Promotion Verdict |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---|
| **XGBRegressor** | `-0.0798` | `-0.4221` | `-1.9591` *(FAIL)* | `[-0.0808, -0.0789]` *(FAIL)* | `48.33%` | `-17.25%` | `0.2655` | `1.4868` *(Trail)* | `0.8946` *(FAIL)* | **`DISABLED`** |
| **RandomForest** | `-0.0965` | `-0.6193` | `-2.0566` *(FAIL)* | `[-0.0649, -0.1281]` *(FAIL)* | `47.78%` | `-2.33%` | `0.2629` | `1.4641` *(Trail)* | `0.8891` *(FAIL)* | **`DISABLED`** |
| **ElasticNet** | `-0.1107` | `-0.5321` | `-1.8041` *(FAIL)* | `[-0.0623, -0.1590]` *(FAIL)* | `45.00%` | `-3.01%` | `0.2616` | `1.4504` *(Trail)* | `0.8857` *(FAIL)* | **`DISABLED`** |
| **RidgeRegressor** | `-0.1626` | `-0.6680` | `-2.8909` *(FAIL)* | `[-0.1478, -0.1775]` *(FAIL)* | `48.33%` | `-10.19%` | `0.2814` | `0.8947` *(Trail)* | `0.6596` *(FAIL)* | **`DISABLED`** |

**Honest Interpretation:** Following Stage 9 split/bonus continuity repair across `LUCK`, `MARI`, and `SYS` (`2,521` adjusted-close rows repaired, `0` jumps `> 20%`), simple deterministic fundamental baselines remain superior to every ML model (`Quality–Value Composite` Net Sharpe **`1.6988`**, `Earnings Yield` **`1.6943`**, `Momentum 12M` **`1.6331`**, `Equal-Weight` **`1.5749`** vs. best ML `XGBRegressor` `1.4868`). All 4 models exhibit negative mean Spearman IC across both chronological sub-periods, failing HAC t-stat (`> 2.0`), DSR (`>= 0.95`), and baseline hurdles. The hardened promotion gate holds all 4 models strictly **`DISABLED`** (never `"EXPLORATORY"`) and never overrides deterministic valuation or Trade-Readiness.

### 4.3 Top XGBRegressor Feature Attribution (TreeSHAP Mean `|SHAP|`)

| Rank | Feature | Mean `|SHAP|` | Permutation Importance |
|---:|---|---:|---:|
| 1 | `volatility_6m` | `0.02299` | `-0.07724` |
| 2 | `momentum_12m` | `0.00927` | `+0.00016` |
| 3 | `book_to_price` | `0.00785` | `-0.01526` |
| 4 | `revenue_growth_yoy` | `0.00689` | `-0.00415` |
| 5 | `dso_days` | `0.00556` | `-0.02999` |
| 6 | `fcf_to_pat_conversion` | `0.00417` | `-0.01462` |
| 7 | `earnings_yield` | `0.00299` | `-0.01760` |
| 8 | `qtr_eps_acceleration` | `0.00269` | `+0.00281` |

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
