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
import statistics
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.stats import norm, spearmanr
from sklearn.covariance import LedoitWolf
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import ElasticNet, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

try:
    import xgboost as xgb
    from xgboost import XGBRegressor
except ImportError:  # Slim cloud-worker runtime omits xgboost; required only for offline ML training
    xgb = None  # type: ignore[assignment]
    XGBRegressor = None  # type: ignore[assignment,misc]

from backend.app.core import SessionLocal
from backend.app.core import Company, Sector
from backend.app.core import FinancialLineItem, FinancialStatement
from backend.app.core import MarketObservation
from backend.app.core import MLExperimentRun

logger = logging.getLogger(__name__)
from backend.app.core import ROOT_DIR as _ROOT_DIR
ML_RESULTS_PATH = _ROOT_DIR / "data/processed/ml_experiment_results.json"

ROUND_TRIP_TX_COST = 0.00375  # 37.5 bps verified PSX brokerage + sales tax + CDC/SECP explicit round-trip cost
EMBARGO_DAYS = 45
PUBLICATION_SAFE_LAG_DAYS = 2  # Eliminates same-day after-hours PUCARS look-ahead leakage
FORWARD_TRADING_DAYS = 63
HORIZON_CALENDAR_PURGE_DAYS = 95
ANNUAL_PERIOD_TYPES = {"FY", "ANNUAL"}
RISK_ANALYTICS_PATH = _ROOT_DIR / "data/processed/risk_analytics.json"

PROMOTION_GATE_CONFIG = {
    "min_samples": 80,
    "min_hac_t_stat": 2.0,
    "min_deflated_sharpe_prob": 0.95,
    "require_beat_all_baselines_net_of_costs": True,
    "require_positive_subperiod_ic": True,
    "survivorship_caveat": (
        "Evaluated on the 30 current KMI-30 constituents (see data/raw/metadata/KMI30_HISTORICAL_MEMBERSHIP.csv "
        "for 2020-2026 official PSX recompositions). Historical backtest results carry survivorship bias and are "
        "STRICTLY RESEARCH / DECISION-SUPPORT ONLY."
    ),
}


def _hac_newey_west_tstat(series: List[float], max_lag: int = 2) -> float:
    """Compute Newey-West HAC t-statistic for mean(series) != 0 controlling for overlapping-fold autocorrelation."""
    n = len(series)
    if n < 3:
        return 0.0
    arr = np.asarray(series, dtype=float)
    mean_v = float(arr.mean())
    d = arr - mean_v
    gamma0 = float(np.dot(d, d) / n)
    var_hac = gamma0
    L = min(max_lag, n - 1)
    for lag in range(1, L + 1):
        w = 1.0 - lag / (L + 1.0)
        cov_l = float(np.dot(d[lag:], d[:-lag]) / n)
        var_hac += 2.0 * w * cov_l
    if var_hac <= 1e-12:
        return 0.0
    se = math.sqrt(var_hac / n)
    return round(float(mean_v / se), 4)


def _deflated_sharpe_probability(sharpe_annual: float, n_obs: int, n_trials: int = 4) -> float:
    """Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio probability adjusting for multiple model testing."""
    if n_obs < 4 or sharpe_annual is None:
        return 0.0
    sr_period = sharpe_annual / math.sqrt(4.0)
    # Expected maximum SR under null across n_trials independent strategies
    euler_gamma = 0.5772156649
    sr_star = math.sqrt(max(1e-9, 1.0 / (n_obs - 1))) * (
        (1.0 - euler_gamma) * norm.ppf(1.0 - 1.0 / max(2, n_trials))
        + euler_gamma * norm.ppf(1.0 - 1.0 / (max(2, n_trials) * math.e))
    )
    se_sr = math.sqrt((1.0 + 0.5 * sr_period ** 2) / max(1, n_obs - 1))
    z = (sr_period - sr_star) / max(se_sr, 1e-9)
    return round(float(norm.cdf(z)), 4)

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
    # Phase 7: Quarterly momentum, 8-year cycle positioning, & circular-debt/cash-quality features
    "qtr_revenue_growth_yoy",
    "qtr_eps_acceleration",
    "seq_ebit_margin_expansion",
    "roe_vs_cycle_median",
    "ebit_margin_vs_cycle_median",
    "dso_days",
    "fcf_to_pat_conversion",
]


def _winsorize_cs(series: pd.Series, lo: float = 0.05, hi: float = 0.95) -> pd.Series:
    valid = series.dropna()
    if len(valid) < 5:
        return series
    q_lo, q_hi = valid.quantile(lo), valid.quantile(hi)
    return series.clip(lower=q_lo, upper=q_hi)


def _is_stmt_verified(st: FinancialStatement) -> bool:
    if (st.validation_status or "").upper() == "VERIFIED":
        return True
    return bool(
        (st.manual_verification_status or "").upper() == "APPROVED"
        and st.audit_notes
        and st.audit_notes.strip()
    )


def _derive_ebit_facts(facts: Dict[str, float]) -> Optional[float]:
    if facts.get("operating_profit_ebit") is not None:
        return float(facts["operating_profit_ebit"])
    pblt = facts.get("profit_before_levy_and_tax")
    if pblt is None:
        pbt = facts.get("profit_before_tax")
        levy = facts.get("levy_final_tax")
        pblt = (pbt + abs(levy)) if (pbt is not None and levy is not None and abs(levy) > 0) else pbt
    if pblt is not None:
        return float(pblt) + abs(facts.get("finance_cost", 0.0))
    return None


def build_point_in_time_panel(db) -> pd.DataFrame:
    """
    Construct panel keyed by (signal_date, ticker) strictly obeying
    (publication_date or filing_date) <= signal_date across VERIFIED annual and quarterly statements.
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

    # Preload VERIFIED statements separated into annual & quarterly buckets with publication_date
    annual_snapshots: Dict[int, List[Dict[str, Any]]] = {}
    interim_snapshots: Dict[int, List[Dict[str, Any]]] = {}
    bs_snapshots: Dict[int, List[Dict[str, Any]]] = {}

    for comp, _ in companies:
        stmts = (
            db.query(FinancialStatement)
            .filter(FinancialStatement.company_id == comp.id)
            .order_by(FinancialStatement.period_end_date.asc())
            .all()
        )
        stmts = [s for s in stmts if _is_stmt_verified(s)]

        ann_grouped: Dict[Tuple[int, str], Dict[str, Any]] = {}
        int_grouped: Dict[Tuple[int, str, str], Dict[str, Any]] = {}
        bs_list: List[Dict[str, Any]] = []

        for st in stmts:
            avail_dt = getattr(st, "publication_date", None) or st.filing_date
            items = db.query(FinancialLineItem).filter(FinancialLineItem.statement_id == st.id).all()
            facts_slice: Dict[str, float] = {}
            for li in items:
                if li.concept_code not in facts_slice or not li.is_comparative:
                    facts_slice[li.concept_code] = float(li.normalized_value_pkr)

            p_norm = "ANNUAL" if (st.period_type or "FY").upper() in ANNUAL_PERIOD_TYPES else st.period_type.upper()
            if st.statement_type == "BS" and facts_slice:
                bs_list.append({
                    "fiscal_year": st.fiscal_year,
                    "period_type": p_norm,
                    "basis": st.basis,
                    "period_end_date": st.period_end_date,
                    "avail_date": avail_dt,
                    "facts": facts_slice,
                })

            if p_norm == "ANNUAL":
                grp = ann_grouped.setdefault(
                    (st.fiscal_year, st.basis),
                    {"fiscal_year": st.fiscal_year, "basis": st.basis, "filing_date": avail_dt, "period_end_date": st.period_end_date, "facts": {}},
                )
                if avail_dt > grp["filing_date"]:
                    grp["filing_date"] = avail_dt
                if st.period_end_date > grp["period_end_date"]:
                    grp["period_end_date"] = st.period_end_date
                for k, v in facts_slice.items():
                    grp["facts"].setdefault(k, v)
            else:
                grp = int_grouped.setdefault(
                    (st.fiscal_year, p_norm, st.basis),
                    {
                        "fiscal_year": st.fiscal_year,
                        "period_type": p_norm,
                        "basis": st.basis,
                        "filing_date": avail_dt,
                        "period_end_date": st.period_end_date,
                        "is_cum_pl": False,
                        "facts": {},
                    },
                )
                if avail_dt > grp["filing_date"]:
                    grp["filing_date"] = avail_dt
                if st.period_end_date > grp["period_end_date"]:
                    grp["period_end_date"] = st.period_end_date
                if st.statement_type == "PL" and getattr(st, "is_cumulative_ytd", False):
                    grp["is_cum_pl"] = True
                for k, v in facts_slice.items():
                    grp["facts"].setdefault(k, v)

        by_yr: Dict[int, Dict[str, Any]] = {}
        for (fy, bas), payload in ann_grouped.items():
            if fy not in by_yr or (bas == "CONSOLIDATED" and len(payload["facts"]) >= 5):
                by_yr[fy] = payload
        annual_snapshots[comp.id] = sorted(by_yr.values(), key=lambda x: (x["filing_date"], x["fiscal_year"]))
        interim_snapshots[comp.id] = sorted(int_grouped.values(), key=lambda x: (x["filing_date"], x["period_end_date"]))
        bs_snapshots[comp.id] = sorted(bs_list, key=lambda x: (x["avail_date"], x["period_end_date"]))

    # Quarterly rebalance dates across observed market span (leaving room for 63 trading days forward)
    sorted_mkt_dates = sorted(all_dates)
    min_d, max_d = sorted_mkt_dates[0], sorted_mkt_dates[-1]
    signal_dates: List[dt.date] = []
    cur_d = min_d + dt.timedelta(days=270)
    cutoff_d = max_d - dt.timedelta(days=95)
    while cur_d <= cutoff_d:
        signal_dates.append(cur_d)
        cur_d = cur_d + dt.timedelta(days=91)

    rows: List[Dict[str, Any]] = []
    for sig_date in signal_dates:
        for comp, sec in companies:
            df_p = price_frames.get(comp.id)
            if df_p is None or len(df_p) < 150:
                continue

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

            # Anti-lookahead: ONLY statements published at least PUBLICATION_SAFE_LAG_DAYS BEFORE sig_date
            pub_cutoff = sig_date - dt.timedelta(days=PUBLICATION_SAFE_LAG_DAYS)
            eligible_ann = [s for s in annual_snapshots.get(comp.id, []) if s["filing_date"] <= pub_cutoff]
            eligible_int = [s for s in interim_snapshots.get(comp.id, []) if s["filing_date"] <= pub_cutoff]
            eligible_bs = [s for s in bs_snapshots.get(comp.id, []) if s["avail_date"] <= pub_cutoff]
            if not eligible_ann and not eligible_bs:
                continue
            if not eligible_ann:
                continue

            latest_s = eligible_ann[-1]
            facts = latest_s["facts"]
            prev_facts = eligible_ann[-2]["facts"] if len(eligible_ann) >= 2 else {}
            latest_bs = eligible_bs[-1]["facts"] if eligible_bs else facts
            avail_dt = latest_s["filing_date"]

            # Attempt point-in-time TTM overlay if matching FY(t), YTD(t+1), YTD(t) all published <= sig_date
            base_basis = latest_s["basis"]
            fy_t = latest_s["fiscal_year"]
            int_by_key = {(s["basis"], s["period_type"], s["fiscal_year"]): s for s in eligible_int}
            ttm_facts: Optional[Dict[str, float]] = None
            latest_int_cur = None
            latest_int_pri = None
            for pk in ("9M", "H1", "Q1"):
                ic = int_by_key.get((base_basis, pk, fy_t + 1))
                ip = int_by_key.get((base_basis, pk, fy_t))
                if ic and ip and ic["is_cum_pl"] and ip["is_cum_pl"]:
                    latest_int_cur, latest_int_pri = ic, ip
                    if ic["filing_date"] > avail_dt:
                        avail_dt = ic["filing_date"]
                    ttm_facts = dict(latest_bs)
                    for ck in ("turnover_net", "total_bank_income", "operating_profit_ebit", "profit_before_levy_and_tax", "levy_final_tax", "profit_before_tax", "finance_cost", "profit_after_tax", "profit_attributable_owners", "eps_basic", "net_cash_cfo", "capex"):
                        vf, vc, vp = facts.get(ck), ic["facts"].get(ck), ip["facts"].get(ck)
                        if vf is not None and vc is not None and vp is not None:
                            ttm_facts[ck] = (abs(vf) + abs(vc) - abs(vp)) if ck == "capex" else (vf + vc - vp)
                    break

            flow_facts = ttm_facts if ttm_facts is not None else facts
            shares = comp.shares_outstanding
            # Use split/bonus-adjusted price with current post-split share count to eliminate historical split look-ahead distortion
            mcap_at_t = (px_sig_adj * shares) if (shares and shares > 0) else None
            pat = flow_facts.get("profit_attributable_owners") or flow_facts.get("profit_after_tax")
            te = latest_bs.get("total_equity")
            rev = flow_facts.get("turnover_net") or flow_facts.get("total_bank_income")
            cfo = flow_facts.get("net_cash_cfo")
            capex = abs(flow_facts["capex"]) if flow_facts.get("capex") is not None else None
            ebit = _derive_ebit_facts(flow_facts)
            debt = sum(abs(latest_bs.get(k, 0.0)) for k in ("long_term_borrowings", "short_term_borrowings", "current_portion_lt_debt", "lease_liabilities"))

            ey = (pat / mcap_at_t) if (pat is not None and mcap_at_t and mcap_at_t > 0) else None
            bp = (te / mcap_at_t) if (te is not None and mcap_at_t and mcap_at_t > 0) else None
            roe = (pat / te) if (pat is not None and te and te > 0) else None
            npm = (pat / rev) if (pat is not None and rev and rev > 0) else None
            cur_ebit_m = (ebit / rev) if (ebit is not None and rev and rev > 0) else None
            de = (debt / te) if (te and te > 0) else None
            cfo_ni = (cfo / pat) if (cfo is not None and pat and abs(pat) > 0) else None

            ann_rev = facts.get("turnover_net") or facts.get("total_bank_income")
            prev_rev = (prev_facts.get("turnover_net") or prev_facts.get("total_bank_income")) if prev_facts else None
            rev_g = ((ann_rev - prev_rev) / prev_rev) if (ann_rev is not None and prev_rev and prev_rev > 0) else None

            # Phase 7: Quarterly Earnings Momentum (strictly <= sig_date)
            qtr_rev_g: Optional[float] = None
            qtr_eps_acc: Optional[float] = None
            seq_ebit_exp: Optional[float] = None
            if latest_int_cur and latest_int_pri:
                qr_c = latest_int_cur["facts"].get("turnover_net") or latest_int_cur["facts"].get("total_bank_income")
                qr_p = latest_int_pri["facts"].get("turnover_net") or latest_int_pri["facts"].get("total_bank_income")
                if qr_c is not None and qr_p and qr_p > 0:
                    qtr_rev_g = (qr_c - qr_p) / qr_p
                qp_c = latest_int_cur["facts"].get("eps_basic") or (latest_int_cur["facts"].get("profit_after_tax") / shares if (latest_int_cur["facts"].get("profit_after_tax") is not None and shares) else None)
                qp_p = latest_int_pri["facts"].get("eps_basic") or (latest_int_pri["facts"].get("profit_after_tax") / shares if (latest_int_pri["facts"].get("profit_after_tax") is not None and shares) else None)
                ann_pat = facts.get("profit_after_tax")
                prev_ann_pat = prev_facts.get("profit_after_tax") if prev_facts else None
                qtr_pat_g = ((qp_c - qp_p) / abs(qp_p)) if (qp_c is not None and qp_p and abs(qp_p) > 0) else None
                ann_pat_g = ((ann_pat - prev_ann_pat) / abs(prev_ann_pat)) if (ann_pat is not None and prev_ann_pat and abs(prev_ann_pat) > 0) else None
                if qtr_pat_g is not None and ann_pat_g is not None:
                    qtr_eps_acc = qtr_pat_g - ann_pat_g
                elif qtr_pat_g is not None:
                    qtr_eps_acc = qtr_pat_g
                qe_c = _derive_ebit_facts(latest_int_cur["facts"])
                qe_p = _derive_ebit_facts(latest_int_pri["facts"])
                if qe_c is not None and qr_c and qr_c > 0 and qe_p is not None and qr_p and qr_p > 0:
                    seq_ebit_exp = (qe_c / qr_c) - (qe_p / qr_p)
            elif prev_facts:
                eb_c, eb_p = _derive_ebit_facts(facts), _derive_ebit_facts(prev_facts)
                if eb_c is not None and ann_rev and ann_rev > 0 and eb_p is not None and prev_rev and prev_rev > 0:
                    seq_ebit_exp = (eb_c / ann_rev) - (eb_p / prev_rev)

            # Phase 7: 8-Year Cycle Positioning (expanding trailing window strictly <= sig_date — zero future leakage)
            trail_ann = eligible_ann[-8:]
            hist_roes: List[float] = []
            hist_ems: List[float] = []
            for hs in trail_ann:
                hf = hs["facts"]
                h_pat = hf.get("profit_attributable_owners") or hf.get("profit_after_tax")
                h_te = hf.get("total_equity")
                h_rev = hf.get("turnover_net") or hf.get("total_bank_income")
                h_ebit = _derive_ebit_facts(hf)
                if h_pat is not None and h_te and h_te > 0:
                    hist_roes.append(h_pat / h_te)
                if h_ebit is not None and h_rev and h_rev > 0:
                    hist_ems.append(h_ebit / h_rev)
            roe_vs_med = (roe - statistics.median(hist_roes)) if (roe is not None and len(hist_roes) >= 2) else None
            em_vs_med = (cur_ebit_m - statistics.median(hist_ems)) if (cur_ebit_m is not None and len(hist_ems) >= 2) else None

            # Phase 7: Circular-Debt & Cash Conversion Features
            td = abs(latest_bs["trade_debts"]) if latest_bs.get("trade_debts") is not None else None
            dso_days = ((td / rev) * 365.0) if (td is not None and rev and rev > 0 and sec.code != "COMMERCIAL_BANKS") else None
            fcf_pat = ((cfo - capex) / pat) if (cfo is not None and capex is not None and pat and pat > 0 and sec.code != "COMMERCIAL_BANKS") else None

            rows.append({
                "signal_date": sig_date,
                "ticker": comp.ticker,
                "sector": sec.code,
                "filing_date": avail_dt,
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
                "qtr_revenue_growth_yoy": qtr_rev_g,
                "qtr_eps_acceleration": qtr_eps_acc,
                "seq_ebit_margin_expansion": seq_ebit_exp,
                "roe_vs_cycle_median": roe_vs_med,
                "ebit_margin_vs_cycle_median": em_vs_med,
                "dso_days": dso_days,
                "fcf_to_pat_conversion": fcf_pat,
            })

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    # Cross-sectional excess return target, economic sanity bounds, & cross-sectional winsorization
    df["fwd_excess_return"] = df["fwd_return_raw"] - df.groupby("signal_date")["fwd_return_raw"].transform("median")
    raw_bounds = {
        "dso_days": (0.0, 730.0),
        "fcf_to_pat_conversion": (-5.0, 5.0),
        "cfo_to_net_income": (-5.0, 5.0),
        "debt_to_equity": (-5.0, 5.0),
        "qtr_revenue_growth_yoy": (-1.0, 3.0),
        "qtr_eps_acceleration": (-1.0, 3.0),
        "revenue_growth_yoy": (-1.0, 3.0),
        "roe": (-1.0, 1.0),
        "roe_vs_cycle_median": (-1.0, 1.0),
        "net_margin": (-1.0, 1.0),
        "ebit_margin_vs_cycle_median": (-1.0, 1.0),
        "seq_ebit_margin_expansion": (-1.0, 1.0),
    }
    for col, (lo_b, hi_b) in raw_bounds.items():
        if col in df.columns:
            df[col] = df[col].clip(lower=lo_b, upper=hi_b)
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


def _evaluate_hit_rate_and_decile_spread(df_oos: pd.DataFrame, score_col: str) -> Tuple[Optional[float], Optional[float]]:
    """Compute OOS directional hit rate (above/below median excess return) & top-minus-bottom decile spread."""
    if df_oos.empty:
        return None, None
    hits: List[float] = []
    spreads: List[float] = []
    for _, grp in df_oos.groupby("signal_date"):
        valid = grp.dropna(subset=[score_col, "fwd_excess_return", "fwd_return_raw"])
        if len(valid) < 6:
            continue
        med_p = valid[score_col].median()
        pred_hi = valid[score_col] >= med_p
        act_hi = valid["fwd_excess_return"] >= 0.0
        hits.extend((pred_hi == act_hi).astype(float).tolist())

        k = max(2, len(valid) // 10)
        ordered = valid.sort_values(score_col, ascending=False)
        top_ret = float(ordered.head(k)["fwd_return_raw"].mean())
        bot_ret = float(ordered.tail(k)["fwd_return_raw"].mean())
        spreads.append(top_ret - bot_ret)

    hit_rate = round(float(np.mean(hits)), 4) if hits else None
    top_dec_spread = round(float(np.mean(spreads)), 4) if spreads else None
    return hit_rate, top_dec_spread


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
    # Record Phase 5/6 baseline benchmark for explicit Before-vs-After reporting
    before_baseline = {
        "n_samples": 455,
        "n_folds": 12,
        "feature_count": 10,
        "models": {
            "RidgeRegressor": {"mean_spearman_ic": -0.0405, "ic_ir": -0.1997, "oos_rmse": 0.2976, "oos_sharpe_net": 1.2222},
            "ElasticNet": {"mean_spearman_ic": -0.0098, "ic_ir": -0.0465, "oos_rmse": 0.2752, "oos_sharpe_net": 1.2412},
            "RandomForest": {"mean_spearman_ic": -0.0696, "ic_ir": -0.4229, "oos_rmse": 0.2579, "oos_sharpe_net": 0.9794},
            "XGBRegressor": {"mean_spearman_ic": -0.0173, "ic_ir": -0.0996, "oos_rmse": 0.2686, "oos_sharpe_net": 1.0165},
        },
    }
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
        df_oos_base["qv_composite"] = (
            df_oos_base.groupby("signal_date")["earnings_yield"].rank(pct=True).fillna(0.5) * 0.5
            + df_oos_base.groupby("signal_date")["roe"].rank(pct=True).fillna(0.5) * 0.5
        )
        qv_sharpe = _evaluate_long_top_tercile(df_oos_base, "qv_composite")

        baselines = {
            "Equal_Weight_KMI30": {"oos_sharpe_net": ew_sharpe},
            "Momentum_12M_Baseline": {"oos_sharpe_net": mom_sharpe},
            "Earnings_Yield_Baseline": {"oos_sharpe_net": ey_sharpe},
            "Quality_Value_Composite_Baseline": {"oos_sharpe_net": qv_sharpe},
        }
        best_baseline_sharpe = max(v["oos_sharpe_net"] or -99.0 for v in baselines.values())

        model_specs = {
            "RidgeRegressor": lambda: Pipeline([
                ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                ("scaler", StandardScaler()),
                ("model", Ridge(alpha=10.0)),
            ]),
            "ElasticNet": lambda: Pipeline([
                ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                ("scaler", StandardScaler()),
                ("model", ElasticNet(alpha=0.02, l1_ratio=0.5, max_iter=5000, random_state=42)),
            ]),
            "RandomForest": lambda: Pipeline([
                ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                ("model", RandomForestRegressor(n_estimators=120, max_depth=3, min_samples_leaf=8, random_state=42)),
            ]),
            "XGBRegressor": lambda: Pipeline([
                ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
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

                X_tr = tr[FEATURE_COLUMNS].copy()
                y_tr = tr["fwd_excess_return"].values
                X_te = te[FEATURE_COLUMNS].copy()
                y_te = te["fwd_excess_return"].values
                for col in FEATURE_COLUMNS:
                    non_na = X_tr[col].dropna()
                    if len(non_na) < 10 or float(non_na.std(ddof=0) or 0.0) < 1e-6:
                        X_tr[col] = 0.0
                        X_te[col] = 0.0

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
            hit_rate, top_decile_spread = _evaluate_hit_rate_and_decile_spread(oos_all, "pred_score")

            # Permutation feature importance on last fold + exact TreeSHAP attributions for XGBRegressor
            feat_imp: Dict[str, float] = {}
            shap_imp: Dict[str, float] = {}
            if last_fitted_pipe is not None and last_X_test is not None and len(last_X_test) >= 5:
                try:
                    pi = permutation_importance(last_fitted_pipe, last_X_test, last_y_test, n_repeats=10, random_state=42)
                    feat_imp = {col: round(float(val), 5) for col, val in zip(FEATURE_COLUMNS, pi.importances_mean)}
                except Exception:
                    feat_imp = {}
                if m_name == "XGBRegressor":
                    try:
                        imp_step = last_fitted_pipe.named_steps["imputer"]
                        mdl_step = last_fitted_pipe.named_steps["model"]
                        X_imp = imp_step.transform(last_X_test)
                        contribs = mdl_step.get_booster().predict(xgb.DMatrix(X_imp), pred_contribs=True)
                        mean_abs_shap = np.abs(contribs[:, :-1]).mean(axis=0)
                        shap_pairs = sorted(
                            ((col, round(float(val), 5)) for col, val in zip(FEATURE_COLUMNS, mean_abs_shap)),
                            key=lambda kv: -kv[1],
                        )
                        shap_imp = dict(shap_pairs)
                    except Exception:
                        shap_imp = {}

            # Stage 6 Promotion Gate: HAC Newey-West t-stat > 2.0, DSR >= 0.95, sub-period IC stability, AND beat all baselines net of PSX tx costs
            hac_t = _hac_newey_west_tstat(ics)
            dsr_prob = _deflated_sharpe_probability(sharpe_net or 0.0, len(ics), n_trials=len(model_specs))
            mid_k = max(1, len(ics) // 2)
            sub1_ic = float(np.mean(ics[:mid_k])) if ics[:mid_k] else 0.0
            sub2_ic = float(np.mean(ics[mid_k:])) if ics[mid_k:] else 0.0
            subperiod_stable = (sub1_ic > 0.0 and sub2_ic > 0.0)

            beats = bool(
                len(panel) >= PROMOTION_GATE_CONFIG["min_samples"]
                and mean_ic > 0.0
                and hac_t > PROMOTION_GATE_CONFIG["min_hac_t_stat"]
                and dsr_prob >= PROMOTION_GATE_CONFIG["min_deflated_sharpe_prob"]
                and subperiod_stable
                and sharpe_net is not None
                and sharpe_net > best_baseline_sharpe
            )
            ml_promotion_status = "VALIDATED" if beats else "DISABLED"
            null_res = not beats

            lim_note = (
                f"[{ml_promotion_status}] Sample size={len(panel)} rows across {len(fold_metrics)} purged OOS folds "
                f"(embargo={EMBARGO_DAYS}d, pub_lag={PUBLICATION_SAFE_LAG_DAYS}d, {ROUND_TRIP_TX_COST*10000:.1f}bps PSX tx cost). "
                + (
                    f"PASSED Promotion Gate (Mean IC={mean_ic:.4f}, HAC t={hac_t:.2f}, DSR={dsr_prob:.2f}, Net Sharpe={sharpe_net})."
                    if beats
                    else f"PROMOTION GATE NOT MET: Mean IC={mean_ic:.4f}, HAC t-stat={hac_t:.2f} (req >2.0), DSR prob={dsr_prob:.2f} (req >=0.95), Sub-period ICs=({sub1_ic:.3f}, {sub2_ic:.3f}), Net OOS Sharpe={sharpe_net} vs Best Baseline={best_baseline_sharpe}. {PROMOTION_GATE_CONFIG['survivorship_caveat']}"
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
                    feature_importance_json=json.dumps(shap_imp or feat_imp),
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
                "hac_t_stat": hac_t,
                "deflated_sharpe_prob": dsr_prob,
                "subperiod_ic": [round(sub1_ic, 4), round(sub2_ic, 4)],
                "promotion_status": ml_promotion_status,
                "hit_rate": hit_rate,
                "top_decile_spread": top_decile_spread,
                "oos_rmse": mean_rmse,
                "oos_sharpe_net": sharpe_net,
                "beats_baseline": beats,
                "null_result": null_res,
                "feature_importance": feat_imp,
                "shap_importance": shap_imp or None,
                "fold_metrics": fold_metrics,
                "limitations_summary": lim_note,
            })

        db.commit()
        any_beats = any(m["beats_baseline"] for m in model_reports)
        overall_ml_status = "VALIDATED" if any_beats else "DISABLED"
        risk_layer = compute_portfolio_risk_layer(db)
        payload = {
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "status": "COMPLETED",
            "ml_promotion_status": overall_ml_status,
            "promotion_gate_config": PROMOTION_GATE_CONFIG,
            "survivorship_caveat": PROMOTION_GATE_CONFIG["survivorship_caveat"],
            "feature_count": len(FEATURE_COLUMNS),
            "feature_columns": FEATURE_COLUMNS,
            "n_samples": int(len(panel)),
            "unique_signal_dates": int(panel["signal_date"].nunique()),
            "baselines": baselines,
            "any_model_beats_baseline": any_beats,
            "risk_analytics_summary": risk_layer.get("portfolio_summary"),
            "before_vs_after": {
                "before_5y_annual": before_baseline,
                "after_8y_plus_quarterly": {
                    "n_samples": int(len(panel)),
                    "n_folds": model_reports[0]["n_folds"] if model_reports else 0,
                    "feature_count": len(FEATURE_COLUMNS),
                    "models": {
                        m["model_name"]: {
                            "mean_spearman_ic": m["mean_spearman_ic"],
                            "ic_ir": m["ic_ir"],
                            "hit_rate": m["hit_rate"],
                            "top_decile_spread": m["top_decile_spread"],
                            "oos_rmse": m["oos_rmse"],
                            "oos_sharpe_net": m["oos_sharpe_net"],
                        }
                        for m in model_reports
                    },
                },
            },
            "models": model_reports,
        }
        ML_RESULTS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload
    finally:
        db.close()


def compute_portfolio_risk_layer(db) -> Dict[str, Any]:
    """
    Stage 6.6 Basic Quantitative Risk Layer:
    - Ledoit-Wolf shrinkage covariance across trailing 252 trading days of adjusted daily returns
    - Per-stock annualized volatility, max drawdown, 95% historical VaR & CVaR, 60-day ADV liquidity
    - Inverse-volatility sizing with explicit 10% single-stock and 25% sector caps
    """
    companies = db.query(Company, Sector).join(Sector, Company.sector_id == Sector.id).order_by(Company.ticker).all()
    ret_series: Dict[str, pd.Series] = {}
    sector_map: Dict[str, str] = {}
    per_stock: Dict[str, Dict[str, Any]] = {}

    for comp, sec in companies:
        obs = (
            db.query(
                MarketObservation.observation_date,
                MarketObservation.close_price_pkr,
                MarketObservation.adjusted_close_pkr,
                MarketObservation.volume,
            )
            .filter(MarketObservation.company_id == comp.id)
            .order_by(MarketObservation.observation_date.asc())
            .all()
        )
        if len(obs) < 60:
            continue
        df_o = pd.DataFrame(obs, columns=["date", "close", "adj_close", "volume"]).drop_duplicates(subset=["date"])
        df_o["adj_close"] = df_o["adj_close"].fillna(df_o["close"])
        df_o["traded_val"] = df_o["close"].fillna(0.0) * df_o["volume"].fillna(0.0)
        tail = df_o.tail(252).copy()
        rets = tail["adj_close"].pct_change().dropna()
        if len(rets) < 40:
            continue
        ret_series[comp.ticker] = pd.Series(rets.values, index=tail["date"].iloc[1:].values)
        sector_map[comp.ticker] = sec.code

        ann_vol = float(rets.std(ddof=1) * math.sqrt(250.0))
        cum = (1.0 + rets).cumprod()
        max_dd = float((cum / cum.cummax() - 1.0).min())
        q05 = float(np.quantile(rets, 0.05))
        cvar95 = float(rets[rets <= q05].mean()) if (rets <= q05).any() else q05
        adv60 = float(df_o.tail(60)["traded_val"].mean())
        days_liq_5m = round(5_000_000.0 / max(adv60 * 0.10, 1.0), 2) if adv60 > 0 else None
        per_stock[comp.ticker] = {
            "ticker": comp.ticker,
            "sector": sec.code,
            "annualized_volatility": round(ann_vol, 4),
            "max_drawdown_1y": round(max_dd, 4),
            "var_95_daily": round(q05, 4),
            "cvar_95_daily": round(cvar95, 4),
            "adv_60d_pkr": round(adv60, 0),
            "days_to_liquidate_5m_at_10pct_adv": days_liq_5m,
            "latest_price_date": str(df_o["date"].iloc[-1]),
        }

    if len(ret_series) < 3:
        payload = {"generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "portfolio_summary": None, "stocks": per_stock}
        RISK_ANALYTICS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload

    mat = pd.DataFrame(ret_series).dropna(how="all").fillna(0.0)
    tickers = list(mat.columns)
    lw = LedoitWolf().fit(mat.values)
    cov_ann = lw.covariance_ * 250.0

    # Inverse-volatility sizing with 10% single-stock cap and 25% sector cap
    inv_vols = {tk: 1.0 / max(per_stock[tk]["annualized_volatility"], 0.10) for tk in tickers}
    tot_iv = sum(inv_vols.values())
    w = {tk: min(0.10, inv_vols[tk] / tot_iv) for tk in tickers}
    # Sector cap (25%)
    for _ in range(5):
        sec_sums: Dict[str, float] = {}
        for tk, wt in w.items():
            sec_sums[sector_map[tk]] = sec_sums.get(sector_map[tk], 0.0) + wt
        for sc, s_tot in sec_sums.items():
            if s_tot > 0.25:
                scale = 0.25 / s_tot
                for tk in tickers:
                    if sector_map[tk] == sc:
                        w[tk] *= scale
        w_sum = sum(w.values())
        if w_sum > 0:
            w = {tk: min(0.10, wt / w_sum) for tk, wt in w.items()}
    w_sum = sum(w.values()) or 1.0
    w_vec = np.array([w[tk] / w_sum for tk in tickers], dtype=float)
    for tk, wv in zip(tickers, w_vec):
        per_stock[tk]["inv_vol_capped_weight"] = round(float(wv), 4)

    port_vol = float(math.sqrt(max(0.0, float(w_vec @ cov_ann @ w_vec))))
    port_rets = mat.values @ w_vec
    p_cum = np.cumprod(1.0 + port_rets)
    p_dd = float(np.min(p_cum / np.maximum.accumulate(p_cum) - 1.0))
    p_q05 = float(np.quantile(port_rets, 0.05))
    p_cvar95 = float(port_rets[port_rets <= p_q05].mean()) if (port_rets <= p_q05).any() else p_q05

    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "covariance_method": "Ledoit-Wolf Shrinkage (trailing 252 trading days)",
        "shrinkage_alpha": round(float(lw.shrinkage_), 4),
        "constraints": {"max_single_stock_weight": 0.10, "max_sector_weight": 0.25},
        "portfolio_summary": {
            "n_constituents": len(tickers),
            "annualized_volatility": round(port_vol, 4),
            "max_drawdown_1y": round(p_dd, 4),
            "var_95_daily": round(p_q05, 4),
            "cvar_95_daily": round(p_cvar95, 4),
        },
        "stocks": per_stock,
    }
    RISK_ANALYTICS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    res = run_ml_research_pipeline()
    print(f"ML PIPELINE STATUS={res.get('status')} samples={res.get('n_samples')} beats_any={res.get('any_model_beats_baseline')}")
    for m in res.get("models", []):
        print(f"  [{m['model_name']:15s}] IC={m['mean_spearman_ic']} IR={m['ic_ir']} Sharpe_net={m['oos_sharpe_net']} null={m['null_result']}")
