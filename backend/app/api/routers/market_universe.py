"""Consolidated API Routers: Universe, Market Data, Quantitative Screener & Sectors."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.db.session import get_db
from backend.app.models import (
    Company,
    CorporateAction,
    FactorScore,
    FinancialStatement,
    FundamentalMetric,
    IndexMembership,
    MarketObservation,
    Sector,
    ShariahScreening,
    ValuationRun,
)
from backend.app.schemas.valuation import extract_composite_contract
from backend.app.services.market_data.price_fetcher import load_macro_rates
from backend.app.services.sectors.research_engine import SECTOR_INTEL_PATH, build_sector_intelligence






universe_router = APIRouter(prefix="/api/v1/universe", tags=["universe"])


@universe_router.get("")
def get_universe(db: Session = Depends(get_db)) -> Dict[str, Any]:
    rows = (
        db.query(Company, Sector, IndexMembership)
        .join(Sector, Company.sector_id == Sector.id)
        .outerjoin(
            IndexMembership,
            (IndexMembership.company_id == Company.id) & (IndexMembership.is_current == True),
        )
        .order_by(Company.ticker)
        .all()
    )

    items: List[Dict[str, Any]] = []
    for comp, sec, mem in rows:
        base_runs = (
            db.query(ValuationRun)
            .filter(
                ValuationRun.company_id == comp.id,
                ValuationRun.scenario == "BASE",
            )
            .all()
        )
        val = next((r for r in base_runs if r.model_type == "COMPOSITE"), None)
        method_values = {
            r.model_type: round(float(r.intrinsic_value_pkr), 2)
            for r in base_runs
            if r.model_type != "COMPOSITE" and r.is_applicable and r.intrinsic_value_pkr is not None
        }
        price_val = comp.latest_price_pkr
        method_mos = {
            m: (round((iv - price_val) / iv, 4) if (iv > 0 and price_val and price_val > 0) else None)
            for m, iv in method_values.items()
        }
        expected_methods = (
            ("RESIDUAL_INCOME", "DDM_TWO_STAGE", "RELATIVE_MULTIPLES")
            if sec.code in ("COMMERCIAL_BANKS", "ISLAMIC_BANKS", "INV_BANKS")
            else ("DCF_FCFF", "DDM_TWO_STAGE", "RELATIVE_MULTIPLES")
        )
        missing_methods = [m for m in expected_methods if m not in method_values]
        positive_vals = [v for v in method_values.values() if v > 0]
        if len(positive_vals) >= 2:
            dispersion_ratio = round(max(positive_vals) / min(positive_vals), 2)
        elif len(positive_vals) == 1:
            dispersion_ratio = 1.0
        else:
            dispersion_ratio = None
        method_disagreement = bool(dispersion_ratio is not None and dispersion_ratio > 3.0)
        fscore = (
            db.query(FactorScore)
            .filter(FactorScore.company_id == comp.id)
            .order_by(FactorScore.as_of_date.desc())
            .first()
        )
        sh = (
            db.query(ShariahScreening)
            .filter(ShariahScreening.company_id == comp.id)
            .order_by(ShariahScreening.fiscal_year.desc())
            .first()
        )
        stmt_yrs = sorted({
            r[0]
            for r in db.query(FinancialStatement.fiscal_year)
            .filter(FinancialStatement.company_id == comp.id)
            .all()
        })

        contract = extract_composite_contract(db, comp.id, val, latest_price_pkr=comp.latest_price_pkr)
        items.append({
            "ticker": comp.ticker,
            "name": comp.name,
            "sector_code": sec.code,
            "sector_name": sec.name,
            "latest_price_pkr": comp.latest_price_pkr,
            "latest_price_date": comp.latest_price_date.isoformat() if comp.latest_price_date else None,
            "shares_outstanding": comp.shares_outstanding,
            "free_float_pct": comp.free_float_pct,
            "market_cap_pkr": comp.market_cap_pkr,
            "psx_pe_ttm": comp.psx_pe_ttm,
            "index_weight_pct": mem.index_weight_pct if mem else None,
            "years_covered": stmt_yrs,
            "statement_validation_status": contract["statement_validation_status"],
            "valuation_status": contract["valuation_status"],
            "fiscal_year_used": contract["fiscal_year_used"],
            "fair_value": contract["fair_value"],
            "upside_pct": contract["upside_pct"],
            "base_intrinsic_value_pkr": contract["fair_value"],
            "implied_upside": contract["upside_pct"],
            "margin_of_safety": contract["margin_of_safety"],
            "classification": contract["classification"],
            "valuation_data_warning": contract["valuation_data_warning"],
            "valuation_divergence_warning": contract["valuation_divergence_warning"],
            "circular_debt_haircut_per_share": contract["circular_debt_haircut_per_share"],
            "data_quality_score": contract["data_quality_score"],
            "method_values": method_values,
            "method_mos": method_mos,
            "missing_methods": missing_methods,
            "dispersion_ratio": dispersion_ratio,
            "method_disagreement": method_disagreement,
            "composite_score": fscore.composite_score if fscore else None,
            "kmi30_rank": fscore.kmi30_rank if fscore else None,
            "shariah_compliant": sh.is_compliant if sh else None,
        })

    return {"count": len(items), "constituents": items}


@universe_router.get("/dashboard")
def get_dashboard_overview(db: Session = Depends(get_db)) -> Dict[str, Any]:
    univ = get_universe(db)["constituents"]
    total_mcap = sum((c["market_cap_pkr"] or 0.0) for c in univ)
    class_counts = Counter(c["classification"] for c in univ)

    sector_weights: Dict[str, Dict[str, Any]] = {}
    for c in univ:
        sc = c["sector_name"]
        b = sector_weights.setdefault(sc, {"sector_name": sc, "sector_code": c["sector_code"], "count": 0, "weight_pct": 0.0, "market_cap_pkr": 0.0})
        b["count"] += 1
        b["weight_pct"] = round(b["weight_pct"] + (c["index_weight_pct"] or 0.0), 2)
        b["market_cap_pkr"] += (c["market_cap_pkr"] or 0.0)

    sh_passed = sum(1 for c in univ if c["shariah_compliant"] is True)
    sh_failed = sum(1 for c in univ if c["shariah_compliant"] is False)
    sh_unscreened = sum(1 for c in univ if c["shariah_compliant"] is None)

    ranked = sorted([c for c in univ if c["composite_score"] is not None], key=lambda x: x["kmi30_rank"] or 999)
    undervalued = sorted(
        [c for c in univ if c["classification"] == "Potentially Undervalued" and c["margin_of_safety"] is not None],
        key=lambda x: -(x["margin_of_safety"] or 0.0),
    )

    provisional_passing = []
    for c in univ:
        mm = c.get("method_mos") or {}
        agree_25 = sum(1 for v in mm.values() if v is not None and v >= 0.25)
        disp = c.get("dispersion_ratio")
        if agree_25 >= 2 and disp is not None and disp <= 3.0:
            provisional_passing.append(c["ticker"])

    stmt_status_rows = (
        db.query(FinancialStatement.validation_status, func.count(FinancialStatement.id))
        .group_by(FinancialStatement.validation_status)
        .all()
    )
    stmt_status_map = {str(status or "UNKNOWN"): int(cnt) for status, cnt in stmt_status_rows}
    stmt_total = sum(stmt_status_map.values())
    metric_total = db.query(FundamentalMetric).count()

    latest_price_date = db.query(func.max(MarketObservation.observation_date)).scalar()
    latest_shariah_fy = db.query(func.max(ShariahScreening.fiscal_year)).scalar()
    latest_shariah_date = db.query(func.max(ShariahScreening.as_of_date)).scalar()
    latest_val_run = db.query(func.max(ValuationRun.run_date)).filter(ValuationRun.scenario == "BASE").scalar()
    val_version = (
        db.query(ValuationRun.methodology_version)
        .filter(ValuationRun.scenario == "BASE", ValuationRun.model_type == "COMPOSITE")
        .first()
    )

    return {
        "constituents_count": len(univ),
        "total_market_cap_pkr": round(total_mcap, 2),
        "market_data_as_of": latest_price_date.isoformat() if latest_price_date else None,
        "statements_persisted": stmt_total,
        "statement_status_counts": {
            "total": stmt_total,
            "verified": stmt_status_map.get("VERIFIED", 0),
            "review_required": stmt_status_map.get("REVIEW_REQUIRED", 0),
            "rejected": stmt_status_map.get("REJECTED", 0),
            "passed": stmt_status_map.get("VERIFIED", 0) + stmt_status_map.get("PASSED", 0),
            "warning": (
                stmt_status_map.get("REVIEW_REQUIRED", 0)
                + stmt_status_map.get("REJECTED", 0)
                + stmt_status_map.get("WARNING", 0)
            ),
        },
        "metrics_persisted": metric_total,
        "valuation_distribution": dict(class_counts),
        "shariah_summary": {
            "compliant": sh_passed,
            "flagged": sh_failed,
            "unscreened": sh_unscreened,
            "methodology_version": "KMI-30 Ratio Screen v1.0",
            "latest_fiscal_year": int(latest_shariah_fy) if latest_shariah_fy else None,
            "latest_as_of_date": latest_shariah_date.isoformat() if latest_shariah_date else None,
        },
        "valuation_metadata": {
            "model_type": "COMPOSITE (DCF + Rel. Multiples + DDM)",
            "methodology_version": val_version[0] if val_version else "v1.0.0",
            "latest_run_date": latest_val_run.isoformat() if latest_val_run else None,
        },
        "ml_integrity": {
            "temporal_and_universe_integrity_verified": False,
            "status": "NOT_VERIFIED",
            "note": "Walk-forward CV uses 45d embargo, but historical constituent point-in-time survivorship integrity is NOT_VERIFIED.",
        },
        "provisional_agreement_diagnostic": {
            "criteria": ">=2 applicable methods independently >=25% MoS AND max/min positive dispersion <=3.0x",
            "pass_count": len(provisional_passing),
            "passing_tickers": provisional_passing,
            "note": "Diagnostic only, not an adopted investment screening policy. Model agreement is not proof of financial correctness.",
        },
        "sector_breakdown": sorted(sector_weights.values(), key=lambda x: -x["market_cap_pkr"]),
        "top_quant_ranked": ranked[:8],
        "top_undervalued": undervalued[:8],
    }

# --- Market ---





MARKET_SUMMARY_PATH = Path(__file__).resolve().parents[4] / "data/processed/market_summary.json"

market_router = APIRouter(prefix="/api/v1/market", tags=["market"])


@market_router.get("/macro")
def get_macro_rates() -> Dict[str, Any]:
    return load_macro_rates()


@market_router.get("/{ticker}")
def get_company_market_data(
    ticker: str,
    limit: int = Query(504, ge=30, le=2000),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    t = ticker.upper().strip()
    comp = db.query(Company).filter(Company.ticker == t).first()
    if not comp:
        raise HTTPException(status_code=404, detail=f"Company '{t}' not found")

    obs_rows = (
        db.query(MarketObservation)
        .filter(MarketObservation.company_id == comp.id)
        .order_by(MarketObservation.observation_date.desc())
        .limit(limit)
        .all()
    )
    obs_rows.reverse()

    actions = (
        db.query(CorporateAction)
        .filter(CorporateAction.company_id == comp.id)
        .order_by(CorporateAction.ex_date.desc())
        .all()
    )

    analytics = {}
    if MARKET_SUMMARY_PATH.exists():
        try:
            analytics = json.loads(MARKET_SUMMARY_PATH.read_text(encoding="utf-8")).get("companies", {}).get(t, {})
        except Exception:
            analytics = {}

    return {
        "ticker": t,
        "name": comp.name,
        "analytics": analytics,
        "prices": [
            {
                "date": o.observation_date.isoformat(),
                "close": o.close_price_pkr,
                "adjusted_close": o.adjusted_close_pkr,
                "open": o.open_price_pkr,
                "high": o.high_price_pkr,
                "low": o.low_price_pkr,
                "volume": o.volume,
                "market_cap_pkr": o.market_cap_pkr,
                "source": o.source,
            }
            for o in obs_rows
        ],
        "corporate_actions": [
            {
                "action_type": a.action_type,
                "ex_date": a.ex_date.isoformat(),
                "dividend_rate_pkr": a.dividend_rate_pkr,
                "bonus_percentage": a.bonus_percentage,
                "split_ratio": a.split_ratio,
                "source": a.source,
            }
            for a in actions
        ],
    }

# --- Screener ---





FACTOR_WEIGHTS = {
    "value_score": 0.20,
    "quality_score": 0.20,
    "growth_score": 0.12,
    "balance_sheet_score": 0.12,
    "cash_flow_score": 0.12,
    "dividend_score": 0.08,
    "momentum_score": 0.08,
    "low_volatility_score": 0.08,
}

screener_router = APIRouter(prefix="/api/v1/screener", tags=["screener"])


@screener_router.get("")
def screen_universe(
    sector: Optional[str] = Query(None),
    classification: Optional[str] = Query(None),
    valuation_status: Optional[str] = Query(None),
    shariah_only: bool = Query(False),
    min_mos: Optional[float] = Query(None, description="Minimum Margin of Safety as decimal, e.g. 0.25"),
    min_f_score: Optional[int] = Query(None),
    min_roe: Optional[float] = Query(None),
    sort_by: str = Query("composite_score"),
    sort_dir: Optional[Literal["asc", "desc"]] = Query(None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    rows = db.query(Company, Sector).join(Sector, Company.sector_id == Sector.id).order_by(Company.ticker).all()
    items: List[Dict[str, Any]] = []

    for comp, sec in rows:
        if sector and sec.code != sector.upper():
            continue

        fs = (
            db.query(FactorScore)
            .filter(FactorScore.company_id == comp.id)
            .order_by(FactorScore.as_of_date.desc())
            .first()
        )
        val = (
            db.query(ValuationRun)
            .filter(
                ValuationRun.company_id == comp.id,
                ValuationRun.model_type == "COMPOSITE",
                ValuationRun.scenario == "BASE",
            )
            .first()
        )
        sh = (
            db.query(ShariahScreening)
            .filter(ShariahScreening.company_id == comp.id)
            .order_by(ShariahScreening.fiscal_year.desc())
            .first()
        )
        latest = (
            db.query(FundamentalMetric.fiscal_year, FundamentalMetric.basis)
            .filter(FundamentalMetric.company_id == comp.id)
            .order_by(FundamentalMetric.fiscal_year.desc())
            .first()
        )
        mmap: Dict[str, Optional[float]] = {}
        if latest:
            fy, bas = latest
            for r in db.query(FundamentalMetric).filter(
                FundamentalMetric.company_id == comp.id,
                FundamentalMetric.fiscal_year == fy,
                FundamentalMetric.basis == bas,
            ).all():
                if r.is_applicable:
                    mmap[r.metric_code] = r.value

        contract = extract_composite_contract(db, comp.id, val, latest_price_pkr=comp.latest_price_pkr)
        cls_str = contract["classification"]
        if classification and cls_str != classification:
            continue
        if valuation_status and contract["valuation_status"] != valuation_status:
            continue
        if shariah_only and not (sh and sh.is_compliant):
            continue

        mos = contract["margin_of_safety"]
        if min_mos is not None and (mos is None or mos < min_mos):
            continue
        f_val = fs.piotroski_f_score if fs else None
        if min_f_score is not None and (f_val is None or f_val < min_f_score):
            continue
        roe_val = mmap.get("roe")
        if min_roe is not None and (roe_val is None or roe_val < min_roe):
            continue

        items.append({
            "ticker": comp.ticker,
            "name": comp.name,
            "sector_code": sec.code,
            "sector_name": sec.name,
            "price_pkr": contract["current_price"] or comp.latest_price_pkr,
            "market_cap_pkr": comp.market_cap_pkr,
            "psx_pe_ttm": comp.psx_pe_ttm,
            "statement_validation_status": contract["statement_validation_status"],
            "valuation_status": contract["valuation_status"],
            "fiscal_year_used": contract["fiscal_year_used"],
            "fair_value": contract["fair_value"],
            "upside_pct": contract["upside_pct"],
            "intrinsic_value_pkr": contract["fair_value"],
            "margin_of_safety": mos,
            "implied_upside": contract["upside_pct"],
            "classification": cls_str,
            "valuation_data_warning": contract["valuation_data_warning"],
            "valuation_divergence_warning": contract["valuation_divergence_warning"],
            "circular_debt_haircut_per_share": contract["circular_debt_haircut_per_share"],
            "composite_score": fs.composite_score if fs else None,
            "kmi30_rank": fs.kmi30_rank if fs else None,
            "sector_rank": fs.sector_rank if fs else None,
            "value_score": fs.value_score if fs else None,
            "quality_score": fs.quality_score if fs else None,
            "growth_score": fs.growth_score if fs else None,
            "balance_sheet_score": fs.balance_sheet_score if fs else None,
            "cash_flow_score": fs.cash_flow_score if fs else None,
            "dividend_score": fs.dividend_score if fs else None,
            "momentum_score": fs.momentum_score if fs else None,
            "low_volatility_score": fs.low_volatility_score if fs else None,
            "data_completeness_score": fs.data_completeness_score if fs else None,
            "piotroski_f_score": f_val,
            "beneish_m_score": fs.beneish_m_score if fs else None,
            "altman_z_prime": fs.altman_z_prime if fs else None,
            "roe": roe_val,
            "dividend_yield": mmap.get("dividend_yield"),
            "shariah_compliant": sh.is_compliant if sh else None,
            "components": json.loads(fs.components_json) if (fs and fs.components_json) else None,
        })

    # Null-last sorting for BOTH ascending and descending: null / INSUFFICIENT_VERIFIED_DATA always last
    reverse_sort = (sort_dir == "desc") if sort_dir else (sort_by not in ("psx_pe_ttm", "kmi30_rank"))
    non_null_items = [x for x in items if x.get(sort_by) is not None]
    null_items = [x for x in items if x.get(sort_by) is None]
    non_null_items.sort(key=lambda x: float(x[sort_by]), reverse=reverse_sort)
    items = non_null_items + null_items

    return {
        "weights": FACTOR_WEIGHTS,
        "total_matched": len(items),
        "results": items,
    }

# --- Sectors & Compare ---

sectors_router = APIRouter(prefix="/api/v1", tags=["sectors_and_compare"])


@sectors_router.get("/sectors")
def list_sectors(db: Session = Depends(get_db)) -> Dict[str, Any]:
    if SECTOR_INTEL_PATH.exists():
        try:
            payload = json.loads(SECTOR_INTEL_PATH.read_text(encoding="utf-8"))
            if payload.get("sectors"):
                return payload
        except Exception:
            pass
    return build_sector_intelligence(db)


@sectors_router.get("/sectors/{sector_code}")
def get_sector_detail(sector_code: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    code = sector_code.upper().strip()
    data = list_sectors(db)
    for s in data.get("sectors", []):
        if s["sector_code"] == code:
            return s
    raise HTTPException(status_code=404, detail=f"Sector '{code}' not found")


@sectors_router.get("/compare")
def compare_companies(
    tickers: str = Query(..., description="Comma-separated KMI-30 tickers, e.g. LUCK,DGKC,MLCF"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    ticker_list = [t.strip().upper() for t in tickers.split(",") if t.strip()][:8]
    if not ticker_list:
        raise HTTPException(status_code=400, detail="Provide at least one ticker")

    results: List[Dict[str, Any]] = []
    for t in ticker_list:
        comp = db.query(Company).filter(Company.ticker == t).first()
        if not comp:
            continue
        sec = db.query(Sector).filter(Sector.id == comp.sector_id).first()

        latest = (
            db.query(FundamentalMetric.fiscal_year, FundamentalMetric.basis)
            .filter(FundamentalMetric.company_id == comp.id)
            .order_by(FundamentalMetric.fiscal_year.desc())
            .first()
        )
        m_map: Dict[str, Any] = {}
        latest_yr = None
        if latest:
            latest_yr, basis = latest
            rows = (
                db.query(FundamentalMetric)
                .filter(
                    FundamentalMetric.company_id == comp.id,
                    FundamentalMetric.fiscal_year == latest_yr,
                    FundamentalMetric.basis == basis,
                )
                .all()
            )
            m_map = {r.metric_code: (r.value if r.is_applicable else None) for r in rows}

        val = (
            db.query(ValuationRun)
            .filter(
                ValuationRun.company_id == comp.id,
                ValuationRun.model_type == "COMPOSITE",
                ValuationRun.scenario == "BASE",
            )
            .first()
        )
        fs = (
            db.query(FactorScore)
            .filter(FactorScore.company_id == comp.id)
            .order_by(FactorScore.as_of_date.desc())
            .first()
        )
        sh = (
            db.query(ShariahScreening)
            .filter(ShariahScreening.company_id == comp.id)
            .order_by(ShariahScreening.fiscal_year.desc())
            .first()
        )

        contract = extract_composite_contract(db, comp.id, val, latest_price_pkr=comp.latest_price_pkr)
        results.append({
            "ticker": comp.ticker,
            "name": comp.name,
            "sector_code": sec.code if sec else None,
            "sector_name": sec.name if sec else None,
            "latest_fiscal_year": latest_yr,
            "statement_validation_status": contract["statement_validation_status"],
            "valuation_status": contract["valuation_status"],
            "fiscal_year_used": contract["fiscal_year_used"],
            "price_pkr": comp.latest_price_pkr,
            "market_cap_pkr": comp.market_cap_pkr,
            "psx_pe_ttm": comp.psx_pe_ttm,
            "fair_value": contract["fair_value"],
            "upside_pct": contract["upside_pct"],
            "base_intrinsic_pkr": contract["fair_value"],
            "margin_of_safety": contract["margin_of_safety"],
            "classification": contract["classification"],
            "valuation_data_warning": contract["valuation_data_warning"],
            "valuation_divergence_warning": contract["valuation_divergence_warning"],
            "circular_debt_haircut_per_share": contract["circular_debt_haircut_per_share"],
            "wacc": contract["wacc"],
            "cost_of_equity": contract["cost_of_equity"],
            "composite_score": fs.composite_score if fs else None,
            "kmi30_rank": fs.kmi30_rank if fs else None,
            "shariah_compliant": sh.is_compliant if sh else None,
            "metrics": {
                "roe": m_map.get("roe"),
                "roa": m_map.get("roa"),
                "gross_profit_margin": m_map.get("gross_profit_margin"),
                "operating_margin": m_map.get("operating_margin"),
                "net_profit_margin": m_map.get("net_profit_margin"),
                "current_ratio": m_map.get("current_ratio"),
                "debt_to_equity": m_map.get("debt_to_equity"),
                "interest_coverage": m_map.get("interest_coverage"),
                "revenue_growth_yoy": m_map.get("revenue_growth_yoy"),
                "cfo_to_net_income": m_map.get("cfo_to_net_income"),
                "dividend_yield": m_map.get("dividend_yield"),
                "piotroski_f_score": m_map.get("piotroski_f_score"),
                "beneish_m_score": m_map.get("beneish_m_score"),
                "altman_z_prime": m_map.get("altman_z_prime"),
            },
        })

    return {"tickers_requested": ticker_list, "count": len(results), "companies": results}

routers = [universe_router, market_router, screener_router, sectors_router]
