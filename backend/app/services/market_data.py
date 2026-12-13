"""
Phase 4: Market Data Service - Price, Adjusted Returns, Corporate Actions & Empirical Beta Fetcher.

Fetches 5-year daily OHLCV, adjusted close prices, cash dividends, and stock splits via yfinance (.KA)
plus latest official PSX Data Portal quote fallback, persists MarketObservation + CorporateAction,
and computes raw beta, Blume-adjusted beta, 52W range, annualized volatility, and 6M/12M momentum.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional

if TYPE_CHECKING:
    import pandas as pd

from backend.app.core import settings
from backend.app.core import SessionLocal
from backend.app.core import Company
from backend.app.core import CorporateAction, MarketObservation

logger = logging.getLogger(__name__)

from backend.app.core import ROOT_DIR as _ROOT_DIR
BENCHMARKS_PATH = _ROOT_DIR / "data/raw/metadata/psx_portal_financial_benchmarks.json"
MARKET_SUMMARY_PATH = _ROOT_DIR / "data/processed/market_summary.json"
MACRO_RATES_PATH = _ROOT_DIR / "data/raw/market/macro_rates.json"


def build_macro_rates() -> dict:
    """Build the macro rates dict from SBP official benchmarks and settings."""
    return {
        "risk_free_rate": settings.SBP_RISK_FREE_RATE,
        "sbp_policy_rate": settings.SBP_POLICY_RATE,
        "mtb_12m_yield": settings.SBP_MTB_12M_YIELD,
        "pib_10y_yield": settings.SBP_RISK_FREE_RATE,
        "equity_risk_premium": settings.EQUITY_RISK_PREMIUM,
        "country_risk_premium": settings.COUNTRY_RISK_PREMIUM,
        "default_terminal_growth": settings.DEFAULT_TERMINAL_GROWTH,
        "as_of_date": dt.date.today().isoformat(),
        "source": "State Bank of Pakistan (sbp.org.pk) — 10Y PIB Cut-Off 12.85% / Policy Rate 12.00% (MPC Oct 27, 2026)",
        "notes": (
            "Risk-free rate = SBP 10-Year Fixed-Rate PIB auction cut-off yield (12.85%); "
            "SBP Policy Rate = 12.00%; 12-Month MTB cut-off = 12.64%. "
            "ERP = Pakistan equity risk premium over risk-free rate. "
            "CRP = Country risk premium (Damodaran methodology for Pakistan)."
        ),
    }


def persist_macro_rates(output_path: Path = MACRO_RATES_PATH) -> dict:
    """Write macro rates to a JSON file. Idempotent: overwrites each run."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data = build_macro_rates()
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    logger.info(f"Macro rates persisted to {output_path}: {data}")
    return data


def load_macro_rates(path: Path = MACRO_RATES_PATH) -> dict:
    """Load macro rates from JSON file; fallback to settings if file missing."""
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    logger.warning(f"macro_rates.json not found at {path}; using settings defaults")
    return build_macro_rates()

YF_TICKER_OVERRIDES: dict[str, str] = {}


def psx_to_yf_ticker(ticker: str) -> str:
    return YF_TICKER_OVERRIDES.get(ticker, f"{ticker}.KA")


def _load_portal_quotes() -> Dict[str, Any]:
    if not BENCHMARKS_PATH.exists():
        return {}
    try:
        return json.loads(BENCHMARKS_PATH.read_text(encoding="utf-8")).get("companies", {}) or {}
    except Exception:
        return {}


def fetch_prices(
    ticker_psx: str,
    start_date: dt.date,
    end_date: dt.date,
    shares_outstanding_fallback: Optional[float] = None,
) -> pd.DataFrame:
    """
    Fetch daily unadjusted OHLCV + Adj Close + Dividends + Stock Splits from Yahoo Finance (.KA).
    Never invents synthetic prices; returns empty DataFrame if unavailable.
    """
    import pandas as pd
    import yfinance as yf

    yf_ticker = psx_to_yf_ticker(ticker_psx)
    ticker_obj = yf.Ticker(yf_ticker)

    shares = shares_outstanding_fallback
    if not shares:
        try:
            info = ticker_obj.info
            shares = info.get("sharesOutstanding") or info.get("impliedSharesOutstanding")
        except Exception:
            shares = None

    try:
        hist = ticker_obj.history(
            start=start_date.isoformat(),
            end=end_date.isoformat(),
            auto_adjust=False,
            actions=True,
        )
    except Exception as e:
        logger.error(f"{ticker_psx}: yfinance history fetch failed: {e}")
        return pd.DataFrame()

    if hist.empty:
        return pd.DataFrame()

    hist = hist.reset_index()
    # Clean column names robustly (handle multi-level or spaced names like "Adj Close", "Stock Splits")
    clean_cols = []
    for c in hist.columns:
        name = str(c[0] if isinstance(c, tuple) else c).strip().lower().replace(" ", "_")
        clean_cols.append(name)
    hist.columns = clean_cols

    if "date" in hist.columns:
        hist["date"] = pd.to_datetime(hist["date"]).dt.date
    elif "datetime" in hist.columns:
        hist["date"] = pd.to_datetime(hist["datetime"]).dt.date

    # yfinance may omit adj_close if auto_adjust differs; compute/keep fallback
    if "adj_close" not in hist.columns and "close" in hist.columns:
        hist["adj_close"] = hist["close"]

    hist["shares_outstanding"] = float(shares) if shares else 0.0
    hist["market_cap_pkr"] = (hist["close"] * float(shares)) if shares else 0.0
    return hist


def persist_market_observations(company: Company, df: pd.DataFrame, db_session, portal_info: Optional[Dict[str, Any]] = None) -> Dict[str, int]:
    """Idempotent upsert of MarketObservation + CorporateAction rows."""
    import pandas as pd

    obs_inserted = 0
    act_inserted = 0

    existing_obs: Dict[dt.date, MarketObservation] = {
        row.observation_date: row
        for row in db_session.query(MarketObservation)
        .filter(MarketObservation.company_id == company.id)
        .all()
    }
    existing_acts = {
        (row.action_type, row.ex_date)
        for row in db_session.query(CorporateAction)
        .filter(CorporateAction.company_id == company.id)
        .all()
    }

    shares_val = company.shares_outstanding or (
        float(portal_info["shares_outstanding"]) if portal_info and portal_info.get("shares_outstanding") else 0.0
    )

    if not df.empty:
        for _, row in df.iterrows():
            obs_date = row.get("date")
            close_v = row.get("close")
            if obs_date is None or close_v is None or pd.isna(close_v) or float(close_v) <= 0:
                continue

            adj_v = row.get("adj_close")
            adj_val = float(adj_v) if (adj_v is not None and not pd.isna(adj_v)) else float(close_v)
            row_shares = float(row.get("shares_outstanding") or shares_val or 0.0)
            mcap = float(close_v) * row_shares if row_shares > 0 else 0.0

            if obs_date in existing_obs:
                rec = existing_obs[obs_date]
                if rec.adjusted_close_pkr is None:
                    rec.adjusted_close_pkr = adj_val
            else:
                obs = MarketObservation(
                    company_id=company.id,
                    observation_date=obs_date,
                    close_price_pkr=float(close_v),
                    adjusted_close_pkr=adj_val,
                    open_price_pkr=float(row["open"]) if "open" in row and not pd.isna(row.get("open")) else None,
                    high_price_pkr=float(row["high"]) if "high" in row and not pd.isna(row.get("high")) else None,
                    low_price_pkr=float(row["low"]) if "low" in row and not pd.isna(row.get("low")) else None,
                    volume=float(row["volume"]) if "volume" in row and not pd.isna(row.get("volume")) else None,
                    shares_outstanding=row_shares,
                    market_cap_pkr=mcap,
                    source="yfinance/.KA",
                )
                db_session.add(obs)
                existing_obs[obs_date] = obs
                obs_inserted += 1

            div_v = row.get("dividends")
            if div_v is not None and not pd.isna(div_v) and float(div_v) > 0:
                if ("CASH_DIVIDEND", obs_date) not in existing_acts:
                    db_session.add(
                        CorporateAction(
                            company_id=company.id,
                            action_type="CASH_DIVIDEND",
                            ex_date=obs_date,
                            dividend_rate_pkr=float(div_v),
                            source="yfinance/.KA",
                        )
                    )
                    existing_acts.add(("CASH_DIVIDEND", obs_date))
                    act_inserted += 1

            split_v = row.get("stock_splits")
            if split_v is not None and not pd.isna(split_v) and float(split_v) not in (0.0, 1.0):
                if ("SPLIT", obs_date) not in existing_acts:
                    db_session.add(
                        CorporateAction(
                            company_id=company.id,
                            action_type="SPLIT",
                            ex_date=obs_date,
                            split_ratio=float(split_v),
                            source="yfinance/.KA",
                        )
                    )
                    existing_acts.add(("SPLIT", obs_date))
                    act_inserted += 1

    # Also ensure latest PSX Data Portal quote is captured if newer than or missing from yfinance
    if portal_info and portal_info.get("quote_close_pkr") and portal_info.get("quote_date"):
        try:
            q_date = dt.date.fromisoformat(str(portal_info["quote_date"]))
            q_close = float(portal_info["quote_close_pkr"])
            if q_date not in existing_obs and q_close > 0:
                db_session.add(
                    MarketObservation(
                        company_id=company.id,
                        observation_date=q_date,
                        close_price_pkr=q_close,
                        adjusted_close_pkr=q_close,
                        shares_outstanding=shares_val,
                        market_cap_pkr=q_close * shares_val if shares_val > 0 else 0.0,
                        source="PSX Data Portal",
                    )
                )
                obs_inserted += 1
        except Exception:
            pass

    db_session.commit()
    return {"observations_inserted": obs_inserted, "actions_inserted": act_inserted}


def compute_market_analytics(db_session) -> Dict[str, Any]:
    """
    Compute empirical beta vs Equal-Weight KMI-30 proxy (and ^KSE where available),
    Blume-adjusted beta, 52W high/low, annualized volatility, and 6M/12M momentum.
    Updates Company.latest_price_pkr / market_cap_pkr if needed and saves market_summary.json.
    """
    import numpy as np
    import pandas as pd

    MARKET_SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    companies = db_session.query(Company).order_by(Company.ticker).all()

    # Load daily return matrix using adjusted close (or close fallback)
    price_series_map: Dict[str, pd.Series] = {}
    raw_close_map: Dict[str, pd.Series] = {}

    for comp in companies:
        rows = (
            db_session.query(
                MarketObservation.observation_date,
                MarketObservation.close_price_pkr,
                MarketObservation.adjusted_close_pkr,
            )
            .filter(MarketObservation.company_id == comp.id)
            .order_by(MarketObservation.observation_date.asc())
            .all()
        )
        if not rows:
            continue
        dates = [r[0] for r in rows]
        raw_s = pd.Series([float(r[1]) for r in rows], index=pd.to_datetime(dates))
        adj_s = pd.Series([float(r[2] if r[2] is not None else r[1]) for r in rows], index=pd.to_datetime(dates))
        raw_close_map[comp.ticker] = raw_s[~raw_s.index.duplicated(keep="last")]
        price_series_map[comp.ticker] = adj_s[~adj_s.index.duplicated(keep="last")]

    if not price_series_map:
        return {"companies": {}}

    adj_df = pd.DataFrame(price_series_map).sort_index()
    daily_rets = adj_df.pct_change()
    # Mask single-day Yahoo Finance split-glitch jumps exceeding PSX daily circuit breakers
    daily_rets = daily_rets.where(daily_rets.abs() <= 0.25).dropna(how="all")
    # Universe equal-weight index daily return (strictly from constituent prices)
    mkt_ret = daily_rets.mean(axis=1, skipna=True).dropna()

    summary: Dict[str, Any] = {}
    for comp in companies:
        t = comp.ticker
        s_raw = raw_close_map.get(t)
        s_adj = price_series_map.get(t)
        if s_raw is None or s_raw.empty:
            summary[t] = {"has_data": False}
            continue

        latest_date = s_raw.index.max().date()
        latest_close = float(s_raw.iloc[-1])

        # Keep Company table's latest price in sync with latest observation if empty
        if comp.latest_price_pkr is None or (comp.latest_price_date and latest_date >= comp.latest_price_date):
            comp.latest_price_pkr = latest_close
            comp.latest_price_date = latest_date
            if comp.shares_outstanding:
                comp.market_cap_pkr = latest_close * comp.shares_outstanding

        # 52W high/low from raw unadjusted closes over last 252 trading days (or 365 calendar days)
        cutoff_52w = s_raw.index.max() - pd.Timedelta(days=365)
        w52 = s_raw[s_raw.index >= cutoff_52w]
        high_52w = float(w52.max()) if not w52.empty else None
        low_52w = float(w52.min()) if not w52.empty else None

        # Returns & Volatility from split/dividend adjusted series (past ~126 & ~252 trading days)
        stock_r = daily_rets[t].dropna() if t in daily_rets.columns else pd.Series(dtype=float)
        ann_vol = float(stock_r.tail(252).std() * math.sqrt(252)) if len(stock_r) >= 30 else None

        ret_6m = (float(s_adj.iloc[-1] / s_adj.iloc[-126] - 1.0)) if len(s_adj) > 126 and s_adj.iloc[-126] > 0 else None
        ret_12m = (float(s_adj.iloc[-1] / s_adj.iloc[-252] - 1.0)) if len(s_adj) > 252 and s_adj.iloc[-252] > 0 else None

        raw_beta = None
        blume_beta = None
        if len(stock_r) >= 60:
            aligned = pd.concat([stock_r, mkt_ret], axis=1, join="inner").dropna()
            aligned = aligned.tail(504)  # 2-year rolling empirical window
            if len(aligned) >= 60:
                cov_m = np.cov(aligned.iloc[:, 0].values, aligned.iloc[:, 1].values)
                var_m = float(cov_m[1, 1])
                if var_m > 1e-12:
                    raw_beta = round(float(cov_m[0, 1] / var_m), 4)
                    # Clamp extreme outliers weakly then apply Blume smoothing: 0.67*raw + 0.33*1.0
                    raw_clamped = max(0.2, min(2.2, raw_beta))
                    blume_beta = round(0.67 * raw_clamped + 0.33 * 1.0, 4)

        summary[t] = {
            "has_data": True,
            "observations": int(len(s_raw)),
            "first_date": s_raw.index.min().date().isoformat(),
            "latest_date": latest_date.isoformat(),
            "latest_close_pkr": round(latest_close, 2),
            "high_52w": round(high_52w, 2) if high_52w else None,
            "low_52w": round(low_52w, 2) if low_52w else None,
            "raw_beta": raw_beta,
            "blume_adjusted_beta": blume_beta,
            "annualized_volatility": round(ann_vol, 4) if ann_vol is not None else None,
            "return_6m": round(ret_6m, 4) if ret_6m is not None else None,
            "return_12m": round(ret_12m, 4) if ret_12m is not None else None,
        }

    db_session.commit()
    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "benchmark_proxy": "Equal-Weight KMI-30 Universe Daily Return Index",
        "companies": summary,
    }
    MARKET_SUMMARY_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def run_market_data_fetch(tickers: Optional[List[str]] = None, years: int = 5) -> Dict[str, Any]:
    """Fetch 5-year OHLCV, corporate actions, and compute empirical betas for all 30 companies."""
    portal_map = _load_portal_quotes()
    end_date = dt.date.today() + dt.timedelta(days=1)
    start_date = end_date - dt.timedelta(days=years * 365 + 15)

    db = SessionLocal()
    try:
        q = db.query(Company).order_by(Company.ticker)
        if tickers:
            q = q.filter(Company.ticker.in_([t.upper() for t in tickers]))
        companies = q.all()

        results: List[Dict[str, Any]] = []
        for comp in companies:
            pinfo = portal_map.get(comp.ticker, {})
            shares_fb = comp.shares_outstanding or pinfo.get("shares_outstanding")
            df = fetch_prices(comp.ticker, start_date, end_date, shares_outstanding_fallback=shares_fb)
            persisted = persist_market_observations(comp, df, db, portal_info=pinfo)
            results.append(
                {
                    "ticker": comp.ticker,
                    "fetched_rows": len(df),
                    "observations_inserted": persisted["observations_inserted"],
                    "actions_inserted": persisted["actions_inserted"],
                }
            )
            print(
                f"[{comp.ticker:8s}] fetched={len(df):4d} obs_new={persisted['observations_inserted']:4d} "
                f"actions_new={persisted['actions_inserted']:2d}"
            )

        analytics = compute_market_analytics(db)
        return {
            "tickers_processed": len(results),
            "results": results,
            "analytics_summary": {
                t: v.get("blume_adjusted_beta")
                for t, v in analytics.get("companies", {}).items()
            },
        }
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    macro = persist_macro_rates()
    res = run_market_data_fetch(years=5)
    print(f"\nMARKET DATA COMPLETE: {res['tickers_processed']} companies processed. Macro RF={macro['risk_free_rate']}")
