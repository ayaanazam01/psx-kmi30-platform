"""Pydantic v2 contracts & shared valuation-gate extraction helpers for FastAPI routers."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.models.financial_statement import FinancialStatement
from backend.app.models.valuation import ValuationRun

StatementValidationStatus = Literal["VERIFIED", "REVIEW_REQUIRED", "REJECTED"]
ValuationStatus = Literal["VERIFIED", "STALE_PERIOD_FALLBACK", "INSUFFICIENT_VERIFIED_DATA"]
ModelStatus = Literal["VALID", "INVALID", "DISABLED_FOR_SECTOR", "NON_MEANINGFUL_DIVIDEND"]


class CircularDebtDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    dso_days: Optional[float] = None
    dso_benchmark_days: Optional[float] = None
    excess_receivables_pkr: Optional[float] = None
    haircut_rate: Optional[float] = None
    circular_debt_haircut_per_share: float = 0.0
    applied_to_composite: bool = False


class DivergenceDetails(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    high_model: str
    high_value: float
    low_model: str
    low_value: float
    median_value: Optional[float] = None
    spread_ratio: float
    max_min_ratio: float


class ModelBreakdownItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    model_name: str
    status: ModelStatus
    raw_value: Optional[float] = None
    adjusted_value: Optional[float] = None
    base_weight: float = 0.0
    normalized_weight: float = 0.0
    exclusion_reason: Optional[str] = None
    circular_debt_haircut_per_share: Optional[float] = None
    upside_pct: Optional[float] = None
    details: Optional[Dict[str, Any]] = None


class ScenarioValuationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    scenario: Literal["BEAR", "BASE", "BULL"]
    is_applicable: bool
    fair_value: Optional[float] = None
    current_price: Optional[float] = None
    upside_pct: Optional[float] = None
    margin_of_safety: Optional[float] = None
    classification: str
    wacc: Optional[float] = None
    cost_of_equity: Optional[float] = None
    terminal_growth_rate: Optional[float] = None
    unadjusted_fair_value: Optional[float] = None
    circular_debt_haircut_per_share: Optional[float] = None


class SensitivityCell(BaseModel):
    wacc: float
    terminal_g: float
    intrinsic_value_pkr: float
    implied_upside: float


class SensitivityMatrix(BaseModel):
    ticker: str
    cells: list[SensitivityCell]
    wacc_range: list[float]
    tg_range: list[float]


class ValuationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticker: str
    name: Optional[str] = None
    sector_code: Optional[str] = None
    sector_name: Optional[str] = None
    available: bool

    statement_validation_status: StatementValidationStatus
    valuation_status: ValuationStatus

    fiscal_year_used: Optional[int] = None
    latest_filing_fiscal_year: Optional[int] = None
    basis: Optional[str] = None
    base_period: Optional[str] = None
    has_ttm: bool = False

    current_price: Optional[float] = None
    unadjusted_fair_value: Optional[float] = None
    circular_debt_haircut_per_share: Optional[float] = None
    fair_value: Optional[float] = None
    upside_pct: Optional[float] = None
    margin_of_safety: Optional[float] = None

    classification: str = "Insufficient Verified Data"
    valuation_data_warning: Optional[str] = None

    circular_debt_detail: Optional[CircularDebtDetail] = None
    valuation_divergence_warning: bool = False
    divergence_details: Optional[DivergenceDetails] = None

    wacc: Optional[float] = None
    cost_of_equity: Optional[float] = None
    terminal_growth_rate: Optional[float] = None
    data_quality_score: Optional[float] = None
    methodology_version: Optional[str] = None

    models: List[ModelBreakdownItem] = Field(default_factory=list)
    scenarios: Dict[str, ScenarioValuationItem] = Field(default_factory=dict)
    sensitivity: Optional[Dict[str, Any]] = None
    parameters: Optional[Dict[str, Any]] = None
    notes: Optional[str] = None


def parse_params_json(raw: Optional[str]) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def derive_statement_validation_status(
    db: Session,
    company_id: int,
    fiscal_year_used: Optional[int] = None,
) -> tuple[StatementValidationStatus, Optional[int]]:
    """Return (statement_validation_status, latest_filing_fiscal_year) for a company."""
    raw_rows = (
        db.query(
            FinancialStatement.fiscal_year,
            FinancialStatement.validation_status,
            FinancialStatement.source_file_name,
        )
        .filter(
            FinancialStatement.company_id == company_id,
            FinancialStatement.period_type.in_(("FY", "ANNUAL")),
        )
        .all()
    )
    if not raw_rows:
        return "REJECTED", None
    non_q = [(fy, vs) for fy, vs, src in raw_rows if "_quarterly_" not in (src or "").lower()]
    rows = non_q if non_q else [(fy, vs) for fy, vs, _ in raw_rows]

    max_fy = max(r[0] for r in rows)
    if fiscal_year_used is not None:
        used_statuses = {r[1] for r in rows if r[0] == fiscal_year_used}
        if "VERIFIED" in used_statuses:
            return "VERIFIED", max_fy

    latest_statuses = {r[1] for r in rows if r[0] == max_fy}
    if "VERIFIED" in latest_statuses and fiscal_year_used is not None:
        return "VERIFIED", max_fy
    if "REVIEW_REQUIRED" in latest_statuses:
        return "REVIEW_REQUIRED", max_fy
    all_statuses = {r[1] for r in rows}
    if "REVIEW_REQUIRED" in all_statuses and fiscal_year_used is None:
        return "REVIEW_REQUIRED", max_fy
    return "REJECTED", max_fy


def extract_composite_contract(
    db: Session,
    company_id: int,
    base_run: Optional[ValuationRun],
    latest_price_pkr: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Canonical single source of truth for ValuationStatus, nullable fair_value/upside_pct,
    circular-debt attribution, and divergence flags across all API routers.
    """
    params = parse_params_json(base_run.parameters_json) if base_run else {}
    is_blocked = (
        base_run is None
        or not base_run.is_applicable
        or params.get("status") == "INSUFFICIENT_VERIFIED_DATA"
    )

    fy_used = None if is_blocked else params.get("latest_fiscal_year")
    stmt_status, max_fy = derive_statement_validation_status(db, company_id, fy_used)
    latest_filing_fy = params.get("all_max_fiscal_year") or max_fy

    price = float(latest_price_pkr) if latest_price_pkr is not None else (
        float(base_run.current_price_pkr) if (base_run and base_run.current_price_pkr) else None
    )

    if is_blocked:
        return {
            "available": False,
            "statement_validation_status": stmt_status,
            "valuation_status": "INSUFFICIENT_VERIFIED_DATA",
            "fiscal_year_used": None,
            "latest_filing_fiscal_year": latest_filing_fy,
            "basis": params.get("basis"),
            "base_period": None,
            "has_ttm": False,
            "current_price": round(price, 2) if price is not None else None,
            "unadjusted_fair_value": None,
            "circular_debt_haircut_per_share": None,
            "fair_value": None,
            "upside_pct": None,
            "margin_of_safety": None,
            "classification": "Insufficient Verified Data",
            "valuation_data_warning": params.get("valuation_data_warning") or "INSUFFICIENT_VERIFIED_DATA",
            "circular_debt_detail": None,
            "valuation_divergence_warning": False,
            "divergence_details": None,
            "wacc": None,
            "cost_of_equity": None,
            "terminal_growth_rate": None,
            "data_quality_score": base_run.data_quality_score if base_run else 0.0,
            "methodology_version": base_run.methodology_version if base_run else "v2.0.0",
            "params": params,
        }

    warn = params.get("valuation_data_warning")
    val_status: ValuationStatus = "STALE_PERIOD_FALLBACK" if warn == "STALE_PERIOD_FALLBACK" else "VERIFIED"

    raw_fv = params.get("fair_value")
    if raw_fv is None:
        raw_fv = base_run.intrinsic_value_pkr
    fv = round(float(raw_fv), 2) if (raw_fv is not None and float(raw_fv) > 0) else None

    if fv is None:
        upside = None
        mos = None
        unadj_fv = None
    else:
        upside = (
            round((fv - price) / price, 4)
            if (price is not None and price > 0)
            else base_run.implied_upside
        )
        mos = round((fv - price) / fv, 4) if (price is not None and price > 0) else base_run.margin_of_safety
        raw_unadj = params.get("unadjusted_fair_value")
        unadj_fv = round(float(raw_unadj), 2) if raw_unadj is not None else fv

    # Circular-debt attribution (composite-applied OR standalone DCF DSO exposure, e.g. SSGC/PPL)
    cd_raw = params.get("circular_debt_detail")
    comp_hc = float(params.get("circular_debt_haircut_per_share") or 0.0)
    dcf_hc = float(params.get("dcf_circular_debt_haircut_per_share") or 0.0)

    cd_detail: Optional[CircularDebtDetail] = None
    cd_haircut_ps: Optional[float] = None
    if isinstance(cd_raw, dict):
        hc_detail = float(cd_raw.get("haircut_per_share") or dcf_hc or comp_hc or 0.0)
        cd_detail = CircularDebtDetail(
            dso_days=cd_raw.get("dso"),
            dso_benchmark_days=cd_raw.get("dso_norm"),
            excess_receivables_pkr=cd_raw.get("excess_receivables_pkr"),
            haircut_rate=cd_raw.get("haircut_lambda"),
            circular_debt_haircut_per_share=round(hc_detail, 2),
            applied_to_composite=bool(comp_hc > 0.0),
        )
        cd_haircut_ps = round(comp_hc if comp_hc > 0.0 else hc_detail, 2)
    elif comp_hc > 0.0 or dcf_hc > 0.0:
        cd_haircut_ps = round(comp_hc if comp_hc > 0.0 else dcf_hc, 2)

    div_warn = bool(params.get("valuation_divergence_warning", False))
    div_raw = params.get("divergence_details")
    div_details: Optional[DivergenceDetails] = None
    if div_warn and isinstance(div_raw, dict):
        div_details = DivergenceDetails(
            high_model=str(div_raw["high_model"]),
            high_value=float(div_raw["high_value_pkr"]),
            low_model=str(div_raw["low_model"]),
            low_value=float(div_raw["low_value_pkr"]),
            median_value=float(div_raw["median_value_pkr"]) if div_raw.get("median_value_pkr") is not None else None,
            spread_ratio=float(div_raw["spread_ratio"]),
            max_min_ratio=float(div_raw["max_min_ratio"]),
        )

    return {
        "available": fv is not None,
        "statement_validation_status": stmt_status,
        "valuation_status": val_status if fv is not None else "INSUFFICIENT_VERIFIED_DATA",
        "fiscal_year_used": fy_used,
        "latest_filing_fiscal_year": latest_filing_fy,
        "basis": params.get("basis"),
        "base_period": params.get("base_period") or (f"FY{fy_used}" if fy_used else None),
        "has_ttm": bool(params.get("has_ttm", False)),
        "current_price": round(price, 2) if price is not None else None,
        "unadjusted_fair_value": unadj_fv,
        "circular_debt_haircut_per_share": cd_haircut_ps,
        "fair_value": fv,
        "upside_pct": upside,
        "margin_of_safety": mos,
        "classification": base_run.classification,
        "valuation_data_warning": warn,
        "circular_debt_detail": cd_detail,
        "valuation_divergence_warning": div_warn,
        "divergence_details": div_details,
        "wacc": base_run.wacc,
        "cost_of_equity": base_run.cost_of_equity,
        "terminal_growth_rate": base_run.terminal_growth_rate,
        "data_quality_score": base_run.data_quality_score,
        "methodology_version": base_run.methodology_version,
        "params": params,
    }
