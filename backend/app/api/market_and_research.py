"""Consolidated API Routers: Universe, Market, Screener, Sectors, Compare, ML, Quality & Reports."""

from __future__ import annotations

from collections import Counter
import csv
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.core import (
    ROOT_DIR,
    Company,
    CorporateAction,
    DataQualityIssue,
    FactorScore,
    FinancialLineItem,
    FinancialStatement,
    FundamentalMetric,
    IndexMembership,
    IngestionLog,
    MLExperimentRun,
    MarketObservation,
    PipelineArtifact,
    Sector,
    ShariahScreening,
    ValuationRun,
    evaluate_trade_readiness,
    extract_composite_contract,
    get_db,
    load_pipeline_artifact,
)
from backend.app.services.market_data import load_macro_rates
from backend.app.services.quant_research import (
    FACTOR_WEIGHTS,
    SECTOR_INTEL_PATH,
    build_sector_intelligence,
    synthesize_company_research,
)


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

    max_mkt_dt = db.query(func.max(Company.latest_price_date)).scalar()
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
            ("RESIDUAL_INCOME", "JUSTIFIED_PB", "DDM_TWO_STAGE")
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
            .filter(
                FinancialStatement.company_id == comp.id,
                FinancialStatement.period_type.in_(("FY", "ANNUAL")),
                FinancialStatement.validation_status != "REJECTED",
            )
            .all()
        })

        contract = extract_composite_contract(db, comp.id, val, latest_price_pkr=comp.latest_price_pkr)
        tr_eval = evaluate_trade_readiness(
            ticker=comp.ticker,
            contract=contract,
            shariah_present=sh is not None,
            latest_price_date=comp.latest_price_date,
            free_float_pct=comp.free_float_pct,
            reference_max_price_date=max_mkt_dt,
            shariah_compliant=sh.is_compliant if sh else None,
            db=db,
        )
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
            "base_period": contract["base_period"],
            "basis": contract["basis"],
            "valuation_confidence": (contract.get("params") or {}).get("valuation_confidence"),
            "trade_readiness_status": tr_eval["status"],
            "trade_readiness_checks": tr_eval["checks"],
            "trade_readiness_reasons": tr_eval["reasons"],
            "risk_flags": tr_eval["risk_flags"],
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

    tr_counts = Counter(c.get("trade_readiness_status") or "RESEARCH_ONLY" for c in univ)
    tr_ready_tickers = [c["ticker"] for c in univ if c.get("trade_readiness_status") == "TRADE_READY"]
    ml_promo_status = "DISABLED"
    ml_art = load_pipeline_artifact(db, "ml_experiment_results", fallback_path=ML_RESULTS_PATH)
    if isinstance(ml_art, dict):
        ml_promo_status = ml_art.get("ml_promotion_status", "DISABLED")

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
        "trade_readiness_summary": {
            "trade_ready_count": tr_counts.get("TRADE_READY", 0),
            "research_only_count": tr_counts.get("RESEARCH_ONLY", 0),
            "insufficient_data_count": tr_counts.get("INSUFFICIENT_VERIFIED_DATA", 0),
            "trade_ready_tickers": tr_ready_tickers,
            "note": "TRADE_READY confirms verified data, multi-model convergence, and liquidity — not a buy recommendation.",
        },
        "shariah_summary": {
            "compliant": sh_passed,
            "flagged": sh_failed,
            "unscreened": sh_unscreened,
            "methodology_version": "KMI-30 Ratio Screen v2024.1",
            "latest_fiscal_year": int(latest_shariah_fy) if latest_shariah_fy else None,
            "latest_as_of_date": latest_shariah_date.isoformat() if latest_shariah_date else None,
        },
        "valuation_metadata": {
            "model_type": "COMPOSITE (DCF + Rel. Multiples + DDM / Bank RIM)",
            "methodology_version": val_version[0] if val_version else "v2.1.0",
            "latest_run_date": latest_val_run.isoformat() if latest_val_run else None,
        },
        "ml_integrity": {
            "temporal_and_universe_integrity_verified": False,
            "status": "NOT_VERIFIED",
            "ml_promotion_status": ml_promo_status,
            "note": "Walk-forward CV uses 45d embargo + 2d publication lag, but historical constituent survivorship integrity is NOT_VERIFIED; ML remains strictly disabled for trading signals.",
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





MARKET_SUMMARY_PATH = ROOT_DIR / "data/processed/market_summary.json"

market_router = APIRouter(prefix="/api/v1/market", tags=["market"])


@market_router.get("/macro")
def get_macro_rates(db: Session = Depends(get_db)) -> Dict[str, Any]:
    art = load_pipeline_artifact(db, "macro_rates")
    if isinstance(art, dict) and art.get("risk_free_rate") is not None:
        return art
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
    mkt_art = load_pipeline_artifact(db, "market_summary", fallback_path=MARKET_SUMMARY_PATH)
    if isinstance(mkt_art, dict):
        analytics = (mkt_art.get("companies") or {}).get(t, {})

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





screener_router = APIRouter(prefix="/api/v1/screener", tags=["screener"])


@screener_router.get("")
def screen_universe(
    sector: Optional[str] = Query(None),
    classification: Optional[str] = Query(None),
    valuation_status: Optional[str] = Query(None),
    trade_readiness: Optional[str] = Query(None),
    shariah_only: bool = Query(False),
    min_mos: Optional[float] = Query(None, description="Minimum Margin of Safety as decimal, e.g. 0.25"),
    min_f_score: Optional[int] = Query(None),
    min_roe: Optional[float] = Query(None),
    sort_by: str = Query("composite_score"),
    sort_dir: Optional[Literal["asc", "desc"]] = Query(None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    rows = db.query(Company, Sector).join(Sector, Company.sector_id == Sector.id).order_by(Company.ticker).all()
    max_mkt_dt = db.query(func.max(Company.latest_price_date)).scalar()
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
        contract = extract_composite_contract(db, comp.id, val, latest_price_pkr=comp.latest_price_pkr)
        pref_basis = contract.get("basis")
        fm_q = db.query(FundamentalMetric.fiscal_year, FundamentalMetric.basis).filter(FundamentalMetric.company_id == comp.id)
        fm_pairs = list({(fy, b) for fy, b in fm_q.all()})
        mmap: Dict[str, Optional[float]] = {}
        if fm_pairs:
            if pref_basis and any(b == pref_basis for _, b in fm_pairs):
                bas = pref_basis
                fy = max(y for y, b in fm_pairs if b == bas)
            else:
                fy = max(y for y, _ in fm_pairs)
                tb = [b for y, b in fm_pairs if y == fy]
                bas = "CONSOLIDATED" if "CONSOLIDATED" in tb else sorted(tb)[0]
            for r in db.query(FundamentalMetric).filter(
                FundamentalMetric.company_id == comp.id,
                FundamentalMetric.fiscal_year == fy,
                FundamentalMetric.basis == bas,
            ).all():
                if r.is_applicable:
                    mmap[r.metric_code] = r.value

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

        tr_scr = evaluate_trade_readiness(
            ticker=comp.ticker,
            contract=contract,
            shariah_present=sh is not None,
            latest_price_date=comp.latest_price_date,
            free_float_pct=comp.free_float_pct,
            reference_max_price_date=max_mkt_dt,
            shariah_compliant=sh.is_compliant if sh else None,
            db=db,
        )
        if trade_readiness and tr_scr["status"] != trade_readiness.upper():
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
            "base_period": contract["base_period"],
            "basis": contract["basis"],
            "valuation_confidence": (contract.get("params") or {}).get("valuation_confidence"),
            "trade_readiness_status": tr_scr["status"],
            "trade_readiness_checks": tr_scr["checks"],
            "trade_readiness_reasons": tr_scr["reasons"],
            "risk_flags": tr_scr["risk_flags"],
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
    art = load_pipeline_artifact(db, "sector_intelligence", fallback_path=SECTOR_INTEL_PATH)
    if isinstance(art, dict) and art.get("sectors"):
        return art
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

    max_mkt_dt = db.query(func.max(Company.latest_price_date)).scalar()
    results: List[Dict[str, Any]] = []
    for t in ticker_list:
        comp = db.query(Company).filter(Company.ticker == t).first()
        if not comp:
            continue
        sec = db.query(Sector).filter(Sector.id == comp.sector_id).first()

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
        pref_basis = contract.get("basis")
        fm_pairs = list({
            (fy, b)
            for fy, b in db.query(FundamentalMetric.fiscal_year, FundamentalMetric.basis)
            .filter(FundamentalMetric.company_id == comp.id)
            .all()
        })
        m_map: Dict[str, Any] = {}
        latest_yr = None
        sel_basis = None
        if fm_pairs:
            if pref_basis and any(b == pref_basis for _, b in fm_pairs):
                sel_basis = pref_basis
                latest_yr = max(y for y, b in fm_pairs if b == sel_basis)
            else:
                latest_yr = max(y for y, _ in fm_pairs)
                tb = [b for y, b in fm_pairs if y == latest_yr]
                sel_basis = "CONSOLIDATED" if "CONSOLIDATED" in tb else sorted(tb)[0]
            rows = (
                db.query(FundamentalMetric)
                .filter(
                    FundamentalMetric.company_id == comp.id,
                    FundamentalMetric.fiscal_year == latest_yr,
                    FundamentalMetric.basis == sel_basis,
                )
                .all()
            )
            m_map = {r.metric_code: (r.value if r.is_applicable else None) for r in rows}

        tr_cmp = evaluate_trade_readiness(
            ticker=comp.ticker,
            contract=contract,
            shariah_present=sh is not None,
            latest_price_date=comp.latest_price_date,
            free_float_pct=comp.free_float_pct,
            reference_max_price_date=max_mkt_dt,
            shariah_compliant=sh.is_compliant if sh else None,
            db=db,
        )
        results.append({
            "ticker": comp.ticker,
            "name": comp.name,
            "sector_code": sec.code if sec else None,
            "sector_name": sec.name if sec else None,
            "latest_fiscal_year": latest_yr,
            "basis": sel_basis or contract["basis"],
            "base_period": contract["base_period"],
            "statement_validation_status": contract["statement_validation_status"],
            "valuation_status": contract["valuation_status"],
            "trade_readiness_status": tr_cmp["status"],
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
                "gross_profit_margin": m_map.get("gross_margin") if m_map.get("gross_margin") is not None else m_map.get("gross_profit_margin"),
                "operating_margin": m_map.get("operating_margin"),
                "net_profit_margin": m_map.get("net_margin") if m_map.get("net_margin") is not None else m_map.get("net_profit_margin"),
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



# --- ML Research, Data Quality & Report Downloads ---

ML_RESULTS_PATH = ROOT_DIR / "data/processed/ml_experiment_results.json"
RISK_ANALYTICS_PATH = ROOT_DIR / "data/processed/risk_analytics.json"

ml_router = APIRouter(prefix="/api/v1/ml", tags=["ml_research"])


@ml_router.get("/experiments")
def get_ml_experiments(db: Session = Depends(get_db)) -> Dict[str, Any]:
    ml_json: Dict[str, Any] = load_pipeline_artifact(db, "ml_experiment_results", fallback_path=ML_RESULTS_PATH) or {}
    risk_json: Dict[str, Any] = load_pipeline_artifact(db, "risk_analytics", fallback_path=RISK_ANALYTICS_PATH) or {}
    json_by_model = {m.get("model_name"): m for m in (ml_json.get("models") or []) if isinstance(m, dict)}

    runs = db.query(MLExperimentRun).order_by(MLExperimentRun.id.asc()).all()
    if runs:
        baselines = json.loads(runs[0].baselines_json) if runs[0].baselines_json else {}
        return {
            "count": len(runs),
            "any_model_beats_baseline": any(r.beats_baseline for r in runs),
            "all_null_results": all(r.null_result for r in runs),
            "ml_promotion_status": ml_json.get("ml_promotion_status", "VALIDATED" if any(r.beats_baseline for r in runs) else "DISABLED"),
            "promotion_gate_config": ml_json.get("promotion_gate_config"),
            "survivorship_caveat": ml_json.get("survivorship_caveat"),
            "risk_analytics": risk_json or None,
            "baselines": baselines,
            "experiments": [
                {
                    "run_id": r.run_id,
                    "model_name": r.model_name,
                    "target_name": r.target_name,
                    "validation_scheme": r.validation_scheme,
                    "embargo_days": r.embargo_days,
                    "n_samples": r.n_samples,
                    "n_folds": r.n_folds,
                    "mean_spearman_ic": r.mean_spearman_ic,
                    "ic_ir": r.ic_ir,
                    "hac_t_stat": json_by_model.get(r.model_name, {}).get("hac_t_stat"),
                    "deflated_sharpe_prob": json_by_model.get(r.model_name, {}).get("deflated_sharpe_prob"),
                    "subperiod_ic": json_by_model.get(r.model_name, {}).get("subperiod_ic"),
                    "promotion_status": json_by_model.get(r.model_name, {}).get("promotion_status", "DISABLED" if r.null_result else "VALIDATED"),
                    "oos_rmse": r.oos_rmse,
                    "oos_sharpe_net": r.oos_sharpe_net,
                    "beats_baseline": r.beats_baseline,
                    "null_result": r.null_result,
                    "fold_metrics": json.loads(r.fold_metrics_json) if r.fold_metrics_json else [],
                    "feature_importance": json.loads(r.feature_importance_json) if r.feature_importance_json else {},
                    "predictions": json.loads(r.predictions_json) if r.predictions_json else [],
                    "limitations_summary": r.limitations_summary,
                }
                for r in runs
            ],
        }

    if ml_json:
        ml_json["risk_analytics"] = risk_json or None
        return ml_json
    return {"count": 0, "experiments": [], "all_null_results": True, "ml_promotion_status": "DISABLED"}

# --- Data Quality ---





quality_router = APIRouter(prefix="/api/v1/quality", tags=["data_quality"])

_ROOT_DIR = ROOT_DIR
INGESTION_SUMMARY_PATH = _ROOT_DIR / "data/processed/ingestion_summary.json"
GOLDEN_SET_PATH = _ROOT_DIR / "data/golden_set/ocr_golden_set.json"


@quality_router.get("")
def get_data_quality_report(
    severity: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    q_issues = db.query(DataQualityIssue).order_by(DataQualityIssue.id.desc())
    if severity:
        q_issues = q_issues.filter(DataQualityIssue.severity == severity.upper())
    issues = q_issues.limit(300).all()

    logs = db.query(IngestionLog).order_by(IngestionLog.id.desc()).all()
    log_status_counts = Counter(l.status for l in logs)
    log_stage_counts = Counter(l.stage for l in logs)

    stmts = db.query(FinancialStatement).all()
    stmt_status = Counter(s.validation_status for s in stmts)
    stmt_method = Counter(s.extraction_method for s in stmts)
    line_items_count = db.query(FinancialLineItem).count()

    ingestion_summary = load_pipeline_artifact(db, "ingestion_summary", fallback_path=INGESTION_SUMMARY_PATH) or {}

    golden_meta = {"status": "UNVERIFIED_AUTOMATED_CANDIDATE", "record_count": 0, "sample_records": []}
    if GOLDEN_SET_PATH.exists():
        try:
            g = json.loads(GOLDEN_SET_PATH.read_text(encoding="utf-8"))
            golden_meta = {
                "status": g.get("status"),
                "note": g.get("note"),
                "record_count": g.get("record_count", 0),
                "sample_records": (g.get("records") or [])[:25],
            }
        except Exception:
            pass

    return {
        "statements_total": len(stmts),
        "line_items_total": line_items_count,
        "validation_status_counts": dict(stmt_status),
        "extraction_method_counts": dict(stmt_method),
        "ingestion_logs_total": len(logs),
        "ingestion_status_counts": dict(log_status_counts),
        "ingestion_stage_counts": dict(log_stage_counts),
        "issues_total": len(issues),
        "issues": [
            {
                "id": i.id,
                "entity_type": i.entity_type,
                "entity_id": i.entity_id,
                "issue_type": i.issue_type,
                "severity": i.severity,
                "description": i.description,
                "source_reference": i.source_reference,
                "is_resolved": i.is_resolved,
            }
            for i in issues
        ],
        "company_coverage": ingestion_summary.get("companies", []),
        "golden_set": golden_meta,
    }

# --- Reports ---





reports_router = APIRouter(prefix="/api/v1/reports", tags=["reports"])


@reports_router.get("/kmi30-summary/download")
def download_kmi30_summary(
    format: str = Query("csv", pattern="^(csv|md)$"),
    db: Session = Depends(get_db),
) -> Response:
    univ = get_universe(db)["constituents"]
    if format == "csv":
        buf = io.StringIO()
        fieldnames = [
            "kmi30_rank", "ticker", "name", "sector_name", "latest_price_pkr",
            "market_cap_pkr", "index_weight_pct", "psx_pe_ttm",
            "base_intrinsic_value_pkr", "margin_of_safety", "implied_upside",
            "classification", "composite_score", "shariah_compliant", "years_covered",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for row in sorted(univ, key=lambda x: x.get("kmi30_rank") or 999):
            writer.writerow({k: row.get(k) for k in fieldnames})
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="KMI30_Valuation_Screener_Report.csv"'},
        )

    lines = [
        "# PSX KMI-30 Universe Valuation & Quantitative Screener Report",
        "",
        "| Rank | Ticker | Sector | Price (PKR) | Base Fair Value (PKR) | MoS | Classification | Quant Score | Shariah |",
        "|---:|---|---|---:|---:|---:|---|---:|---|",
    ]
    for r in sorted(univ, key=lambda x: x.get("kmi30_rank") or 999):
        mos_s = f"{r['margin_of_safety']*100:.1f}%" if r.get("margin_of_safety") is not None else "N/A"
        lines.append(
            f"| {r.get('kmi30_rank') or '-'} | {r['ticker']} | {r['sector_name']} | "
            f"{r.get('latest_price_pkr') or 'N/A'} | {r.get('base_intrinsic_value_pkr') or 'N/A'} | "
            f"{mos_s} | {r['classification']} | {r.get('composite_score') or 'N/A'} | "
            f"{'PASS' if r.get('shariah_compliant') else ('FLAG' if r.get('shariah_compliant') is False else 'N/A')} |"
        )
    return Response(
        content="\n".join(lines),
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="KMI30_Valuation_Screener_Report.md"'},
    )


@reports_router.get("/{ticker}/download")
def download_company_report(
    ticker: str,
    format: str = Query("html", pattern="^(html|md|csv)$"),
    db: Session = Depends(get_db),
) -> Response:
    t = ticker.upper().strip()
    comp = db.query(Company).filter(Company.ticker == t).first()
    if not comp:
        raise HTTPException(status_code=404, detail=f"Company '{t}' not found")

    if format == "csv":
        stmts = (
            db.query(FinancialStatement)
            .filter(FinancialStatement.company_id == comp.id)
            .order_by(FinancialStatement.fiscal_year.desc(), FinancialStatement.statement_type)
            .all()
        )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "ticker", "fiscal_year", "basis", "statement_type", "period_end_date",
            "filing_date", "concept_code", "raw_label", "reported_value",
            "reporting_scale", "normalized_value_pkr", "page_number", "source_file_name",
        ])
        for st in stmts:
            items = db.query(FinancialLineItem).filter(FinancialLineItem.statement_id == st.id).all()
            for li in items:
                writer.writerow([
                    t, st.fiscal_year, st.basis, st.statement_type, st.period_end_date.isoformat(),
                    st.filing_date.isoformat(), li.concept_code, li.raw_label, li.reported_value,
                    st.reporting_scale, li.normalized_value_pkr, li.page_number, st.source_file_name,
                ])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{t}_normalized_financials.csv"'},
        )

    memo = synthesize_company_research(db, t)
    if format == "md":
        md = [
            f"# Institutional Equity Research Report: {memo['name']} ({t})",
            "",
            f"- **Sector**: {memo['sector_name']}",
            f"- **Valuation Classification**: {memo['valuation_classification']}",
            f"- **Years Covered**: {', '.join(str(y) for y in memo['years_covered'])}",
            f"- **KMI-30 Quant Rank**: #{memo['quant_rank'].get('kmi30_rank')} (Score: {memo['quant_rank'].get('composite_score')})",
            "",
            "## Executive Thesis",
            memo["thesis_summary"],
            "",
            "## Valuation Scenarios",
            f"- **Bear Fair Value**: PKR {memo['scenarios'].get('bear_pkr')}",
            f"- **Base Fair Value**: PKR {memo['scenarios'].get('base_pkr')}",
            f"- **Bull Fair Value**: PKR {memo['scenarios'].get('bull_pkr')}",
            f"- **Current Price**: PKR {memo['scenarios'].get('current_price_pkr')}",
            "",
            "## Key Strengths",
            *[f"- {s}" for s in memo["key_strengths"]],
            "",
            "## Key Risks & Thesis Invalidation",
            *[f"- {r}" for r in memo["key_risks_and_invalidation"]],
            "",
            "## Data Limitations",
            *[f"- {l}" for l in memo["data_limitations"]],
        ]
        return Response(
            content="\n".join(md),
            media_type="text/markdown",
            headers={"Content-Disposition": f'attachment; filename="{t}_Equity_Research_Report.md"'},
        )

    # HTML printable institutional research tearsheet
    sc = memo["scenarios"]
    strengths_li = "".join(f"<li>{s}</li>" for s in memo["key_strengths"]) or "<li>No automated highlights recorded.</li>"
    risks_li = "".join(f"<li>{r}</li>" for r in memo["key_risks_and_invalidation"])
    limits_li = "".join(f"<li>{l}</li>" for l in memo["data_limitations"]) or "<li>None flagged.</li>"
    mos_pct = f"{sc['margin_of_safety']*100:.1f}%" if sc.get("margin_of_safety") is not None else "N/A"
    html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{t} - Equity Research Tearsheet</title>
<style>body{{font-family:system-ui,Segoe UI,sans-serif;max-width:900px;margin:2rem auto;color:#0f172a;line-height:1.5}}
.hdr{{border-bottom:2px solid #0f766e;padding-bottom:12px;margin-bottom:20px}}
.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0}}
.card{{background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;padding:12px}}
.lbl{{font-size:12px;color:#64748b;text-transform:uppercase}}.val{{font-size:18px;font-weight:700}}
</style></head><body>
<div class="hdr"><h1>{memo['name']} ({t})</h1>
<p><strong>Sector:</strong> {memo['sector_name']} | <strong>Classification:</strong> {memo['valuation_classification']} | <strong>Shariah:</strong> {'COMPLIANT' if memo['shariah_status'].get('is_compliant') else 'FLAGGED/UNSCREENED'}</p></div>
<div class="grid">
<div class="card"><div class="lbl">Current Price</div><div class="val">PKR {sc.get('current_price_pkr') or 'N/A'}</div></div>
<div class="card"><div class="lbl">Base Fair Value</div><div class="val">PKR {sc.get('base_pkr') or 'N/A'}</div></div>
<div class="card"><div class="lbl">Margin of Safety</div><div class="val">{mos_pct}</div></div>
<div class="card"><div class="lbl">KMI-30 Quant Rank</div><div class="val">#{memo['quant_rank'].get('kmi30_rank') or '-'}</div></div>
</div>
<h2>Executive Thesis</h2><p>{memo['thesis_summary']}</p>
<h2>Valuation Range &amp; Forensics</h2>
<p><strong>Bear / Base / Bull:</strong> PKR {sc.get('bear_pkr')} / {sc.get('base_pkr')} / {sc.get('bull_pkr')}</p>
<p><strong>Piotroski F-Score:</strong> {memo['forensic_snapshot'].get('piotroski_f_score')}/9 | <strong>Beneish M-Score:</strong> {memo['forensic_snapshot'].get('beneish_m_score')} | <strong>Altman Z':</strong> {memo['forensic_snapshot'].get('altman_z_prime')}</p>
<h2>Key Fundamental Strengths</h2><ul>{strengths_li}</ul>
<h2>Key Risks &amp; Invalidation Catalysts</h2><ul>{risks_li}</ul>
<h2>Data Coverage &amp; Limitations</h2><ul>{limits_li}</ul>
</body></html>"""
    return Response(
        content=html,
        media_type="text/html",
        headers={"Content-Disposition": f'attachment; filename="{t}_Equity_Research_Report.html"'},
    )



routers = [
    universe_router,
    market_router,
    screener_router,
    sectors_router,
    ml_router,
    quality_router,
    reports_router,
]
