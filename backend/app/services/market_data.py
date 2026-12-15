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
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    import pandas as pd

from backend.app.core import settings
from backend.app.core import SessionLocal
from backend.app.core import Company
from backend.app.core import CorporateAction, MarketObservation

logger = logging.getLogger(__name__)

from backend.app.core import ROOT_DIR as _ROOT_DIR
BENCHMARKS_PATH = _ROOT_DIR / "data/raw/metadata/psx_portal_financial_benchmarks.json"
VERIFIED_CA_PATH = _ROOT_DIR / "data/raw/metadata/verified_corporate_actions.json"
MARKET_SUMMARY_PATH = _ROOT_DIR / "data/processed/market_summary.json"
MACRO_RATES_PATH = _ROOT_DIR / "data/raw/market/macro_rates.json"
LIVE_MONITOR_CHECKPOINT_PATH = _ROOT_DIR / "data/processed/live_monitor_checkpoint.json"


def build_macro_rates() -> dict:
    """Build the macro rates dict from SBP official benchmarks with full observation/effective provenance."""
    wacc_floor = round(settings.SBP_RISK_FREE_RATE + 0.01, 6)
    return {
        "schema_version": "2.0.0",
        "risk_free_rate": settings.SBP_RISK_FREE_RATE,
        "sbp_policy_rate": settings.SBP_POLICY_RATE,
        "mtb_12m_yield": settings.SBP_MTB_12M_YIELD,
        "pib_10y_yield": settings.SBP_RISK_FREE_RATE,
        "equity_risk_premium": settings.EQUITY_RISK_PREMIUM,
        "country_risk_premium": settings.COUNTRY_RISK_PREMIUM,
        "default_terminal_growth": settings.DEFAULT_TERMINAL_GROWTH,
        "wacc_sovereign_floor_spread_bps": 100,
        "wacc_sovereign_floor": wacc_floor,
        "wacc_sovereign_floor_rationale": (
            "Domestic PKR corporate WACC is floored at SBP 10Y Fixed-Rate PIB Cut-Off Yield + 100 bps "
            f"({settings.SBP_RISK_FREE_RATE*100:.2f}% + 1.00% = {wacc_floor*100:.2f}%) so heavily levered firms "
            "cannot receive sub-sovereign discount rates from after-tax debt shields."
        ),
        "observation_date": "2026-11-04",
        "effective_date": "2026-11-04",
        "sbp_policy_effective_date": "2026-10-27",
        "as_of_date": dt.date.today().isoformat(),
        "source": "State Bank of Pakistan (sbp.org.pk) — 10Y Fixed-Rate PIB Cut-Off 12.85% (Auction Nov 4, 2026) / Policy Rate 12.00% (MPC Oct 27, 2026)",
        "source_url": "https://www.sbp.org.pk/ecodata/index2.asp",
        "secondary_source_url": "https://www.sbp.org.pk/m_policy/index.asp",
        "erp_crp_source": "Damodaran Country Default Spreads & Risk Premiums (Pakistan CRP = 4.00%, ERP = 6.50%)",
        "notes": (
            "Risk-free rate = SBP 10-Year Fixed-Rate PIB auction cut-off yield (12.85%, observed Nov 4, 2026); "
            "SBP Policy Rate = 12.00% (effective Oct 27, 2026); 12-Month MTB cut-off = 12.64%. "
            "ERP = Pakistan equity risk premium over risk-free rate. "
            "CRP = Country risk premium (Damodaran methodology for Pakistan)."
        ),
    }


def persist_macro_rates(output_path: Path = MACRO_RATES_PATH) -> dict:
    """Write macro rates to JSON, preserving curated historical_schedule if already present."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    existing_sched = None
    if output_path.exists():
        try:
            existing_sched = json.loads(output_path.read_text(encoding="utf-8")).get("historical_schedule")
        except Exception:
            existing_sched = None
    data = build_macro_rates()
    if existing_sched:
        data["historical_schedule"] = existing_sched
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    logger.info(f"Macro rates persisted to {output_path}: {data}")
    return data


def load_macro_rates(
    path: Path = MACRO_RATES_PATH,
    as_of_date: Optional[dt.date | str] = None,
) -> dict:
    """
    Load macro rates from JSON file with optional point-in-time `as_of_date` resolution
    against `historical_schedule` so historical valuations remain reproducible.
    """
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        logger.warning(f"macro_rates.json not found at {path}; using settings defaults")
        data = build_macro_rates()

    if as_of_date is not None and isinstance(data.get("historical_schedule"), list):
        target_str = as_of_date.isoformat() if isinstance(as_of_date, dt.date) else str(as_of_date)[:10]
        eligible = [
            entry
            for entry in data["historical_schedule"]
            if isinstance(entry, dict) and str(entry.get("effective_date", "")) <= target_str
        ]
        if eligible:
            eligible.sort(key=lambda x: str(x.get("effective_date", "")))
            chosen = eligible[-1]
            resolved = dict(data)
            for k in ("risk_free_rate", "pib_10y_yield", "sbp_policy_rate", "mtb_12m_yield", "wacc_sovereign_floor", "observation_date", "effective_date", "source"):
                if chosen.get(k) is not None:
                    resolved[k] = chosen[k]
            resolved["resolved_as_of_date"] = target_str
            return resolved
    return data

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


def repair_split_adjusted_series(
    adj_values: List[float],
    circuit_limit: float = 0.25,
) -> Tuple[List[float], List[Dict[str, Any]]]:
    """
    Deterministically repair unadjusted corporate-action split/bonus cliffs and 1-5 day
    Yahoo Finance (.KA) pre-split glitch pockets in an adjusted-close series, working
    backward from the latest post-split price so raw close prices remain untouched.

    Never fabricates or interpolates prices: every adjustment applies an exact clean
    split/bonus ratio (e.g., 5:1, 9:1, 2.5:1) verified by step continuity across the jump.
    Returns (cleaned_series, audit_events).
    """
    n = len(adj_values)
    if n < 2:
        return list(adj_values), []

    vals = [float(v) for v in adj_values]
    events: List[Dict[str, Any]] = []
    # Common PSX split / bonus multiples (exact rational ratios)
    candidate_ratios = (
        1.1, 1.15, 1.2, 1.25, 1.3, 1.5, 1.75, 2.0, 2.5, 3.0,
        4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0,
    )

    def _snap_ratio(raw_r: float) -> Optional[float]:
        for cr in candidate_ratios:
            if abs(raw_r - cr) / cr <= 0.12:
                return cr
        return None

    # Walk backward from most recent observation (anchor = latest post-split basis)
    i = n - 1
    while i > 0:
        cur_v = vals[i]
        prev_v = vals[i - 1]
        if cur_v <= 0 or prev_v <= 0:
            i -= 1
            continue
        daily_ret = (cur_v / prev_v) - 1.0
        if abs(daily_ret) <= circuit_limit:
            i -= 1
            continue

        # Case A: Upward jump (cur_v >> prev_v) -> prev_v is the end of a short Yahoo pre-split pocket
        # that ALREADY sits on a lower basis than cur_v; look back up to 10 days for matching drop.
        if cur_v > prev_v:
            raw_r = cur_v / prev_v
            ratio = _snap_ratio(raw_r)
            if ratio is not None:
                pocket_start = None
                for j in range(i - 1, max(-1, i - 12), -1):
                    if j == 0:
                        break
                    if vals[j - 1] > 0 and abs((vals[j - 1] / vals[j]) - ratio) / ratio <= 0.15:
                        pocket_start = j
                        break
                if pocket_start is not None:
                    # Bring pocket back onto surrounding pre-split basis so the main split step handles all history uniformly
                    for k in range(pocket_start, i):
                        vals[k] = round(vals[k] * ratio, 6)
                    events.append({
                        "type": "YAHOO_PRE_SPLIT_GLITCH_POCKET",
                        "start_idx": pocket_start,
                        "end_idx": i - 1,
                        "multiplier_applied": ratio,
                    })
                    continue

        # Case B: Downward cliff (prev_v >> cur_v) -> unadjusted split/bonus went ex at index i.
        # Backward-adjust all observations [0 .. i-1] by dividing by exact split ratio.
        if prev_v > cur_v:
            raw_r = prev_v / cur_v
            ratio = _snap_ratio(raw_r)
            if ratio is not None:
                for k in range(0, i):
                    vals[k] = round(vals[k] / ratio, 6)
                events.append({
                    "type": "BACKWARD_SPLIT_ADJUSTMENT",
                    "ex_idx": i,
                    "divisor_applied": ratio,
                })
                i -= 1
                continue

        i -= 1

    return vals, events


def repair_database_adjusted_closes(db_session) -> Dict[str, Any]:
    """
    Audited one-pass repair of unadjusted split/bonus cliffs in MarketObservation.adjusted_close_pkr
    across all registered companies. Raw close_price_pkr is NEVER modified.
    """
    companies = db_session.query(Company).order_by(Company.ticker).all()
    repaired_summary: Dict[str, Any] = {}
    total_rows_updated = 0

    for comp in companies:
        rows = (
            db_session.query(MarketObservation)
            .filter(MarketObservation.company_id == comp.id)
            .order_by(MarketObservation.observation_date.asc())
            .all()
        )
        if len(rows) < 2:
            continue
        orig = [float(r.adjusted_close_pkr if r.adjusted_close_pkr is not None else r.close_price_pkr) for r in rows]
        cleaned, events = repair_split_adjusted_series(orig)
        if not events:
            continue
        changed = 0
        for row, old_v, new_v in zip(rows, orig, cleaned):
            if abs(old_v - new_v) > 1e-4:
                row.adjusted_close_pkr = round(new_v, 4)
                changed += 1
        if changed > 0:
            total_rows_updated += changed
            repaired_summary[comp.ticker] = {
                "rows_updated": changed,
                "events": [
                    {
                        **ev,
                        "date": rows[ev.get("ex_idx", ev.get("start_idx", 0))].observation_date.isoformat(),
                    }
                    for ev in events
                ],
            }
    if total_rows_updated > 0:
        db_session.commit()
    return {"total_rows_updated": total_rows_updated, "companies": repaired_summary}


def reconcile_verified_corporate_actions(db_session) -> Dict[str, Any]:
    """
    Reconcile CorporateAction rows against independently verified official PSX notices &
    audited Annual Report notes (verified_corporate_actions.json). Never modifies raw close_price_pkr.
    """
    if not VERIFIED_CA_PATH.exists():
        return {"verified_actions_checked": 0, "updated": 0, "inserted": 0, "audit": []}
    try:
        spec = json.loads(VERIFIED_CA_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning(f"Failed loading {VERIFIED_CA_PATH}: {exc}")
        return {"verified_actions_checked": 0, "updated": 0, "inserted": 0, "audit": []}

    updated = 0
    inserted = 0
    audit_entries: List[Dict[str, Any]] = []
    comp_map = {c.ticker: c for c in db_session.query(Company).all()}

    for item in spec.get("actions", []):
        ticker = str(item.get("ticker", "")).upper()
        comp = comp_map.get(ticker)
        if not comp:
            continue
        ex_dt = dt.date.fromisoformat(item["ex_date"])
        rec_dt = dt.date.fromisoformat(item["record_date"]) if item.get("record_date") else None
        ann_dt = dt.date.fromisoformat(item["announcement_date"]) if item.get("announcement_date") else None
        act_type = str(item["action_type"])
        split_r = float(item["split_ratio"]) if item.get("split_ratio") is not None else None
        bonus_p = float(item["bonus_percentage"]) if item.get("bonus_percentage") is not None else None
        official_src = str(item.get("official_source") or "PSX Official Notice")

        # Match existing non-dividend corporate action on same ex_date
        existing = (
            db_session.query(CorporateAction)
            .filter(
                CorporateAction.company_id == comp.id,
                CorporateAction.ex_date == ex_dt,
                CorporateAction.action_type != "CASH_DIVIDEND",
            )
            .first()
        )
        if existing:
            changed = (
                existing.action_type != act_type
                or existing.record_date != rec_dt
                or existing.announcement_date != ann_dt
                or existing.bonus_percentage != bonus_p
                or existing.split_ratio != split_r
                or existing.source != official_src
            )
            if changed:
                existing.action_type = act_type
                existing.record_date = rec_dt
                existing.announcement_date = ann_dt
                existing.bonus_percentage = bonus_p
                existing.split_ratio = split_r
                existing.source = official_src
                updated += 1
        else:
            db_session.add(
                CorporateAction(
                    company_id=comp.id,
                    action_type=act_type,
                    ex_date=ex_dt,
                    record_date=rec_dt,
                    announcement_date=ann_dt,
                    bonus_percentage=bonus_p,
                    split_ratio=split_r,
                    source=official_src,
                )
            )
            inserted += 1

        # Verify continuity in DB adjusted_close_pkr around official ex_date (+/- 20d)
        obs = (
            db_session.query(MarketObservation.observation_date, MarketObservation.close_price_pkr, MarketObservation.adjusted_close_pkr)
            .filter(
                MarketObservation.company_id == comp.id,
                MarketObservation.observation_date >= ex_dt - dt.timedelta(days=30),
                MarketObservation.observation_date <= ex_dt + dt.timedelta(days=20),
            )
            .order_by(MarketObservation.observation_date.asc())
            .all()
        )
        max_adj_jump = 0.0
        raw_cliffs = 0
        for i in range(1, len(obs)):
            p0, p1 = obs[i - 1][1], obs[i][1]
            a0, a1 = obs[i - 1][2], obs[i][2]
            if p0 and p1 and abs(p1 / p0 - 1.0) > 0.25:
                raw_cliffs += 1
            if a0 and a1 and a0 > 0:
                max_adj_jump = max(max_adj_jump, abs(a1 / a0 - 1.0))

        audit_entries.append({
            "ticker": ticker,
            "action_type": act_type,
            "ex_date": item["ex_date"],
            "record_date": item.get("record_date"),
            "announcement_date": item.get("announcement_date"),
            "effective_resumption_date": item.get("effective_resumption_date"),
            "official_multiplier": split_r,
            "bonus_percentage": bonus_p,
            "official_source": official_src,
            "vendor_quirk_audit": item.get("vendor_quirk_audit"),
            "raw_prices_preserved": True,
            "raw_cliffs_around_event": raw_cliffs,
            "max_adjusted_daily_jump_around_event": round(max_adj_jump, 4),
            "reconciled": max_adj_jump <= 0.20,
        })

    if updated or inserted:
        db_session.commit()
    return {
        "verified_actions_checked": len(audit_entries),
        "updated": updated,
        "inserted": inserted,
        "audit": audit_entries,
    }


def compute_market_analytics(db_session) -> Dict[str, Any]:
    """
    Compute empirical beta vs Equal-Weight KMI-30 proxy (and ^KSE where available),
    Blume-adjusted beta, 52W high/low, annualized volatility, and 6M/12M momentum.
    Updates Company.latest_price_pkr / market_cap_pkr if needed and saves market_summary.json.
    """
    import numpy as np
    import pandas as pd

    MARKET_SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Ensure any unadjusted Yahoo Finance split/bonus cliffs are deterministically normalized first
    repair_report = repair_database_adjusted_closes(db_session)
    ca_audit = reconcile_verified_corporate_actions(db_session)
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
    # Mask any residual data-feed glitch jumps exceeding PSX daily circuit breakers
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

        # 52W high/low on split-adjusted basis scaled to current price basis (prevents pre-split highs after 5:1/9:1 splits)
        cutoff_52w = s_adj.index.max() - pd.Timedelta(days=365)
        w52 = s_adj[s_adj.index >= cutoff_52w]
        scale_to_curr = (latest_close / float(s_adj.iloc[-1])) if (not s_adj.empty and float(s_adj.iloc[-1]) > 0) else 1.0
        high_52w = float(w52.max()) * scale_to_curr if not w52.empty else None
        low_52w = float(w52.min()) * scale_to_curr if not w52.empty else None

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
        "split_repairs_applied": repair_report,
        "corporate_action_audit": ca_audit,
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


# ---------------------------------------------------------------------------
# Stage 10: Automated Daily PSX Market-Data Sync & PUCARS Filing Monitor
# ---------------------------------------------------------------------------

def _parse_float_token(raw: Optional[str]) -> Optional[float]:
    if not raw:
        return None
    cleaned = raw.replace("Rs.", "").replace("PKR", "").replace(",", "").strip()
    try:
        return float(cleaned)
    except Exception:
        return None


def _parse_psx_quote_date(raw: Optional[str]) -> Optional[dt.date]:
    """Parse PSX quote date strings like '^ As of Fri, Dec 11, 2026 4:43 PM'."""
    if not raw:
        return None
    import re
    m = re.search(r"([A-Z][a-z]{2}\s+\d{1,2},\s+\d{4})", raw)
    if not m:
        return None
    try:
        return dt.datetime.strptime(m.group(1), "%b %d, %Y").date()
    except Exception:
        return None


def _classify_pucars_announcement(title: str) -> str:
    t = title.lower()
    if "other than financial results" in t:
        return "OTHER"
    if "annual report" in t or "annual financial statements" in t or "annual audited" in t:
        return "ANNUAL_REPORT"
    if any(k in t for k in ("quarterly report", "half yearly", "half-yearly", "nine months", "first quarter", "third quarter")):
        return "QUARTERLY_REPORT"
    if "financial results" in t:
        return "FINANCIAL_RESULTS"
    if any(k in t for k in ("dividend", "bonus", "split", "sub-division", "right shares", "book closure")):
        return "CORPORATE_ACTION"
    return "OTHER"


def _extract_period_end_from_announcement(title: str) -> Optional[dt.date]:
    """Extract period-end date from PUCARS filing titles like 'Period Ended September 30, 2026' or '30-09-2026'."""
    import re
    m_iso = re.search(r"(20\d{2})-(\d{2})-(\d{2})", title)
    if m_iso:
        try:
            return dt.date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except Exception:
            pass
    m_dmy = re.search(r"(\d{1,2})[-/](\d{1,2})[-/](20\d{2})", title)
    if m_dmy:
        try:
            return dt.date(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))
        except Exception:
            pass
    m_txt = re.search(
        r"(?:(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})|(\d{1,2})(?:st|nd|rd|th)?\s+(January|February|March|April|May|June|July|August|September|October|November|December),?\s+(20\d{2}))",
        title,
        re.I,
    )
    if m_txt:
        months = {
            "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
            "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
        }
        try:
            if m_txt.group(1):
                return dt.date(int(m_txt.group(3)), months[m_txt.group(1).lower()], int(m_txt.group(2)))
            return dt.date(int(m_txt.group(6)), months[m_txt.group(5).lower()], int(m_txt.group(4)))
        except Exception:
            pass
    return None


def parse_psx_company_page(html: str, ticker: str) -> Dict[str, Any]:
    """
    Deterministic parser for official PSX Data Portal company page (https://dps.psx.com.pk/company/<TICKER>).
    Extracts closing quote, session date, OHLCV stats, and PUCARS filings/announcements with PDF links.
    """
    import re
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    close_el = soup.select_one(".quote__close")
    date_el = soup.select_one(".quote__date")

    close_pkr = _parse_float_token(close_el.get_text(" ", strip=True) if close_el else None)
    quote_date_raw = date_el.get_text(" ", strip=True) if date_el else None
    quote_date = _parse_psx_quote_date(quote_date_raw)

    stats_map: Dict[str, str] = {}
    for item in soup.select(".stats_item"):
        lbl = item.select_one(".stats_label")
        val = item.select_one(".stats_value")
        if lbl and val:
            stats_map[lbl.get_text(" ", strip=True).upper()] = val.get_text(" ", strip=True)

    open_pkr = _parse_float_token(stats_map.get("OPEN"))
    high_pkr = _parse_float_token(stats_map.get("HIGH"))
    low_pkr = _parse_float_token(stats_map.get("LOW"))
    volume = _parse_float_token(stats_map.get("VOLUME"))

    announcements: List[Dict[str, Any]] = []
    seen_keys: set[Tuple[str, str]] = set()
    for tr in soup.select("#announcements table tr, .company__announcements table tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        date_str = tds[0].get_text(" ", strip=True)
        title = tds[1].get_text(" ", strip=True)
        if not title:
            continue
        ann_dt = _parse_psx_quote_date(date_str)
        pdf_href = None
        doc_id = None
        for a in tr.find_all("a", href=True):
            href = str(a["href"]).strip()
            if "/download/document/" in href and href.lower().endswith(".pdf"):
                pdf_href = href if href.startswith("http") else f"https://dps.psx.com.pk{href}"
                m_id = re.search(r"/download/document/(\d+)\.pdf", href)
                doc_id = m_id.group(1) if m_id else href
                break
        dedup_key = (ann_dt.isoformat() if ann_dt else date_str, doc_id or title[:80])
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        announcements.append({
            "ticker": ticker.upper(),
            "announcement_date": ann_dt.isoformat() if ann_dt else None,
            "announcement_date_raw": date_str,
            "title": title,
            "category": _classify_pucars_announcement(title),
            "doc_id": doc_id,
            "pdf_url": pdf_href,
        })

    return {
        "ticker": ticker.upper(),
        "close_price_pkr": close_pkr,
        "quote_date": quote_date.isoformat() if quote_date else None,
        "quote_date_raw": quote_date_raw,
        "open_price_pkr": open_pkr,
        "high_price_pkr": high_pkr,
        "low_price_pkr": low_pkr,
        "volume": volume,
        "circuit_breaker_range": stats_map.get("CIRCUIT BREAKER"),
        "range_52w": stats_map.get("52-WEEK RANGE ^") or stats_map.get("52-WEEK RANGE"),
        "announcements": announcements,
    }


def _check_psx_circuit_breaker(prev_close: Optional[float], new_close: float) -> Tuple[bool, Optional[str]]:
    """Validate daily price move against PSX official circuit limits (±10% above PKR 20, ±PKR 1.00 <= PKR 20)."""
    if prev_close is None or prev_close <= 0 or new_close <= 0:
        return True, None
    if prev_close <= 20.0:
        limit = 1.05  # PKR 1.00 official flat limit + tiny tick buffer
        if abs(new_close - prev_close) > limit:
            return False, f"Move {prev_close:.2f}->{new_close:.2f} exceeds PSX flat ±PKR 1.00 limit"
    else:
        pct = abs(new_close / prev_close - 1.0)
        if pct > 0.115:  # ±10% official limit + small multi-day/rounding buffer
            return False, f"Move {prev_close:.2f}->{new_close:.2f} ({pct*100:.1f}%) exceeds PSX ±10% circuit limit"
    return True, None


def sync_psx_daily_and_pucars(
    tickers: Optional[List[str]] = None,
    dry_run: bool = False,
    polite_delay_sec: float = 0.35,
    max_retries: int = 3,
    timeout_sec: int = 15,
    checkpoint_path: Path = LIVE_MONITOR_CHECKPOINT_PATH,
    db_session=None,
) -> Dict[str, Any]:
    """
    Production-ready daily PSX market-data sync & PUCARS filing monitor:
    - Politely queries official https://dps.psx.com.pk/company/<TICKER> with retry/backoff & delay.
    - Prevents duplicate observations via (company_id, observation_date) & cross-checks dual-source variance.
    - Enforces PSX daily circuit-breaker anomaly guards before writing new prices (never alters raw history).
    - Scans PUCARS announcements for newly published Annual/Quarterly/Result PDFs vs DB max publication_date.
    - Persists durable checkpoint in DB (`pipeline_artifacts`) + local JSON + IngestionLog audit row + alerts.
    """
    import hashlib
    import time
    import requests
    from sqlalchemy import func
    from backend.app.core import FinancialStatement, IngestionLog, load_pipeline_artifact, upsert_pipeline_artifact

    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

    headers = {
        "User-Agent": "PSX-KMI30-Research-Monitor/1.0 (Decision-Support Academic/Research Platform)",
        "Accept": "text/html,application/xhtml+xml",
    }

    owns_session = db_session is None
    db = db_session if db_session is not None else SessionLocal()
    prev_cp: Dict[str, Any] = load_pipeline_artifact(
        db,
        "live_monitor_checkpoint",
        fallback_path=checkpoint_path,
        allow_file_fallback=True,
    ) or {}
    try:
        q = db.query(Company).order_by(Company.ticker)
        if tickers:
            q = q.filter(Company.ticker.in_([t.upper() for t in tickers]))
        companies = q.all()

        alerts: List[Dict[str, Any]] = []
        per_ticker: Dict[str, Any] = {}
        new_filings_pending: List[Dict[str, Any]] = []
        failed_tickers: List[str] = []
        new_prices_inserted = 0
        duplicates_prevented = 0
        dual_source_checked = 0
        dual_source_matches = 0
        dual_source_mismatches = 0

        for idx, comp in enumerate(companies):
            t = comp.ticker
            if idx > 0 and polite_delay_sec > 0:
                time.sleep(polite_delay_sec)

            url = f"https://dps.psx.com.pk/company/{t}"
            html_body: Optional[str] = None
            last_err: Optional[str] = None
            for attempt in range(1, max_retries + 1):
                try:
                    resp = requests.get(url, headers=headers, timeout=timeout_sec)
                    if resp.status_code == 200 and len(resp.text) > 1000:
                        html_body = resp.text
                        break
                    last_err = f"HTTP {resp.status_code}"
                except Exception as exc:
                    last_err = str(exc)
                if attempt < max_retries:
                    time.sleep(min(4.0, 0.8 * (2 ** (attempt - 1))))

            if html_body is None:
                failed_tickers.append(t)
                alerts.append({
                    "severity": "WARNING",
                    "code": "PSX_FETCH_FAILED",
                    "ticker": t,
                    "message": f"Failed fetching {url} after {max_retries} attempts: {last_err}",
                })
                per_ticker[t] = {"status": "FAILED", "error": last_err}
                continue

            parsed = parse_psx_company_page(html_body, t)
            q_px = parsed.get("close_price_pkr")
            q_date_str = parsed.get("quote_date")
            q_date = dt.date.fromisoformat(q_date_str) if q_date_str else None

            price_action = "NO_QUOTE"
            price_diff_pct: Optional[float] = None
            if q_px and q_px > 0 and q_date is not None:
                existing_same_day = (
                    db.query(MarketObservation)
                    .filter(
                        MarketObservation.company_id == comp.id,
                        MarketObservation.observation_date == q_date,
                    )
                    .first()
                )
                if existing_same_day is not None:
                    duplicates_prevented += 1
                    price_action = "DUPLICATE_PREVENTED_VERIFIED"
                    if existing_same_day.close_price_pkr and existing_same_day.close_price_pkr > 0:
                        dual_source_checked += 1
                        price_diff_pct = round(abs(q_px / existing_same_day.close_price_pkr - 1.0), 5)
                        if price_diff_pct <= 0.02:
                            dual_source_matches += 1
                        else:
                            dual_source_mismatches += 1
                            alerts.append({
                                "severity": "WARNING",
                                "code": "DUAL_SOURCE_PRICE_DISCREPANCY",
                                "ticker": t,
                                "message": (
                                    f"{t} on {q_date}: PSX close {q_px:.2f} vs DB {existing_same_day.close_price_pkr:.2f} "
                                    f"({price_diff_pct*100:.2f}% diff > 2% tolerance)"
                                ),
                            })
                else:
                    prev_obs = (
                        db.query(MarketObservation)
                        .filter(
                            MarketObservation.company_id == comp.id,
                            MarketObservation.observation_date < q_date,
                        )
                        .order_by(MarketObservation.observation_date.desc())
                        .first()
                    )
                    # Only apply single-day circuit breaker when session gap <= 3 calendar days (skip weekend/holiday gaps)
                    cb_ok, cb_msg = True, None
                    if prev_obs and (q_date - prev_obs.observation_date).days <= 3:
                        cb_ok, cb_msg = _check_psx_circuit_breaker(prev_obs.close_price_pkr, q_px)
                    if not cb_ok:
                        price_action = "BLOCKED_CIRCUIT_BREAKER"
                        alerts.append({
                            "severity": "CRITICAL",
                            "code": "CIRCUIT_BREAKER_ANOMALY",
                            "ticker": t,
                            "message": f"{t} on {q_date}: {cb_msg} (new price quarantined, manual review required)",
                        })
                    else:
                        price_action = "WOULD_INSERT_DRY_RUN" if dry_run else "INSERTED"
                        if not dry_run:
                            sh = comp.shares_outstanding or 0.0
                            db.add(
                                MarketObservation(
                                    company_id=comp.id,
                                    observation_date=q_date,
                                    close_price_pkr=float(q_px),
                                    adjusted_close_pkr=float(q_px),
                                    open_price_pkr=parsed.get("open_price_pkr"),
                                    high_price_pkr=parsed.get("high_price_pkr"),
                                    low_price_pkr=parsed.get("low_price_pkr"),
                                    volume=parsed.get("volume"),
                                    shares_outstanding=sh,
                                    market_cap_pkr=float(q_px) * sh if sh > 0 else 0.0,
                                    source="PSX Data Portal",
                                )
                            )
                            if comp.latest_price_date is None or q_date >= comp.latest_price_date:
                                comp.latest_price_pkr = float(q_px)
                                comp.latest_price_date = q_date
                                if sh > 0:
                                    comp.market_cap_pkr = float(q_px) * sh
                            new_prices_inserted += 1

            # PUCARS filing freshness check vs latest VERIFIED publication_date
            max_ver_pub = (
                db.query(func.max(FinancialStatement.publication_date))
                .filter(
                    FinancialStatement.company_id == comp.id,
                    FinancialStatement.validation_status == "VERIFIED",
                )
                .scalar()
            )
            max_ver_period = (
                db.query(func.max(FinancialStatement.period_end_date))
                .filter(
                    FinancialStatement.company_id == comp.id,
                    FinancialStatement.validation_status == "VERIFIED",
                )
                .scalar()
            )
            ticker_new_filings: List[Dict[str, Any]] = []
            for ann in parsed.get("announcements", []):
                if ann["category"] not in ("ANNUAL_REPORT", "QUARTERLY_REPORT", "FINANCIAL_RESULTS"):
                    continue
                if not ann.get("announcement_date"):
                    continue
                ann_dt = dt.date.fromisoformat(ann["announcement_date"])
                ann_period = _extract_period_end_from_announcement(ann["title"])
                # Avoid re-alerting on filings whose period_end_date is already VERIFIED in psx_kmi30.db
                if ann_period is not None and max_ver_period is not None and ann_period <= max_ver_period:
                    continue
                is_newer = (max_ver_pub is None) or (ann_dt > max_ver_pub + dt.timedelta(days=2))
                if is_newer:
                    item = {
                        "ticker": t,
                        "category": ann["category"],
                        "announcement_date": ann["announcement_date"],
                        "title": ann["title"],
                        "doc_id": ann.get("doc_id"),
                        "pdf_url": ann.get("pdf_url"),
                        "db_latest_verified_pub_date": max_ver_pub.isoformat() if max_ver_pub else None,
                        "db_latest_verified_period_end": max_ver_period.isoformat() if max_ver_period else None,
                    }
                    ticker_new_filings.append(item)
                    new_filings_pending.append(item)
                    alerts.append({
                        "severity": "INFO",
                        "code": "NEW_PUCARS_FILING_DETECTED",
                        "ticker": t,
                        "message": f"New PSX {ann['category']} published {ann['announcement_date']}: {ann['title']} ({ann.get('pdf_url') or 'no PDF link'})",
                    })

            per_ticker[t] = {
                "status": "OK",
                "psx_quote_date": q_date_str,
                "psx_close_pkr": q_px,
                "price_action": price_action,
                "dual_source_diff_pct": price_diff_pct,
                "db_latest_verified_pub_date": max_ver_pub.isoformat() if max_ver_pub else None,
                "announcements_scanned": len(parsed.get("announcements", [])),
                "new_filings_detected": len(ticker_new_filings),
            }

        if not dry_run and new_prices_inserted > 0:
            db.commit()

        max_db_price_date = db.query(func.max(MarketObservation.observation_date)).scalar()
        today = dt.date.today()
        price_lag_days = (today - max_db_price_date).days if max_db_price_date else None
        if price_lag_days is not None and price_lag_days > 5:
            alerts.append({
                "severity": "WARNING",
                "code": "MARKET_DATA_STALE",
                "ticker": "UNIVERSE",
                "message": f"Latest market observation ({max_db_price_date.isoformat()}) is {price_lag_days} calendar days old (>5d threshold).",
            })

        prev_fails = int(prev_cp.get("consecutive_failures", 0))
        all_failed = len(failed_tickers) == len(companies) and len(companies) > 0
        run_status = "FAILED" if all_failed else ("PARTIAL_FAILURE" if failed_tickers else "SUCCESS")
        consec_fails = (prev_fails + 1) if run_status == "FAILED" else 0
        now_utc = dt.datetime.now(dt.timezone.utc).isoformat()

        checkpoint = {
            "schema_version": "1.0.0",
            "run_status": run_status,
            "dry_run": dry_run,
            "last_run_utc": now_utc,
            "last_market_sync_utc": now_utc if not all_failed else prev_cp.get("last_market_sync_utc"),
            "last_pucars_scan_utc": now_utc if not all_failed else prev_cp.get("last_pucars_scan_utc"),
            "consecutive_failures": consec_fails,
            "summary": {
                "tickers_targeted": len(companies),
                "tickers_succeeded": len(companies) - len(failed_tickers),
                "tickers_failed": len(failed_tickers),
                "failed_tickers": failed_tickers,
                "new_prices_inserted": new_prices_inserted,
                "duplicates_prevented": duplicates_prevented,
                "dual_source_checked": dual_source_checked,
                "dual_source_matches_within_2pct": dual_source_matches,
                "dual_source_mismatches": dual_source_mismatches,
                "latest_db_price_date": max_db_price_date.isoformat() if max_db_price_date else None,
                "price_lag_calendar_days": price_lag_days,
                "new_filings_pending_count": len(new_filings_pending),
                "alerts_count": len(alerts),
            },
            "new_filings_pending": new_filings_pending,
            "alerts": alerts,
            "tickers": per_ticker,
        }

        if not dry_run:
            cp_text = json.dumps(checkpoint, indent=2)
            dialect_name = db.get_bind().dialect.name.lower() if db.get_bind() is not None else "sqlite"
            should_write_disk = (checkpoint_path != LIVE_MONITOR_CHECKPOINT_PATH) or (
                dialect_name == "sqlite" and tickers is None
            )
            if should_write_disk:
                try:
                    checkpoint_path.write_text(cp_text, encoding="utf-8")
                except OSError:
                    pass
            try:
                upsert_pipeline_artifact(db, "live_monitor_checkpoint", checkpoint, commit=False)
            except Exception:
                pass
            cp_sha = hashlib.sha256(cp_text.encode("utf-8")).hexdigest()
            db.add(
                IngestionLog(
                    source_file_name=checkpoint_path.name,
                    source_sha256=cp_sha,
                    stage="LIVE_PSX_MONITOR",
                    status=run_status,
                    details=json.dumps(checkpoint["summary"]),
                )
            )
            db.commit()

        return checkpoint
    finally:
        if owns_session:
            db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    macro = persist_macro_rates()
    res = run_market_data_fetch(years=5)
    print(f"\nMARKET DATA COMPLETE: {res['tickers_processed']} companies processed. Macro RF={macro['risk_free_rate']}")
