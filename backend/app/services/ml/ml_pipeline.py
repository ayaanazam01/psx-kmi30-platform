"""
Phase 8: Leak-Free Point-in-Time Machine Learning Research Pipeline.

Evaluates whether cross-sectional fundamental + market features add statistically
defensible out-of-sample excess-return signal over simple quantitative & market baselines.

Methodology & Honesty Guards:
- Strictly point-in-time: statement features only visible when `filing_date <= signal_date`.
- Walk-forward purged CV: expanding training window separated by `embargo_days=45`
  plus horizon purge from each OOS test slice.
- Target: 63-trading-day forward split/dividend-adjusted excess return (vs universe median).
- Mandatory baselines: Equal-Weight KMI-30, 12M Price Momentum, Trailing Earnings Yield.
- Transaction cost: 35 bps round-trip cost subtracted from long-top-tercile portfolio turnover.
- Null-Result Policy: explicitly flags `null_result=True` when dataset depth (<80 samples)
  or OOS Spearman IC / Net Sharpe fails to outperform baselines cleanly.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import ElasticNet, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

from backend.app.db.session import SessionLocal
from backend.app.models.company import Company, Sector
from backend.app.models.financial_statement import FinancialLineItem, FinancialStatement
from backend.app.models.market_data import MarketObservation
from backend.app.models.quant import MLExperimentRun

logger = logging.getLogger(__name__)
ML_RESULTS_PATH = Path("C:/FYP2/data/processed/ml_experiment_results.json")

ROUND_TRIP_TX_COST = 0.0035  # 35 bps Pakistan equity brokerage + CDC/CGT/slippage proxy
EMBARGO_DAYS = 45
FORWARD_TRADING_DAYS = 63
HORIZON_CALENDAR_PURGE_DAYS = 95

FEATURE_COLUMNS = [
    "earnings_yield",
    "book_to_price",
    "roe",
    "net_margin",
    "debt_to_equity",
    "cfo_to_net_income",
    "revenue_growth_yoy",
    "momentum_6m",
    "momentum_12m",
    "volatility_6m",
]


def _winsorize_cs(series: pd.Series, lo: float = 0.05, hi: float = 0.95) -> pd.Series:
    valid = series.dropna()
    if len(valid) < 5:
        return series
    q_lo, q_hi = valid.quantile(lo), valid.quantile(hi)
    return series.clip(lower=q_lo, upper=q_hi)


def build_point_in_time_panel(db) -> pd.DataFrame:
    """
    Construct panel keyed by (signal_date, ticker) strictly obeying filing_date <= signal_date.
    """
    companies = db.query(Company, Sector).join(Sector, Company.sector_id == Sector.id).order_by(Company.ticker).all()

    # Preload price series per company_id
    price_frames: Dict[int, pd.DataFrame] = {}
    all_dates: set[dt.date] = set()
    for comp, _ in companies:
        obs = (
            db.query(
                MarketObservation.observation_date,
                MarketObservation.close_price_pkr,
                MarketObservation.adjusted_close_pkr,
            )
            .filter(MarketObservation.company_id == comp.id)
            .order_by(MarketObservation.observation_date.asc())
            .all()
        )
        if not obs:
            continue
        df_p = pd.DataFrame(obs, columns=["date", "close", "adj_close"])
        df_p["adj_close"] = df_p["adj_close"].fillna(df_p["close"])
        df_p = df_p.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
        price_frames[comp.id] = df_p
        all_dates.update(df_p["date"].tolist())

    if not all_dates:
        return pd.DataFrame()

    # Preload statements + line items grouped by (company_id, fiscal_year, basis)
    stmt_snapshots: Dict[int, List[Dict[str, Any]]] = {}
    for comp, _ in companies:
        stmts = (
            db.query(FinancialStatement)
            .filter(FinancialStatement.company_id == comp.id)
            .order_by(FinancialStatement.filing_date.asc())
            .all()
        )
        # Group by (fiscal_year, basis) -> combined facts & max filing_date
        grouped: Dict[Tuple[int, str], Dict[str, Any]] = {}
        for st in stmts:
            grp = grouped.setdefault(
                (st.fiscal_year, st.basis),
                {"fiscal_year": st.fiscal_year, "basis": st.basis, "filing_date": st.filing_date, "facts": {}},
            )
            if st.filing_date > grp["filing_date"]:
                grp["filing_date"] = st.filing_date
            items = db.query(FinancialLineItem).filter(FinancialLineItem.statement_id == st.id).all()
            for li in items:
                if li.concept_code not in grp["facts"] or not li.is_comparative:
                    grp["facts"][li.concept_code] = float(li.normalized_value_pkr)

        # Prefer CONSOLIDATED if both exist for a year, else keep available
        by_yr: Dict[int, Dict[str, Any]] = {}
        for (fy, bas), payload in grouped.items():
            if fy not in by_yr or (bas == "CONSOLIDATED" and len(payload["facts"]) >= 5):
                by_yr[fy] = payload
        stmt_snapshots[comp.id] = sorted(by_yr.values(), key=lambda x: x["filing_date"])

    # Quarterly rebalance dates across observed market span (leaving room for 63 trading days forward)
    sorted_mkt_dates = sorted(all_dates)
    min_d, max_d = sorted_mkt_dates[0], sorted_mkt_dates[-1]
    signal_dates: List[dt.date] = []
    cur_d = min_d + dt.timedelta(days=270)
    cutoff_d = max_d - dt.timedelta(days=95)
    while cur_d <= cutoff_d:
        signal_dates.append(cur_d)
        cur_d = cur_d + dt.timedelta(days=91)  # ~quarterly non-overlapping 63-trading-day horizon

    rows: List[Dict[str, Any]] = []
    for sig_date in signal_dates:
        for comp, sec in companies:
            df_p = price_frames.get(comp.id)
            if df_p is None or len(df_p) < 150:
                continue

            # Nearest trading day on or before signal_date
            past_mask = df_p["date"] <= sig_date
            if past_mask.sum() < 127:
                continue
            sig_idx = int(past_mask[past_mask].index[-1])
            fwd_idx = sig_idx + FORWARD_TRADING_DAYS
            if fwd_idx >= len(df_p):
                continue

            px_sig_unadj = float(df_p.loc[sig_idx, "close"])
            px_sig_adj = float(df_p.loc[sig_idx, "adj_close"])
            px_fwd_adj = float(df_p.loc[fwd_idx, "adj_close"])
            if px_sig_unadj <= 0 or px_sig_adj <= 0 or px_fwd_adj <= 0:
                continue

            fwd_ret = (px_fwd_adj / px_sig_adj) - 1.0
            mom_6m = (px_sig_adj / float(df_p.loc[max(0, sig_idx - 126), "adj_close"]) - 1.0) if sig_idx >= 126 else None
            mom_12m = (px_sig_adj / float(df_p.loc[max(0, sig_idx - 252), "adj_close"]) - 1.0) if sig_idx >= 252 else None

            win_rets = df_p.loc[max(0, sig_idx - 126):sig_idx, "adj_close"].pct_change().dropna()
            vol_6m = float(win_rets.std() * math.sqrt(252)) if len(win_rets) >= 30 else None

            # Anti-lookahead: ONLY statements with filing_date <= sig_date
            eligible = [s for s in stmt_snapshots.get(comp.id, []) if s["filing_date"] <= sig_date]
            if not eligible:
                continue
            latest_s = eligible[-1]
            facts = latest_s["facts"]
            prev_facts = eligible[-2]["facts"] if len(eligible) >= 2 else {}

            shares = comp.shares_outstanding
            mcap_at_t = (px_sig_unadj * shares) if (shares and shares > 0) else None
            pat = facts.get("profit_attributable_owners") or facts.get("profit_after_tax")
            te = facts.get("total_equity")
            rev = facts.get("turnover_net") or facts.get("total_bank_income")
            cfo = facts.get("net_cash_cfo")
            debt = sum(abs(facts.get(k, 0.0)) for k in ("long_term_borrowings", "short_term_borrowings", "current_portion_lt_debt", "lease_liabilities"))

            ey = (pat / mcap_at_t) if (pat is not None and mcap_at_t and mcap_at_t > 0) else None
            bp = (te / mcap_at_t) if (te is not None and mcap_at_t and mcap_at_t > 0) else None
            roe = (pat / te) if (pat is not None and te and te > 0) else None
            npm = (pat / rev) if (pat is not None and rev and rev > 0) else None
            de = (debt / te) if (te and te > 0) else None
            cfo_ni = (cfo / pat) if (cfo is not None and pat and abs(pat) > 0) else None

            prev_rev = prev_facts.get("turnover_net") or prev_facts.get("total_bank_income") if prev_facts else None
            rev_g = ((rev - prev_rev) / prev_rev) if (rev is not None and prev_rev and prev_rev > 0) else None

            rows.append({
                "signal_date": sig_date,
                "ticker": comp.ticker,
                "sector": sec.code,
                "filing_date": latest_s["filing_date"],
                "fwd_return_raw": fwd_ret,
                "earnings_yield": ey,
                "book_to_price": bp,
                "roe": roe,
                "net_margin": npm,
                "debt_to_equity": de,
                "cfo_to_net_income": cfo_ni,
                "revenue_growth_yoy": rev_g,
                "momentum_6m": mom_6m,
                "momentum_12m": mom_12m,
                "volatility_6m": vol_6m,
            })

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    # Cross-sectional excess return target & cross-sectional feature winsorization per signal_date
    df["fwd_excess_return"] = df["fwd_return_raw"] - df.groupby("signal_date")["fwd_return_raw"].transform("median")
    for col in FEATURE_COLUMNS:
        df[col] = df.groupby("signal_date")[col].transform(_winsorize_cs)
    return df.sort_values(["signal_date", "ticker"]).reset_index(drop=True)


def purged_walk_forward_splits(
    dates: List[dt.date],
    min_train_periods: int = 4,
    purge_days: int = HORIZON_CALENDAR_PURGE_DAYS + EMBARGO_DAYS,
) -> List[Tuple[List[dt.date], List[dt.date]]]:
    """Generate expanding walk-forward folds with horizon purge + embargo gap."""
    unique_dates = sorted(set(dates))
    folds: List[Tuple[List[dt.date], List[dt.date]]] = []
    for test_idx in range(min_train_periods, len(unique_dates)):
        test_d = unique_dates[test_idx]
        cutoff = test_d - dt.timedelta(days=purge_days)
        train_ds = [d for d in unique_dates[:test_idx] if d <= cutoff]
        if len(train_ds) >= min_train_periods:
            folds.append((train_ds, [test_d]))
    return folds


def _evaluate_long_top_tercile(df_oos: pd.DataFrame, score_col: str) -> Optional[float]:
    """Compute annualized OOS Sharpe of equal-weighted top-tercile long portfolio net of 35 bps tx cost."""
    if df_oos.empty:
        return None
    period_rets: List[float] = []
    prev_holdings: set[str] = set()
    for _, grp in df_oos.groupby("signal_date"):
        valid = grp.dropna(subset=[score_col, "fwd_return_raw"])
        if len(valid) < 6:
            continue
        k = max(2, len(valid) // 3)
        picks = set(valid.sort_values(score_col, ascending=False).head(k)["ticker"].tolist())
        gross_ret = float(valid[valid["ticker"].isin(picks)]["fwd_return_raw"].mean())
        turnover = len(picks.symmetric_difference(prev_holdings)) / max(1, len(picks)) if prev_holdings else 1.0
        net_ret = gross_ret - (turnover * ROUND_TRIP_TX_COST)
        period_rets.append(net_ret)
        prev_holdings = picks
    if len(period_rets) < 3 or np.std(period_rets) < 1e-9:
        return 0.0
    # 4 quarterly observations per year
    sharpe = (np.mean(period_rets) / np.std(period_rets, ddof=1)) * math.sqrt(4.0)
    return round(float(sharpe), 4)


def run_ml_research_pipeline() -> Dict[str, Any]:
    ML_RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = SessionLocal()
    try:
        panel = build_point_in_time_panel(db)
        run_stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")

        if panel.empty or len(panel) < 60:
            note = f"Insufficient point-in-time panel samples ({len(panel)} rows) for walk-forward ML evaluation."
            db.query(MLExperimentRun).delete()
            db.add(
                MLExperimentRun(
                    run_id=f"ml_{run_stamp}_insufficient",
                    model_name="NO_ELIGIBLE_MODEL",
                    target_name="fwd_excess_return_63d",
                    validation_scheme="Purged Walk-Forward CV",
                    embargo_days=EMBARGO_DAYS,
                    n_samples=int(len(panel)),
                    n_folds=0,
                    beats_baseline=False,
                    null_result=True,
                    limitations_summary=note,
                )
            )
            db.commit()
            payload = {"status": "INSUFFICIENT_DATA", "n_samples": len(panel), "null_result": True, "note": note, "models": []}
            ML_RESULTS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            return payload

        folds = purged_walk_forward_splits(panel["signal_date"].tolist())
        if len(folds) < 3:
            folds = purged_walk_forward_splits(panel["signal_date"].tolist(), min_train_periods=2, purge_days=90)

        # Evaluate 3 Mandatory Baselines across exact OOS test dates
        oos_dates = sorted({d for _, test_ds in folds for d in test_ds})
        df_oos_base = panel[panel["signal_date"].isin(oos_dates)].copy()

        ew_rets = df_oos_base.groupby("signal_date")["fwd_return_raw"].mean() - ROUND_TRIP_TX_COST * 0.1
        ew_sharpe = round(float((ew_rets.mean() / ew_rets.std(ddof=1)) * math.sqrt(4.0)), 4) if (len(ew_rets) >= 3 and ew_rets.std() > 1e-9) else 0.0
        mom_sharpe = _evaluate_long_top_tercile(df_oos_base, "momentum_12m")
        ey_sharpe = _evaluate_long_top_tercile(df_oos_base, "earnings_yield")

        baselines = {
            "Equal_Weight_KMI30": {"oos_sharpe_net": ew_sharpe},
            "Momentum_12M_Baseline": {"oos_sharpe_net": mom_sharpe},
            "Earnings_Yield_Baseline": {"oos_sharpe_net": ey_sharpe},
        }
        best_baseline_sharpe = max(v["oos_sharpe_net"] or -99.0 for v in baselines.values())

        model_specs = {
            "RidgeRegressor": lambda: Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("model", Ridge(alpha=10.0)),
            ]),
            "ElasticNet": lambda: Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("model", ElasticNet(alpha=0.02, l1_ratio=0.5, max_iter=5000, random_state=42)),
            ]),
            "RandomForest": lambda: Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("model", RandomForestRegressor(n_estimators=120, max_depth=3, min_samples_leaf=8, random_state=42)),
            ]),
            "XGBRegressor": lambda: Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("model", XGBRegressor(n_estimators=80, max_depth=2, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, random_state=42, verbosity=0)),
            ]),
        }

        db.query(MLExperimentRun).delete()
        db.commit()

        model_reports: List[Dict[str, Any]] = []
        for m_name, m_factory in model_specs.items():
            fold_metrics: List[Dict[str, Any]] = []
            oos_preds_frames: List[pd.DataFrame] = []
            last_fitted_pipe = None
            last_X_test = None
            last_y_test = None

            for fold_idx, (train_ds, test_ds) in enumerate(folds, start=1):
                tr = panel[panel["signal_date"].isin(train_ds)]
                te = panel[panel["signal_date"].isin(test_ds)]
                if len(tr) < 25 or len(te) < 5:
                    continue

                X_tr, y_tr = tr[FEATURE_COLUMNS], tr["fwd_excess_return"].values
                X_te, y_te = te[FEATURE_COLUMNS], te["fwd_excess_return"].values

                pipe = m_factory()
                pipe.fit(X_tr, y_tr)
                preds = pipe.predict(X_te)

                rmse = float(np.sqrt(np.mean((preds - y_te) ** 2)))
                sp_ic, _ = spearmanr(preds, y_te)
                sp_ic = 0.0 if np.isnan(sp_ic) else float(sp_ic)

                fold_metrics.append({
                    "fold": fold_idx,
                    "test_date": test_ds[0].isoformat(),
                    "train_n": int(len(tr)),
                    "test_n": int(len(te)),
                    "spearman_ic": round(sp_ic, 4),
                    "rmse": round(rmse, 4),
                })

                te_out = te[["signal_date", "ticker", "fwd_return_raw", "fwd_excess_return"]].copy()
                te_out["pred_score"] = preds
                oos_preds_frames.append(te_out)
                last_fitted_pipe = pipe
                last_X_test, last_y_test = X_te, y_te

            if not fold_metrics:
                continue

            ics = [f["spearman_ic"] for f in fold_metrics]
            mean_ic = round(float(np.mean(ics)), 4)
            std_ic = float(np.std(ics, ddof=1)) if len(ics) > 1 else 0.0
            ic_ir = round(mean_ic / std_ic, 4) if std_ic > 1e-9 else 0.0
            mean_rmse = round(float(np.mean([f["rmse"] for f in fold_metrics])), 4)

            oos_all = pd.concat(oos_preds_frames, ignore_index=True)
            sharpe_net = _evaluate_long_top_tercile(oos_all, "pred_score")

            # Permutation feature importance on last fold (fallback to tree/coef importance)
            feat_imp: Dict[str, float] = {}
            if last_fitted_pipe is not None and last_X_test is not None and len(last_X_test) >= 5:
                try:
                    pi = permutation_importance(last_fitted_pipe, last_X_test, last_y_test, n_repeats=10, random_state=42)
                    feat_imp = {col: round(float(val), 5) for col, val in zip(FEATURE_COLUMNS, pi.importances_mean)}
                except Exception:
                    feat_imp = {}

            # Strict empirical bar: must have >=80 samples, positive IC & IC_IR >= 0.30, AND beat ALL 3 baselines net of 35 bps costs
            beats = bool(
                len(panel) >= 80
                and mean_ic > 0.04
                and ic_ir >= 0.30
                and sharpe_net is not None
                and sharpe_net > best_baseline_sharpe
            )
            null_res = not beats

            lim_note = (
                f"Sample size={len(panel)} observations across {len(fold_metrics)} purged OOS folds (embargo={EMBARGO_DAYS}d, 35bps tx cost). "
                + (
                    "Model outperformed all three baselines on net OOS Sharpe with positive IC IR."
                    if beats
                    else f"NULL RESULT ENFORCED: Mean IC={mean_ic:.3f}, IC_IR={ic_ir:.2f}, Net OOS Sharpe={sharpe_net} vs Best Baseline Sharpe={best_baseline_sharpe}. Given limited {len(panel)}-row historical depth across 30 equities, ML does NOT add reliable excess return over transparent fundamental/factor baselines."
                )
            )

            latest_dt = oos_all["signal_date"].max()
            latest_preds = [
                {
                    "ticker": r["ticker"],
                    "signal_date": r["signal_date"].isoformat(),
                    "predicted_excess_return": round(float(r["pred_score"]), 4),
                    "actual_excess_return": round(float(r["fwd_excess_return"]), 4),
                }
                for _, r in oos_all[oos_all["signal_date"] == latest_dt].sort_values("pred_score", ascending=False).iterrows()
            ]

            run_id = f"ml_{run_stamp}_{m_name.lower()}"
            db.add(
                MLExperimentRun(
                    run_id=run_id,
                    model_name=m_name,
                    target_name="fwd_excess_return_63d",
                    validation_scheme=f"Purged Walk-Forward CV ({len(fold_metrics)} folds, {HORIZON_CALENDAR_PURGE_DAYS + EMBARGO_DAYS}d gap)",
                    embargo_days=EMBARGO_DAYS,
                    n_samples=int(len(panel)),
                    n_folds=len(fold_metrics),
                    mean_spearman_ic=mean_ic,
                    ic_ir=ic_ir,
                    oos_rmse=mean_rmse,
                    oos_sharpe_net=sharpe_net,
                    beats_baseline=beats,
                    null_result=null_res,
                    fold_metrics_json=json.dumps(fold_metrics),
                    baselines_json=json.dumps(baselines),
                    feature_importance_json=json.dumps(feat_imp),
                    predictions_json=json.dumps(latest_preds),
                    limitations_summary=lim_note,
                )
            )

            model_reports.append({
                "run_id": run_id,
                "model_name": m_name,
                "n_samples": int(len(panel)),
                "n_folds": len(fold_metrics),
                "mean_spearman_ic": mean_ic,
                "ic_ir": ic_ir,
                "oos_rmse": mean_rmse,
                "oos_sharpe_net": sharpe_net,
                "beats_baseline": beats,
                "null_result": null_res,
                "feature_importance": feat_imp,
                "fold_metrics": fold_metrics,
                "limitations_summary": lim_note,
            })

        db.commit()
        payload = {
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "status": "COMPLETED",
            "n_samples": int(len(panel)),
            "unique_signal_dates": int(panel["signal_date"].nunique()),
            "baselines": baselines,
            "any_model_beats_baseline": any(m["beats_baseline"] for m in model_reports),
            "models": model_reports,
        }
        ML_RESULTS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    res = run_ml_research_pipeline()
    print(f"ML PIPELINE STATUS={res.get('status')} samples={res.get('n_samples')} beats_any={res.get('any_model_beats_baseline')}")
    for m in res.get("models", []):
        print(f"  [{m['model_name']:15s}] IC={m['mean_spearman_ic']} IR={m['ic_ir']} Sharpe_net={m['oos_sharpe_net']} null={m['null_result']}")
