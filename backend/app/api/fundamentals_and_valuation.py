"""Consolidated API Routers: Companies, Financials, Ratios/Shariah & Valuation."""

from __future__ import annotations

import json
import statistics
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core import settings
from backend.app.core import get_db
from backend.app.core import (
    Company,
    FinancialLineItem,
    FinancialStatement,
    FundamentalMetric,
    Sector,
    ShariahScreening,
    ValuationRun,
)
from backend.app.core import (
    ModelBreakdownItem,
    ModelStatus,
    ScenarioValuationItem,
    ValuationResponse,
    derive_statement_validation_status,
    evaluate_trade_readiness,
    extract_composite_contract,
    parse_params_json,
)
from backend.app.services.fundamentals import (
    classify_shariah_provenance,
    get_metric_registry,
    load_shariah_methodology,
)
from backend.app.services.quant_research import synthesize_company_research
from backend.app.services.valuation import (
    BANK_SECTOR_CODES,
    CIRCULAR_DEBT_SECTORS,
    DEFAULT_CIRCULAR_DEBT_LAMBDA,
    _derive_debt,
    blend_composite_models,
    compute_bank_residual_income,
    compute_dcf_sensitivity_grid,
    compute_fcff_dcf,
    compute_justified_pb,
    compute_ke,
    compute_trailing_dps,
    compute_two_stage_ddm,
    compute_wacc,
    get_sector_model_weights,
    get_verified_company_history_with_meta,
)






companies_router = APIRouter(prefix="/api/v1/companies", tags=["companies"])


@companies_router.get("/{ticker}")
def get_company_detail(ticker: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    t = ticker.upper().strip()
    comp = db.query(Company).filter(Company.ticker == t).first()
    if not comp:
        raise HTTPException(status_code=404, detail=f"Company '{t}' not found in KMI-30 universe")

    memo = synthesize_company_research(db, t)
    from sqlalchemy import func as _sql_func
    base_val = (
        db.query(ValuationRun)
        .filter(ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE")
        .first()
    )
    contract = extract_composite_contract(db, comp.id, base_val, latest_price_pkr=comp.latest_price_pkr)
    sh_latest = (
        db.query(ShariahScreening)
        .filter(ShariahScreening.company_id == comp.id)
        .order_by(ShariahScreening.fiscal_year.desc())
        .first()
    )
    max_mkt_dt = db.query(_sql_func.max(Company.latest_price_date)).scalar()
    tr_eval = evaluate_trade_readiness(
        ticker=t,
        contract=contract,
        shariah_present=sh_latest is not None,
        latest_price_date=comp.latest_price_date,
        free_float_pct=comp.free_float_pct,
        reference_max_price_date=max_mkt_dt,
        shariah_compliant=sh_latest.is_compliant if sh_latest else None,
        db=db,
    )
    memo.update({
        "shares_outstanding": comp.shares_outstanding,
        "free_float_shares": comp.free_float_shares,
        "free_float_pct": comp.free_float_pct,
        "face_value_pkr": comp.face_value_pkr,
        "market_cap_pkr": comp.market_cap_pkr,
        "psx_pe_ttm": comp.psx_pe_ttm,
        "latest_price_pkr": comp.latest_price_pkr,
        "latest_price_date": comp.latest_price_date.isoformat() if comp.latest_price_date else None,
        "fiscal_year_end_month": comp.fiscal_year_end_month,
        "psx_profile_url": f"https://dps.psx.com.pk/company/{comp.ticker}",
        "trade_readiness": tr_eval,
    })
    return memo


@companies_router.get("/{ticker}/memo")
def get_company_memo(ticker: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    try:
        return synthesize_company_research(db, ticker)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@companies_router.get("/{ticker}/provenance")
def get_company_provenance(
    ticker: str,
    concept: Optional[str] = Query(None),
    fiscal_year: Optional[int] = Query(None),
    basis: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    t = ticker.upper().strip()
    comp = db.query(Company).filter(Company.ticker == t).first()
    if not comp:
        raise HTTPException(status_code=404, detail=f"Company '{t}' not found")

    q = (
        db.query(FinancialLineItem, FinancialStatement)
        .join(FinancialStatement, FinancialLineItem.statement_id == FinancialStatement.id)
        .filter(FinancialStatement.company_id == comp.id)
    )
    if concept:
        q = q.filter(FinancialLineItem.concept_code == concept)
    if fiscal_year:
        q = q.filter(FinancialStatement.fiscal_year == fiscal_year)
    if basis:
        q = q.filter(FinancialStatement.basis == basis.upper())

    rows = q.order_by(FinancialStatement.fiscal_year.desc(), FinancialStatement.statement_type).limit(200).all()

    return {
        "ticker": t,
        "records": [
            {
                "fiscal_year": st.fiscal_year,
                "basis": st.basis,
                "statement_type": st.statement_type,
                "period_end_date": st.period_end_date.isoformat(),
                "filing_date": st.filing_date.isoformat(),
                "concept_code": li.concept_code,
                "raw_label": li.raw_label,
                "raw_value_text": li.raw_value_text,
                "reported_value": li.reported_value,
                "reporting_scale": 1.0 if li.concept_code in ("eps_basic", "eps_diluted", "dps") else st.reporting_scale,
                "normalized_value_pkr": li.normalized_value_pkr,
                "page_number": li.page_number,
                "note_ref": li.note_ref,
                "is_comparative": li.is_comparative,
                "bbox": json.loads(li.bbox_json) if li.bbox_json else None,
                "source_file_name": st.source_file_name,
                "source_doc_sha256": st.source_doc_sha256,
                "extraction_method": st.extraction_method,
                "validation_status": st.validation_status,
                "verification_status": li.verification_status,
                "value_origin": li.value_origin,
                "verification_evidence": li.verification_evidence,
            }
            for li, st in rows
        ],
    }

# --- Financials ---





financials_router = APIRouter(prefix="/api/v1/financials", tags=["financials"])

CONCEPT_DISPLAY_ORDER = {
    "PL": [
        "turnover_gross", "sales_tax_excise", "turnover_net", "cost_of_sales", "gross_profit",
        "distribution_cost", "admin_expenses", "operating_expenses", "other_operating_expenses",
        "other_operating_income", "total_bank_income", "operating_profit_ebit", "finance_cost",
        "profit_before_levy_and_tax", "levy_final_tax", "profit_before_tax", "income_tax",
        "taxation", "profit_after_tax", "profit_attributable_owners",
        "eps_basic", "eps_diluted",
    ],
    "BS": [
        "ppe", "rou_assets", "intangibles", "long_term_investments", "investments", "non_current_assets",
        "stores_spares", "inventory", "trade_debts", "advances", "short_term_investments",
        "cash_and_equivalents", "current_assets", "total_assets",
        "share_capital", "reserves", "revaluation_reserve", "retained_earnings", "non_controlling_interest", "total_equity",
        "long_term_borrowings", "lease_liabilities", "deferred_tax_liability", "non_current_liabilities",
        "trade_payables", "short_term_borrowings", "current_portion_lt_debt", "current_liabilities",
        "total_liabilities", "total_equity_and_liabilities",
    ],
    "CF": [
        "depreciation_amortisation", "cash_generated_from_operations", "finance_cost_paid",
        "taxes_paid", "net_cash_cfo", "operating_cash_flow", "capex", "net_cash_cfi",
        "dividends_paid", "net_cash_cff", "net_change_in_cash", "cash_beginning", "cash_ending",
    ],
}


@financials_router.get("/{ticker}")
def get_financial_statements(
    ticker: str,
    basis: Optional[str] = Query(None, description="CONSOLIDATED or UNCONSOLIDATED"),
    statement_type: Optional[str] = Query(None, description="BS, PL, or CF"),
    period_type: Optional[str] = Query(None, description="ANNUAL/FY, Q1, H1, 9M, or ALL"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    t = ticker.upper().strip()
    comp = db.query(Company).filter(Company.ticker == t).first()
    if not comp:
        raise HTTPException(status_code=404, detail=f"Company '{t}' not found")

    q_st = db.query(FinancialStatement).filter(FinancialStatement.company_id == comp.id)
    ptype_u = (period_type or "").upper().strip()
    if not ptype_u or ptype_u in ("FY", "ANNUAL"):
        q_st = q_st.filter(FinancialStatement.period_type.in_(("FY", "ANNUAL")))
    elif ptype_u != "ALL":
        q_st = q_st.filter(FinancialStatement.period_type == ptype_u)

    all_stmts = q_st.order_by(FinancialStatement.fiscal_year.asc()).all()
    available_bases = sorted({s.basis for s in all_stmts})
    if not available_bases:
        return {
            "ticker": t,
            "available_bases": [],
            "selected_basis": None,
            "years": [],
            "statements": {},
            "metadata": [],
        }

    if basis and basis.upper() in available_bases:
        selected_basis = basis.upper()
    else:
        val_b_row = (
            db.query(ValuationRun.parameters_json)
            .filter(ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE")
            .first()
        )
        val_pref_b = parse_params_json(val_b_row[0]).get("basis") if val_b_row else None
        if val_pref_b and val_pref_b in available_bases:
            selected_basis = val_pref_b
        elif "CONSOLIDATED" in available_bases and "UNCONSOLIDATED" in available_bases:
            c_cnt = sum(1 for s in all_stmts if s.basis == "CONSOLIDATED")
            u_cnt = sum(1 for s in all_stmts if s.basis == "UNCONSOLIDATED")
            selected_basis = "CONSOLIDATED" if c_cnt >= max(1, u_cnt - 2) else "UNCONSOLIDATED"
        else:
            selected_basis = available_bases[0]

    filtered = [s for s in all_stmts if s.basis == selected_basis]
    if statement_type:
        filtered = [s for s in filtered if s.statement_type == statement_type.upper()]

    years = sorted({s.fiscal_year for s in filtered})
    grouped_tables: Dict[str, List[Dict[str, Any]]] = {"PL": [], "BS": [], "CF": []}

    # Build concept rows per statement_type across years with full provenance per cell
    by_st_type: Dict[str, Dict[str, Dict[str, Any]]] = {"PL": {}, "BS": {}, "CF": {}}
    meta_list: List[Dict[str, Any]] = []

    for st in filtered:
        meta_list.append({
            "fiscal_year": st.fiscal_year,
            "statement_type": st.statement_type,
            "basis": st.basis,
            "period_end_date": st.period_end_date.isoformat(),
            "filing_date": st.filing_date.isoformat(),
            "reporting_scale": st.reporting_scale,
            "reported_unit": st.reported_unit,
            "source_fiscal_year": st.source_fiscal_year,
            "source_file_name": st.source_file_name,
            "source_doc_sha256": st.source_doc_sha256,
            "extraction_method": st.extraction_method,
            "confidence_score": st.confidence_score,
            "validation_status": st.validation_status,
            "manual_verification_status": st.manual_verification_status,
            "validation_notes": st.validation_notes,
            "audit_notes": st.audit_notes,
            "is_restated": st.is_restated,
        })
        items = db.query(FinancialLineItem).filter(FinancialLineItem.statement_id == st.id).all()
        st_map = by_st_type.setdefault(st.statement_type, {})
        for li in items:
            row = st_map.setdefault(
                li.concept_code,
                {"concept_code": li.concept_code, "raw_label": li.raw_label, "values": {}},
            )
            row["values"][str(st.fiscal_year)] = {
                "normalized_value_pkr": li.normalized_value_pkr,
                "reported_value": li.reported_value,
                "raw_value_text": li.raw_value_text,
                "proposed_value": li.proposed_value,
                "correction_reason": li.correction_reason,
                "verification_evidence": li.verification_evidence,
                "verification_status": li.verification_status,
                "value_origin": li.value_origin,
                "reporting_scale": 1.0 if li.concept_code in ("eps_basic", "eps_diluted", "dps") else st.reporting_scale,
                "page_number": li.page_number,
                "note_ref": li.note_ref,
                "raw_label": li.raw_label,
                "source_file_name": st.source_file_name,
                "source_doc_sha256": st.source_doc_sha256,
                "is_comparative": li.is_comparative,
                "bbox": json.loads(li.bbox_json) if li.bbox_json else None,
            }

    for st_type, c_map in by_st_type.items():
        order = CONCEPT_DISPLAY_ORDER.get(st_type, [])
        ordered_codes = [c for c in order if c in c_map] + sorted(c for c in c_map if c not in order)
        grouped_tables[st_type] = [c_map[c] for c in ordered_codes]

    return {
        "ticker": t,
        "company_name": comp.name,
        "available_bases": available_bases,
        "selected_basis": selected_basis,
        "years": years,
        "statements": grouped_tables,
        "metadata": meta_list,
    }

# --- Ratios & Shariah ---





ratios_router = APIRouter(prefix="/api/v1", tags=["ratios_and_shariah"])


@ratios_router.get("/ratios/{ticker}")
def get_company_ratios(
    ticker: str,
    basis: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    t = ticker.upper().strip()
    comp = db.query(Company).filter(Company.ticker == t).first()
    if not comp:
        raise HTTPException(status_code=404, detail=f"Company '{t}' not found")

    all_rows = (
        db.query(FundamentalMetric)
        .filter(FundamentalMetric.company_id == comp.id)
        .order_by(FundamentalMetric.fiscal_year.asc())
        .all()
    )
    bases = sorted({r.basis for r in all_rows})
    if basis and basis.upper() in bases:
        sel_basis = basis.upper()
    else:
        val_b_row = (
            db.query(ValuationRun.parameters_json)
            .filter(ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE")
            .first()
        )
        val_pref_b = parse_params_json(val_b_row[0]).get("basis") if val_b_row else None
        if val_pref_b and val_pref_b in bases:
            sel_basis = val_pref_b
        else:
            sel_basis = "CONSOLIDATED" if "CONSOLIDATED" in bases else (bases[0] if bases else None)

    filtered = [r for r in all_rows if r.basis == sel_basis] if sel_basis else []
    years = sorted({r.fiscal_year for r in filtered})

    by_category: Dict[str, Dict[str, Any]] = {}
    for r in filtered:
        cat_map = by_category.setdefault(r.category, {})
        entry = cat_map.setdefault(
            r.metric_code,
            {
                "metric_code": r.metric_code,
                "metric_name": r.metric_name,
                "unit": r.unit,
                "formula": r.formula,
                "is_applicable": r.is_applicable,
                "values": {},
            },
        )
        entry["values"][str(r.fiscal_year)] = {
            "value": r.value,
            "is_applicable": r.is_applicable,
            "status_reason": r.status_reason,
            "inputs": json.loads(r.inputs_json) if r.inputs_json else None,
            "provenance": json.loads(r.source_provenance_json) if r.source_provenance_json else None,
        }

    formatted_categories = {
        cat: list(metrics.values())
        for cat, metrics in by_category.items()
    }

    shariah_rows = (
        db.query(ShariahScreening)
        .filter(ShariahScreening.company_id == comp.id)
        .order_by(ShariahScreening.fiscal_year.desc())
        .all()
    )

    return {
        "ticker": t,
        "company_name": comp.name,
        "available_bases": bases,
        "selected_basis": sel_basis,
        "years": years,
        "as_of_price_date": comp.latest_price_date.isoformat() if comp.latest_price_date else None,
        "metric_registry": get_metric_registry(),
        "shariah_methodology": load_shariah_methodology(),
        "categories": formatted_categories,
        "shariah_history": [
            {
                "fiscal_year": s.fiscal_year,
                "as_of_date": s.as_of_date.isoformat(),
                "is_compliant": s.is_compliant,
                "core_business_compliant": s.core_business_compliant,
                "debt_to_assets": s.debt_to_assets,
                "debt_screen_passed": s.debt_screen_passed,
                "non_compliant_investments_ratio": s.non_compliant_investments_ratio,
                "investments_screen_passed": s.investments_screen_passed,
                "non_compliant_income_ratio": s.non_compliant_income_ratio,
                "income_screen_passed": s.income_screen_passed,
                "illiquid_to_assets_ratio": s.illiquid_to_assets_ratio,
                "illiquid_screen_passed": s.illiquid_screen_passed,
                "net_liquid_assets_per_share": s.net_liquid_assets_per_share,
                "market_price": s.market_price,
                "price_to_nlaps_passed": s.price_to_nlaps_passed,
                "purification_factor": s.purification_factor,
                **classify_shariah_provenance(
                    ticker=t,
                    core_business_compliant=bool(s.core_business_compliant),
                    debt_to_assets=s.debt_to_assets,
                    debt_screen_passed=s.debt_screen_passed,
                    non_compliant_investments_ratio=s.non_compliant_investments_ratio,
                    investments_screen_passed=s.investments_screen_passed,
                    non_compliant_income_ratio=s.non_compliant_income_ratio,
                    income_screen_passed=s.income_screen_passed,
                    illiquid_to_assets_ratio=s.illiquid_to_assets_ratio,
                    illiquid_screen_passed=s.illiquid_screen_passed,
                    price_to_nlaps_passed=s.price_to_nlaps_passed,
                    fiscal_year=s.fiscal_year,
                ),
            }
            for s in shariah_rows
        ],
    }


@ratios_router.get("/shariah")
def get_shariah_universe(db: Session = Depends(get_db)) -> Dict[str, Any]:
    rows = db.query(Company, Sector).join(Sector, Company.sector_id == Sector.id).order_by(Company.ticker).all()
    items: List[Dict[str, Any]] = []
    class_counts: Dict[str, int] = {}
    for comp, sec in rows:
        sh = (
            db.query(ShariahScreening)
            .filter(ShariahScreening.company_id == comp.id)
            .order_by(ShariahScreening.fiscal_year.desc())
            .first()
        )
        prov = (
            classify_shariah_provenance(
                ticker=comp.ticker,
                core_business_compliant=bool(sh.core_business_compliant),
                debt_to_assets=sh.debt_to_assets,
                debt_screen_passed=sh.debt_screen_passed,
                non_compliant_investments_ratio=sh.non_compliant_investments_ratio,
                investments_screen_passed=sh.investments_screen_passed,
                non_compliant_income_ratio=sh.non_compliant_income_ratio,
                income_screen_passed=sh.income_screen_passed,
                illiquid_to_assets_ratio=sh.illiquid_to_assets_ratio,
                illiquid_screen_passed=sh.illiquid_screen_passed,
                price_to_nlaps_passed=sh.price_to_nlaps_passed,
                fiscal_year=sh.fiscal_year,
            )
            if sh
            else {
                "compliance_classification": "INSUFFICIENT_DATA",
                "screen_data_basis": {},
                "failed_verified_screens": [],
                "failed_proxy_screens": [],
                "provenance_note": "No verified financial statements available for Shariah screening.",
            }
        )
        cls_key = prov["compliance_classification"]
        class_counts[cls_key] = class_counts.get(cls_key, 0) + 1
        items.append({
            "ticker": comp.ticker,
            "name": comp.name,
            "sector_name": sec.name,
            "fiscal_year": sh.fiscal_year if sh else None,
            "is_compliant": sh.is_compliant if sh else None,
            "core_business_compliant": sh.core_business_compliant if sh else None,
            "debt_to_assets": sh.debt_to_assets if sh else None,
            "debt_screen_passed": sh.debt_screen_passed if sh else None,
            "non_compliant_investments_ratio": sh.non_compliant_investments_ratio if sh else None,
            "investments_screen_passed": sh.investments_screen_passed if sh else None,
            "non_compliant_income_ratio": sh.non_compliant_income_ratio if sh else None,
            "income_screen_passed": sh.income_screen_passed if sh else None,
            "illiquid_to_assets_ratio": sh.illiquid_to_assets_ratio if sh else None,
            "illiquid_screen_passed": sh.illiquid_screen_passed if sh else None,
            "net_liquid_assets_per_share": sh.net_liquid_assets_per_share if sh else None,
            "market_price": sh.market_price if sh else comp.latest_price_pkr,
            "price_to_nlaps_passed": sh.price_to_nlaps_passed if sh else None,
            "purification_factor": sh.purification_factor if sh else None,
            **prov,
        })
    return {
        "count": len(items),
        "methodology": load_shariah_methodology(),
        "classification_summary": class_counts,
        "companies": items,
    }

# --- Valuation ---





valuation_router = APIRouter(prefix="/api/v1/valuation", tags=["valuation"])


class ValuationSimulateRequest(BaseModel):
    risk_free_rate: Optional[float] = Field(None, ge=0.05, le=0.35)
    equity_risk_premium: Optional[float] = Field(None, ge=0.02, le=0.15)
    country_risk_premium: Optional[float] = Field(None, ge=0.0, le=0.12)
    beta_adjusted: Optional[float] = Field(None, ge=0.2, le=2.5)
    stage1_growth: Optional[float] = Field(None, ge=-0.10, le=0.25)
    terminal_growth: Optional[float] = Field(None, ge=0.0, le=settings.MAX_TERMINAL_GROWTH)
    circular_debt_haircut: Optional[float] = Field(None, ge=0.0, le=0.60)


@valuation_router.get("/{ticker}", response_model=ValuationResponse)
def get_company_valuation(ticker: str, db: Session = Depends(get_db)) -> ValuationResponse:
    t = ticker.upper().strip()
    comp = db.query(Company).filter(Company.ticker == t).first()
    if not comp:
        raise HTTPException(status_code=404, detail=f"Company '{t}' not found")
    sec = db.query(Sector).filter(Sector.id == comp.sector_id).first()

    runs = (
        db.query(ValuationRun)
        .filter(ValuationRun.company_id == comp.id)
        .order_by(ValuationRun.id.asc())
        .all()
    )
    if not runs:
        stmt_status, max_fy = derive_statement_validation_status(db, comp.id, None)
        return ValuationResponse(
            ticker=t,
            name=comp.name,
            sector_code=sec.code if sec else None,
            sector_name=sec.name if sec else None,
            available=False,
            statement_validation_status=stmt_status,
            valuation_status="INSUFFICIENT_VERIFIED_DATA",
            fiscal_year_used=None,
            latest_filing_fiscal_year=max_fy,
            current_price=round(float(comp.latest_price_pkr), 2) if comp.latest_price_pkr else None,
            classification="Insufficient Verified Data",
            valuation_data_warning="INSUFFICIENT_VERIFIED_DATA",
        )

    comp_runs = [r for r in runs if r.model_type == "COMPOSITE"]
    base_comp = next((r for r in comp_runs if r.scenario == "BASE"), None)
    contract = extract_composite_contract(db, comp.id, base_comp, latest_price_pkr=comp.latest_price_pkr)
    base_params = contract["params"]

    scenarios: Dict[str, ScenarioValuationItem] = {}
    for r in comp_runs:
        sc_p = parse_params_json(r.parameters_json)
        sc_valid = bool(r.is_applicable and r.intrinsic_value_pkr and r.intrinsic_value_pkr > 0 and contract["available"])
        sc_fv = round(float(r.intrinsic_value_pkr), 2) if sc_valid else None
        sc_px = round(float(r.current_price_pkr), 2) if r.current_price_pkr else contract["current_price"]
        sc_up = (
            round((sc_fv - sc_px) / sc_px, 4)
            if (sc_fv is not None and sc_px is not None and sc_px > 0)
            else None
        )
        sc_mos = (
            round((sc_fv - sc_px) / sc_fv, 4)
            if (sc_fv is not None and sc_px is not None and sc_fv > 0)
            else None
        )
        scenarios[r.scenario] = ScenarioValuationItem(
            scenario=r.scenario,  # type: ignore[arg-type]
            is_applicable=sc_valid,
            fair_value=sc_fv,
            current_price=sc_px,
            upside_pct=sc_up,
            margin_of_safety=sc_mos,
            classification=r.classification,
            wacc=r.wacc,
            cost_of_equity=r.cost_of_equity,
            terminal_growth_rate=r.terminal_growth_rate,
            unadjusted_fair_value=sc_p.get("unadjusted_fair_value") if sc_valid else None,
            circular_debt_haircut_per_share=sc_p.get("circular_debt_haircut_per_share") if sc_valid else None,
        )

    models_list: List[ModelBreakdownItem] = []
    seen_models: set[str] = set()
    base_sub_runs = [r for r in runs if r.scenario == "BASE" and r.model_type != "COMPOSITE"]
    for r in base_sub_runs:
        seen_models.add(r.model_type)
        mp = parse_params_json(r.parameters_json)
        reason = mp.get("reason")
        st_raw = mp.get("status") or ("VALID" if r.is_applicable else "INVALID")
        base_w = float(mp.get("base_weight") or 0.0)
        norm_w = float(mp.get("weight") or 0.0) if (r.is_applicable and st_raw == "VALID") else 0.0

        if r.is_applicable and st_raw == "VALID" and r.intrinsic_value_pkr and r.intrinsic_value_pkr > 0:
            m_status: ModelStatus = "VALID"
            raw_v = mp.get("unadjusted_fair_value") or r.intrinsic_value_pkr
            adj_v = mp.get("adjusted_fair_value") or r.intrinsic_value_pkr
            m_upside = r.implied_upside
            excl = None
        else:
            if reason in ("NON_MEANINGFUL_DIVIDEND", "UNSUITABLE_LOW_PAYOUT_REINVESTOR"):
                m_status = "NON_MEANINGFUL_DIVIDEND"
            elif reason == "DISABLED_FOR_SECTOR":
                m_status = "DISABLED_FOR_SECTOR"
            else:
                m_status = "INVALID"
            raw_v = None
            adj_v = None
            m_upside = None
            excl = reason or st_raw

        models_list.append(
            ModelBreakdownItem(
                model_name=r.model_type,
                status=m_status,
                raw_value=round(float(raw_v), 2) if raw_v is not None else None,
                adjusted_value=round(float(adj_v), 2) if adj_v is not None else None,
                base_weight=round(base_w, 6),
                normalized_weight=round(norm_w, 6),
                exclusion_reason=excl,
                circular_debt_haircut_per_share=mp.get("circular_debt_haircut_per_share"),
                upside_pct=m_upside,
                details=mp,
            )
        )

    for dis_m in base_params.get("disabled_models") or []:
        if dis_m not in seen_models:
            seen_models.add(dis_m)
            models_list.append(
                ModelBreakdownItem(
                    model_name=str(dis_m),
                    status="DISABLED_FOR_SECTOR",
                    raw_value=None,
                    adjusted_value=None,
                    base_weight=0.0,
                    normalized_weight=0.0,
                    exclusion_reason="DISABLED_FOR_SECTOR",
                )
            )

    sensitivity_data = (
        json.loads(base_comp.sensitivity_json)
        if (base_comp and base_comp.sensitivity_json and contract["available"])
        else None
    )

    sh_latest = (
        db.query(ShariahScreening)
        .filter(ShariahScreening.company_id == comp.id)
        .order_by(ShariahScreening.fiscal_year.desc())
        .first()
    )
    from sqlalchemy import func as _sql_func
    max_mkt_dt = db.query(_sql_func.max(Company.latest_price_date)).scalar()
    tr_eval = evaluate_trade_readiness(
        ticker=t,
        contract=contract,
        shariah_present=sh_latest is not None,
        latest_price_date=comp.latest_price_date,
        free_float_pct=comp.free_float_pct,
        reference_max_price_date=max_mkt_dt,
        shariah_compliant=sh_latest.is_compliant if sh_latest else None,
        db=db,
    )

    return ValuationResponse(
        ticker=t,
        name=comp.name,
        sector_code=sec.code if sec else None,
        sector_name=sec.name if sec else None,
        available=contract["available"],
        statement_validation_status=contract["statement_validation_status"],
        valuation_status=contract["valuation_status"],
        fiscal_year_used=contract["fiscal_year_used"],
        latest_filing_fiscal_year=contract["latest_filing_fiscal_year"],
        basis=contract["basis"],
        base_period=contract["base_period"],
        has_ttm=contract["has_ttm"],
        current_price=contract["current_price"],
        unadjusted_fair_value=contract["unadjusted_fair_value"],
        circular_debt_haircut_per_share=contract["circular_debt_haircut_per_share"],
        fair_value=contract["fair_value"],
        upside_pct=contract["upside_pct"],
        margin_of_safety=contract["margin_of_safety"],
        classification=contract["classification"],
        valuation_data_warning=contract["valuation_data_warning"],
        circular_debt_detail=contract["circular_debt_detail"],
        valuation_divergence_warning=contract["valuation_divergence_warning"],
        divergence_details=contract["divergence_details"],
        wacc=contract["wacc"],
        cost_of_equity=contract["cost_of_equity"],
        terminal_growth_rate=contract["terminal_growth_rate"],
        data_quality_score=contract["data_quality_score"],
        methodology_version=contract["methodology_version"],
        models=models_list,
        scenarios=scenarios,
        sensitivity=sensitivity_data,
        parameters=base_params or None,
        notes=base_comp.notes if base_comp else None,
        epv_model=base_params.get("epv_model"),
        reverse_dcf_implied_growth=base_params.get("reverse_dcf_implied_growth"),
        monte_carlo=base_params.get("monte_carlo"),
        beta_bottom_up=base_params.get("beta_bottom_up"),
        valuation_confidence=base_params.get("valuation_confidence"),
        macro_provenance=base_params.get("macro_provenance"),
        trade_readiness=tr_eval,
    )


@valuation_router.post("/{ticker}/simulate")
def simulate_valuation(
    ticker: str,
    req: ValuationSimulateRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    t = ticker.upper().strip()
    comp = db.query(Company).filter(Company.ticker == t).first()
    if not comp:
        raise HTTPException(status_code=404, detail=f"Company '{t}' not found")
    sec = db.query(Sector).filter(Sector.id == comp.sector_id).first()
    sec_code = sec.code if sec else ""

    base_run = (
        db.query(ValuationRun)
        .filter(
            ValuationRun.company_id == comp.id,
            ValuationRun.model_type == "COMPOSITE",
            ValuationRun.scenario == "BASE",
        )
        .first()
    )
    if not base_run or not base_run.parameters_json:
        raise HTTPException(status_code=400, detail="Insufficient baseline valuation parameters to simulate.")

    params = json.loads(base_run.parameters_json)
    if params.get("status") == "INSUFFICIENT_VERIFIED_DATA" or not base_run.is_applicable:
        raise HTTPException(status_code=400, detail="Company blocked by Phase 4 VERIFIED-only data-quality gate.")

    rf = req.risk_free_rate if req.risk_free_rate is not None else float(params.get("risk_free_rate", settings.SBP_RISK_FREE_RATE))
    erp = req.equity_risk_premium if req.equity_risk_premium is not None else float(params.get("erp", settings.EQUITY_RISK_PREMIUM))
    crp = req.country_risk_premium if req.country_risk_premium is not None else float(params.get("crp", settings.COUNTRY_RISK_PREMIUM))
    beta = req.beta_adjusted if req.beta_adjusted is not None else float(params.get("beta_adjusted", 1.0))
    tg = min(req.terminal_growth if req.terminal_growth is not None else float(base_run.terminal_growth_rate or settings.DEFAULT_TERMINAL_GROWTH), settings.MAX_TERMINAL_GROWTH)
    g1 = req.stage1_growth if req.stage1_growth is not None else 0.08
    default_hc = DEFAULT_CIRCULAR_DEBT_LAMBDA if sec_code in CIRCULAR_DEBT_SECTORS else 0.0
    haircut = req.circular_debt_haircut if req.circular_debt_haircut is not None else float(base_run.circular_debt_haircut if base_run.circular_debt_haircut is not None else default_hc)

    ke = compute_ke(rf, erp, beta, crp)
    shares = comp.shares_outstanding or 1.0
    price = comp.latest_price_pkr or base_run.current_price_pkr or 1.0
    mcap = price * shares
    _, hist, gate_meta = get_verified_company_history_with_meta(db, comp.id, market_cap_pkr=mcap)
    latest_yr = gate_meta.get("latest_verified_fy")
    facts = hist.get(latest_yr, {}) if latest_yr else {}
    is_bank = sec_code in BANK_SECTOR_CODES

    debt_curr = _derive_debt(facts)
    cash_total = abs(facts.get("cash_and_equivalents", 0.0)) + abs(facts.get("short_term_investments", 0.0))
    trade_debts = abs(facts.get("trade_debts", 0.0))
    turnover_latest = abs(facts.get("turnover_net", 0.0))
    minority = abs(facts.get("non_controlling_interest", 0.0))
    kd = params.get("kd")
    eff_tax = float(params.get("effective_tax_rate", 0.39))
    mcap = price * shares

    wacc = None
    wacc_sovereign_floor = rf + 0.01
    if not is_bank:
        if kd is None or debt_curr <= 0:
            wacc = max(ke, wacc_sovereign_floor)
        else:
            ev_d = mcap + debt_curr
            eq_w = mcap / ev_d if ev_d > 0 else 1.0
            wacc = compute_wacc(ke, float(kd), eq_w, 1.0 - eq_w, eff_tax, sector_code=sec_code, sovereign_floor=wacc_sovereign_floor)

    base_fcff = params.get("base_fcff_pkr")
    ttm_eps_sim = (params.get("ttm_metrics") or {}).get("ttm_eps")
    if ttm_eps_sim is None:
        pat_sim = facts.get("profit_attributable_owners") or facts.get("profit_after_tax")
        ttm_eps_sim = (pat_sim / shares) if (pat_sim and shares > 0) else None
    div_info = compute_trailing_dps(db, comp.id, price, as_of_year=latest_yr, eps_pkr=ttm_eps_sim)
    dps = div_info["trailing_dps"] if div_info["is_meaningful"] else 0.0
    base_weights, disabled_models = get_sector_model_weights(sec_code, tech_ddm_enabled=bool(div_info["is_meaningful"]))

    sim_models: Dict[str, Dict[str, Any]] = {}

    if is_bank:
        te = facts.get("total_equity")
        bvps = (te / shares) if (te and te > 0) else 0.0
        roe_hist = []
        for y in sorted(hist.keys())[-3:]:
            yp, ye = hist[y].get("profit_after_tax"), hist[y].get("total_equity")
            if yp and ye and ye > 0:
                roe_hist.append(yp / ye)
        norm_roe = statistics.mean(roe_hist) if roe_hist else 0.18
        if bvps > 0:
            sim_models["RESIDUAL_INCOME"] = compute_bank_residual_income(bvps, norm_roe, ke, terminal_growth=tg)
            sim_models["JUSTIFIED_PB"] = compute_justified_pb(bvps, norm_roe, ke, terminal_growth=tg)
    else:
        cyc_anc = params.get("cyclical_normalization")
        if not params.get("da_scale_anomaly") and base_fcff and base_fcff > 0 and wacc:
            dcf = compute_fcff_dcf(
                base_fcff=float(base_fcff),
                stage1_growth=g1,
                terminal_growth=tg,
                wacc=wacc,
                cash_pkr=cash_total,
                total_debt_pkr=debt_curr,
                minority_interest_pkr=minority,
                trade_debts_pkr=trade_debts,
                circular_debt_haircut=haircut,
                shares_outstanding=shares,
                turnover_pkr=turnover_latest,
                sector_code=sec_code,
                cyclical_anchors=cyc_anc,
            )
            sim_models["DCF_FCFF"] = dcf
            if dcf.get("status") == "VALID":
                sim_models["sensitivity"] = compute_dcf_sensitivity_grid(
                    base_fcff=float(base_fcff),
                    stage1_growth=g1,
                    base_wacc=wacc,
                    base_tg=tg,
                    cash_pkr=cash_total,
                    total_debt_pkr=debt_curr,
                    minority_interest_pkr=minority,
                    trade_debts_pkr=trade_debts,
                    circular_debt_haircut=haircut,
                    shares_outstanding=shares,
                    turnover_pkr=turnover_latest,
                    sector_code=sec_code,
                    cyclical_anchors=cyc_anc,
                )

    if "DDM_TWO_STAGE" in base_weights:
        if div_info["is_meaningful"]:
            sim_models["DDM_TWO_STAGE"] = compute_two_stage_ddm(float(dps), g1, tg, ke)
        else:
            sim_models["DDM_TWO_STAGE"] = {"status": "INVALID", "reason": div_info.get("reason") or "NON_MEANINGFUL_DIVIDEND", "intrinsic_value_pkr": None}

    rel_comp = (params.get("component_models") or {}).get("RELATIVE_MULTIPLES")
    if rel_comp and rel_comp.get("status") == "VALID":
        sim_models["RELATIVE_MULTIPLES"] = rel_comp

    blend = blend_composite_models({k: v for k, v in sim_models.items() if k != "sensitivity"}, base_weights)
    blended = blend["fair_value"]
    upside = round((blended - price) / price, 4) if (blended is not None and blended > 0 and price > 0) else None
    mos = round((blended - price) / blended, 4) if (blended is not None and blended > 0) else None

    return {
        "ticker": t,
        "status": blend["status"],
        "ke": round(ke, 5),
        "wacc": round(wacc, 5) if wacc is not None else None,
        "terminal_growth_used": tg,
        "circular_debt_haircut": haircut,
        "current_price_pkr": round(price, 2),
        "fair_value": blended,
        "intrinsic_value_pkr": blended,
        "unadjusted_fair_value": blend["unadjusted_fair_value"],
        "circular_debt_haircut_per_share": blend["circular_debt_haircut_per_share"],
        "adjusted_fair_value": blend["adjusted_fair_value"],
        "normalized_weights": blend["normalized_weights"],
        "disabled_models": disabled_models,
        "excluded_models": blend["excluded_models"],
        "valuation_divergence_warning": blend["valuation_divergence_warning"],
        "divergence_details": blend["divergence_details"],
        "upside_pct": upside,
        "implied_upside": upside,
        "margin_of_safety": mos,
        "models": sim_models,
    }

routers = [companies_router, financials_router, ratios_router, valuation_router]
