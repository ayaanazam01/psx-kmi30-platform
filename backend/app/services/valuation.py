"""
Phase 4: Audit-Grade PSX Multi-Model Equity Valuation Engine.

Upgrades:
1. Hard Data-Quality Gate: Only VERIFIED statements (or APPROVED manual verification
   with non-empty audit_notes) are allowed into any valuation or peer multiple pool.
   Automatically flags STALE_PERIOD_FALLBACK or returns INSUFFICIENT_VERIFIED_DATA
   (fair_value=None) when verified coverage is absent.
2. Pakistan ICAP Levy / Income Tax Split: Standardizes pre- and post-FY2024 tax
   burdens via Total Tax = |levy_final_tax| + |income_tax| over PBLT (clamped [0.05, 0.55],
   0.39 statutory fallback).
3. Unlevered FCFF + D&A Sanity Guard: NOPAT-based primary FCFF (immune to IAS 7 CFO/CFF
   finance-cost placement) + CFO cross-check; rejects DA >= 0.60*PPE or DA >= 0.50*Turnover.
4. Sector-Specific Routing & Circular-Debt Haircut:
   - COMMERCIAL_BANKS: Residual Income (55%), Justified P/B (30%), DDM (15%); disables FCFF & EV/EBITDA.
   - POWER / OMC / E_AND_P / GAS_UTILITIES: FCFF DCF (45%), Relative Multiples (35%), DDM (20%)
     plus DSO-benchmarked circular-debt receivables haircut (unadjusted vs adjusted fair value).
   - Industrial / Fertilizer / Cement / Auto / Pharma / Refinery / Textile: 50% / 35% / 15%.
   - TECH_AND_COMM: FCFF DCF (55%), Relative Multiples (45%), optional DDM if yield > 0.5%.
5. DDM & Winsorized Sector Median Multiples Guards + Composite Weight Re-Normalization & Divergence Warnings.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import random
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.app.core import settings
from backend.app.core import SessionLocal
from backend.app.core import Company, Sector
from backend.app.core import FinancialLineItem, FinancialStatement
from backend.app.core import FundamentalMetric
from backend.app.core import CorporateAction
from backend.app.core import ValuationRun
from backend.app.services.market_data import load_macro_rates
from backend.app.services.fundamentals import compute_company_ttm_snapshot

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 0. Cost of Capital (CAPM + CRP, Kd, WACC, Blume Beta Adjustment)
# ---------------------------------------------------------------------------

BANK_SECTOR_CODES = {"Commercial Banks", "COMMERCIAL_BANKS"}
CYCLICAL_SECTORS = {
    "CEMENT",
    "AUTO_ASSEMBLER",
    "AUTOMOBILE_ASSEMBLER",
    "REFINERY",
    "E_AND_P",
    "OMC",
    "FERTILIZER",
    "TEXTILE_COMPOSITE",
}


def blume_adjust_beta(raw_beta: float) -> float:
    """Blume (1975) mean-reversion adjustment: beta_adj = 0.67 * raw_beta + 0.33."""
    return 0.67 * raw_beta + 0.33


def compute_ke(risk_free: float, erp: float, beta_adj: float, crp: float) -> float:
    """CAPM + Country Risk Premium: Ke = Rf + beta_adj * ERP + CRP."""
    return risk_free + beta_adj * erp + crp


def compute_kd(
    finance_cost_pkr: Optional[float],
    avg_debt_pkr: Optional[float],
) -> Optional[float]:
    """Pre-tax cost of debt = finance_cost / avg_interest_bearing_debt."""
    if not finance_cost_pkr or not avg_debt_pkr or avg_debt_pkr <= 0:
        logger.debug("compute_kd: insufficient data (zero or missing debt/finance cost)")
        return None
    return finance_cost_pkr / avg_debt_pkr


def compute_wacc(
    ke: float,
    kd: Optional[float],
    equity_weight: float,
    debt_weight: float,
    tax_rate: float,
    sector_code: str = "",
    sovereign_floor: Optional[float] = None,
) -> Optional[float]:
    """WACC = ke * (E/V) + kd * (1 - t) * (D/V), optionally floored at sovereign benchmark; None for Banks."""
    if sector_code in BANK_SECTOR_CODES:
        return None
    if kd is None:
        raw_wacc = ke * equity_weight
    else:
        total_weight = equity_weight + debt_weight
        if abs(total_weight - 1.0) > 0.01 and total_weight > 0:
            equity_weight = equity_weight / total_weight
            debt_weight = debt_weight / total_weight
        raw_wacc = ke * equity_weight + kd * (1.0 - tax_rate) * debt_weight
    if sovereign_floor is not None:
        return max(raw_wacc, sovereign_floor)
    return raw_wacc


def default_wacc_from_settings(
    beta_adj: float = 1.0,
    tax_rate: float = 0.29,
    equity_weight: float = 0.60,
    debt_weight: float = 0.40,
    kd: Optional[float] = None,
    sector_code: str = "",
) -> Optional[float]:
    """Compute WACC using SBP settings defaults."""
    ke = compute_ke(
        risk_free=settings.SBP_RISK_FREE_RATE,
        erp=settings.EQUITY_RISK_PREMIUM,
        beta_adj=beta_adj,
        crp=settings.COUNTRY_RISK_PREMIUM,
    )
    return compute_wacc(
        ke=ke,
        kd=kd,
        equity_weight=equity_weight,
        debt_weight=debt_weight,
        tax_rate=tax_rate,
        sector_code=sector_code,
    )

from backend.app.core import ROOT_DIR as _ROOT_DIR
METHODOLOGY_VERSION = "v2.1.0"
MARKET_SUMMARY_PATH = _ROOT_DIR / "data/processed/market_summary.json"
VALUATION_SUMMARY_PATH = _ROOT_DIR / "data/processed/valuation_summary.json"

CIRCULAR_DEBT_DSO_NORM: Dict[str, float] = {
    "OMC": 60.0,
    "GAS_UTILITIES": 60.0,
    "POWER": 90.0,
    "E_AND_P": 90.0,
}
CIRCULAR_DEBT_SECTORS = set(CIRCULAR_DEBT_DSO_NORM.keys())
DEFAULT_CIRCULAR_DEBT_LAMBDA = 0.30
STATUTORY_TAX_FALLBACK = 0.39


def _load_market_summary() -> Dict[str, Any]:
    if not MARKET_SUMMARY_PATH.exists():
        return {}
    try:
        return json.loads(MARKET_SUMMARY_PATH.read_text(encoding="utf-8")).get("companies", {}) or {}
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# 1. Hard Data-Quality Gate
# ---------------------------------------------------------------------------

def _is_statement_verified(st: FinancialStatement) -> bool:
    if (st.validation_status or "").upper() == "VERIFIED":
        return True
    if (
        (st.manual_verification_status or "").upper() == "APPROVED"
        and st.audit_notes is not None
        and st.audit_notes.strip() != ""
    ):
        return True
    return False


def get_verified_company_history_with_meta(
    db: Session,
    company_id: int,
    market_cap_pkr: Optional[float] = None,
) -> Tuple[Optional[str], Dict[int, Dict[str, float]], Dict[str, Any]]:
    """
    Hard Data-Quality Gate: load ONLY VERIFIED (or APPROVED + audited) statements
    that pass the Statement Scale-Sanity Gate (no 1.0x vs 1000x under-scaled rows).
    Never feeds REVIEW_REQUIRED or REJECTED statements into valuation.
    Returns (preferred_basis, {fiscal_year: {concept: normalized_value_pkr}}, gate_meta).
    """
    all_stmts = (
        db.query(FinancialStatement)
        .filter(
            FinancialStatement.company_id == company_id,
            FinancialStatement.period_type.in_(("FY", "ANNUAL")),
        )
        .order_by(FinancialStatement.fiscal_year.asc())
        .all()
    )
    ann_source_stmts = [
        st for st in all_stmts
        if "_quarterly_" not in (st.source_file_name or "").lower()
    ]
    all_max_fy = max((st.fiscal_year for st in (ann_source_stmts or all_stmts)), default=None)

    verified_stmts = [st for st in all_stmts if _is_statement_verified(st)]
    blocked_count = len(all_stmts) - len(verified_stmts)
    scale_anomaly_blocked: List[Dict[str, Any]] = []

    by_basis: Dict[str, Dict[int, Dict[str, float]]] = {}
    stmt_types_by_basis_yr: Dict[str, Dict[int, set[str]]] = {}
    ref_scale_by_basis_yr: Dict[Tuple[str, int], float] = {}
    pending_cf: List[Tuple[FinancialStatement, List[FinancialLineItem]]] = []

    ver_stmt_ids = [st.id for st in verified_stmts]
    ver_items_by_stmt: Dict[int, List[FinancialLineItem]] = {}
    if ver_stmt_ids:
        for li in db.query(FinancialLineItem).filter(FinancialLineItem.statement_id.in_(ver_stmt_ids)).all():
            ver_items_by_stmt.setdefault(li.statement_id, []).append(li)

    for st in verified_stmts:
        items = ver_items_by_stmt.get(st.id, [])
        if st.statement_type == "CF":
            pending_cf.append((st, items))
            continue

        anchor = max(
            (
                abs(float(li.normalized_value_pkr))
                for li in items
                if li.concept_code in ("total_assets", "turnover_net", "total_bank_income", "total_equity", "total_liabilities")
            ),
            default=0.0,
        )
        if (
            market_cap_pkr is not None
            and market_cap_pkr > 0
            and anchor > 0
            and (anchor < 0.005 * market_cap_pkr or anchor > 500.0 * market_cap_pkr)
        ):
            blocked_count += 1
            scale_anomaly_blocked.append({
                "fiscal_year": st.fiscal_year,
                "basis": st.basis,
                "statement_type": st.statement_type,
                "reporting_scale": st.reporting_scale,
                "anchor_pkr": anchor,
                "source_file": st.source_file_name,
                "reason": "STATEMENT_SCALE_ANOMALY",
            })
            continue

        ymap = by_basis.setdefault(st.basis, {}).setdefault(st.fiscal_year, {})
        stmt_types_by_basis_yr.setdefault(st.basis, {}).setdefault(st.fiscal_year, set()).add(st.statement_type)
        ref_scale_by_basis_yr[(st.basis, st.fiscal_year)] = float(st.reporting_scale or 1000.0)
        for li in items:
            if li.concept_code not in ymap or not li.is_comparative:
                ymap[li.concept_code] = float(li.normalized_value_pkr)

    for st, items in pending_cf:
        ref_sc = ref_scale_by_basis_yr.get((st.basis, st.fiscal_year))
        cf_sc = float(st.reporting_scale or 1000.0)
        cf_anchor = max(
            (
                abs(float(li.normalized_value_pkr))
                for li in items
                if li.concept_code in ("net_cash_cfo", "cash_ending", "cash_beginning", "capex")
            ),
            default=0.0,
        )
        scale_clash = ref_sc is not None and abs(cf_sc - ref_sc) > 1e-3
        mcap_too_small = (
            market_cap_pkr is not None
            and market_cap_pkr > 0
            and cf_anchor > 0
            and cf_anchor < 0.0005 * market_cap_pkr
            and cf_sc <= 1.0
        )
        if scale_clash or mcap_too_small:
            blocked_count += 1
            scale_anomaly_blocked.append({
                "fiscal_year": st.fiscal_year,
                "basis": st.basis,
                "statement_type": "CF",
                "reporting_scale": st.reporting_scale,
                "ref_bs_pl_scale": ref_sc,
                "anchor_pkr": cf_anchor,
                "source_file": st.source_file_name,
                "reason": "CF_SCALE_ANOMALY",
            })
            continue

        ymap = by_basis.setdefault(st.basis, {}).setdefault(st.fiscal_year, {})
        stmt_types_by_basis_yr.setdefault(st.basis, {}).setdefault(st.fiscal_year, set()).add("CF")
        for li in items:
            if li.concept_code not in ymap or not li.is_comparative:
                ymap[li.concept_code] = float(li.normalized_value_pkr)

    for basis_map in by_basis.values():
        for ymap in basis_map.values():
            if (
                "total_equity" not in ymap
                and "total_assets" in ymap
                and "total_liabilities" in ymap
                and ymap["total_assets"] > ymap["total_liabilities"]
            ):
                ymap["total_equity"] = ymap["total_assets"] - ymap["total_liabilities"]

    if not by_basis:
        return None, {}, {
            "status": "INSUFFICIENT_VERIFIED_DATA",
            "valuation_data_warning": "INSUFFICIENT_VERIFIED_DATA",
            "latest_verified_fy": None,
            "all_max_fy": all_max_fy,
            "verified_statement_count": 0,
            "blocked_statement_count": blocked_count,
            "scale_anomaly_blocked": scale_anomaly_blocked,
        }

    # Select basis whose latest complete (BS + PL) VERIFIED fiscal year is highest;
    # per IFRS equity valuation standards, prefer CONSOLIDATED once it covers >= 3 complete years up to latest FY.
    basis_scores: List[Tuple[int, int, int, int, str]] = []
    for bas, yr_types in stmt_types_by_basis_yr.items():
        complete_yrs = [
            y for y, sts in yr_types.items()
            if "BS" in sts and "PL" in sts
        ]
        if complete_yrs:
            is_auth_cons = 1 if (bas == "CONSOLIDATED" and len(complete_yrs) >= 3) else 0
            basis_scores.append((max(complete_yrs), is_auth_cons, len(complete_yrs), 1 if bas == "CONSOLIDATED" else 0, bas))

    if not basis_scores:
        return None, {}, {
            "status": "INSUFFICIENT_VERIFIED_DATA",
            "valuation_data_warning": "INSUFFICIENT_VERIFIED_DATA",
            "latest_verified_fy": None,
            "all_max_fy": all_max_fy,
            "verified_statement_count": len(verified_stmts) - len(scale_anomaly_blocked),
            "blocked_statement_count": blocked_count,
            "scale_anomaly_blocked": scale_anomaly_blocked,
        }

    basis_scores.sort(reverse=True)
    preferred_basis = basis_scores[0][4]
    latest_verified_fy = basis_scores[0][0]
    hist = by_basis[preferred_basis]

    stale_warning = (
        "STALE_PERIOD_FALLBACK"
        if (all_max_fy is not None and latest_verified_fy < all_max_fy)
        else None
    )

    return preferred_basis, hist, {
        "status": "OK",
        "valuation_data_warning": stale_warning,
        "latest_verified_fy": latest_verified_fy,
        "all_max_fy": all_max_fy,
        "verified_statement_count": len(verified_stmts) - len(scale_anomaly_blocked),
        "blocked_statement_count": blocked_count,
        "scale_anomaly_blocked": scale_anomaly_blocked,
        "verified_statement_types_latest": sorted(stmt_types_by_basis_yr[preferred_basis].get(latest_verified_fy, set())),
    }


def _get_company_history(db: Session, company_id: int, market_cap_pkr: Optional[float] = None) -> Tuple[Optional[str], Dict[int, Dict[str, float]]]:
    """Backward-compatible wrapper enforcing the strict VERIFIED-only + scale-sanity gate."""
    basis, hist, _ = get_verified_company_history_with_meta(db, company_id, market_cap_pkr=market_cap_pkr)
    return basis, hist


# ---------------------------------------------------------------------------
# 2. ICAP Levy / Tax Split, D&A Sanity Guard & Unlevered FCFF
# ---------------------------------------------------------------------------

def compute_effective_tax_rate(facts: Dict[str, float]) -> Tuple[float, str, Dict[str, Any]]:
    """
    Standardize pre- and post-FY2024 PSX tax burdens under ICAP Levy / IAS 12 split:
      Total Tax = |levy_final_tax| + |income_tax|
      PBLT = profit_before_levy_and_tax (fallback profit_before_tax [+ |levy| if omitted])
      t_eff = clamp(Total Tax / PBLT, 0.05, 0.55), else 0.39 STATUTORY_FALLBACK.
    """
    levy = facts.get("levy_final_tax")
    inc_tax = facts.get("income_tax") if facts.get("income_tax") is not None else facts.get("taxation")
    total_tax = abs(levy or 0.0) + abs(inc_tax or 0.0)

    pblt = facts.get("profit_before_levy_and_tax")
    if pblt is None:
        pbt = facts.get("profit_before_tax")
        if pbt is not None and levy is not None and abs(levy) > 0:
            pblt = pbt + abs(levy)
        else:
            pblt = pbt

    meta = {
        "pblt_pkr": pblt,
        "total_tax_pkr": total_tax,
        "levy_final_tax_pkr": levy,
        "income_tax_pkr": inc_tax,
    }
    if pblt is not None and pblt > 0 and (levy is not None or inc_tax is not None):
        t_eff = min(0.55, max(0.05, total_tax / pblt))
        return round(t_eff, 6), "VERIFIED_ICAP_EFFECTIVE", meta
    return STATUTORY_TAX_FALLBACK, "STATUTORY_FALLBACK", meta


def compute_normalized_effective_tax_rate(
    hist: Dict[int, Dict[str, float]],
    latest_yr: Optional[int],
    latest_facts: Dict[str, float],
) -> Tuple[float, str, Dict[str, Any]]:
    """
    Compute perpetual valuation effective tax rate with multi-year one-off credit guard:
    - Uses single-year ICAP effective tax rate when consistent with recent 3-5 year history
      (preserving structural tax exemptions such as IPPs / IT export final-tax regimes).
    - If latest single-year effective tax drops sharply (< 15%) due to a one-off prior-year
      tax credit/reversal while the trailing 3-5 year verified median is >= 25%, normalizes
      to the multi-year median so perpetual NOPAT is not distorted.
    """
    t_latest, src_latest, meta = compute_effective_tax_rate(latest_facts)
    meta = dict(meta)
    meta["latest_year_effective_tax_rate"] = t_latest
    meta["normalized_from_multiyear_median"] = False

    if not hist or latest_yr is None or src_latest != "VERIFIED_ICAP_EFFECTIVE":
        return t_latest, src_latest, meta

    prior_rates: List[float] = []
    for yr in sorted(hist.keys()):
        if latest_yr - 4 <= yr < latest_yr:
            r_y, s_y, _ = compute_effective_tax_rate(hist[yr])
            if s_y == "VERIFIED_ICAP_EFFECTIVE":
                prior_rates.append(r_y)

    if len(prior_rates) >= 2:
        med_prior = statistics.median(prior_rates)
        meta["trailing_prior_tax_median"] = round(med_prior, 6)
        if t_latest < 0.15 and med_prior >= 0.25:
            norm_t = round(min(0.55, max(0.05, med_prior)), 6)
            meta["normalized_from_multiyear_median"] = True
            return norm_t, "VERIFIED_ICAP_EFFECTIVE", meta

    return t_latest, src_latest, meta


def _derive_debt(facts: Dict[str, float]) -> float:
    return sum(
        abs(facts.get(k, 0.0))
        for k in ("long_term_borrowings", "short_term_borrowings", "current_portion_lt_debt", "lease_liabilities")
    )


def _derive_ebit(facts: Dict[str, float]) -> Optional[float]:
    if "operating_profit_ebit" in facts and facts["operating_profit_ebit"] is not None:
        return float(facts["operating_profit_ebit"])
    pblt = facts.get("profit_before_levy_and_tax")
    if pblt is None:
        pbt = facts.get("profit_before_tax")
        levy = facts.get("levy_final_tax")
        if pbt is not None and levy is not None and abs(levy) > 0:
            pblt = pbt + abs(levy)
        else:
            pblt = pbt
    if pblt is not None:
        return float(pblt) + abs(facts.get("finance_cost", 0.0))
    return None


def check_da_sanity(facts: Dict[str, float]) -> Tuple[bool, Optional[str]]:
    """Guard against D&A scale corruptions: require D&A < 0.60*PPE and D&A < 0.50*Turnover."""
    da = abs(facts.get("depreciation_amortisation") or 0.0)
    if da <= 0:
        return True, None
    ppe = abs(facts.get("ppe") or 0.0)
    turnover = abs(facts.get("turnover_net") or 0.0)
    if (ppe > 0 and da >= 0.60 * ppe) or (turnover > 0 and da >= 0.50 * turnover):
        return False, "DA_SCALE_ANOMALY"
    return True, None


def _compute_operating_nwc(facts: Dict[str, float]) -> Optional[float]:
    ca = facts.get("current_assets")
    cl = facts.get("current_liabilities")
    if ca is None or cl is None:
        return None
    cash_st = abs(facts.get("cash_and_equivalents", 0.0)) + abs(facts.get("short_term_investments", 0.0))
    st_debt = abs(facts.get("short_term_borrowings", 0.0)) + abs(facts.get("current_portion_lt_debt", 0.0))
    return (ca - cash_st) - (cl - st_debt)


def compute_unlevered_fcff(
    facts: Dict[str, float],
    prev_facts: Optional[Dict[str, float]],
    eff_tax: float,
    finance_cost_in_cfo: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Primary: NOPAT-based FCFF = EBIT*(1 - t_eff) + D&A - CapEx - Delta_NWC
    Secondary Cross-Check: CFO-based FCFF = CFO + Finance_Cost_Paid*(1 - t_eff) - CapEx
      (adds back after-tax finance cost paid ONLY if finance cost paid is inside CFO).
    """
    da_ok, da_reason = check_da_sanity(facts)
    if not da_ok:
        return {
            "status": "INVALID",
            "reason": da_reason,
            "da_scale_anomaly": True,
            "fcff_pkr": None,
            "fcff_nopat_pkr": None,
            "fcff_cfo_pkr": None,
        }

    ebit = _derive_ebit(facts)
    da = abs(facts.get("depreciation_amortisation") or 0.0)

    if facts.get("capex") is not None:
        capex = abs(facts["capex"])
        capex_source = "STATEMENT_CAPEX"
    elif prev_facts and facts.get("ppe") and prev_facts.get("ppe"):
        capex = max(0.0, (abs(facts["ppe"]) - abs(prev_facts["ppe"])) + da)
        capex_source = "PPE_ROLLFORWARD_PROXY"
    else:
        capex = 0.0
        capex_source = "ZERO_FALLBACK"

    nwc_cur = _compute_operating_nwc(facts)
    nwc_prev = _compute_operating_nwc(prev_facts) if prev_facts else None
    delta_nwc = (nwc_cur - nwc_prev) if (nwc_cur is not None and nwc_prev is not None) else 0.0

    fcff_nopat = (ebit * (1.0 - eff_tax) + da - capex - delta_nwc) if (ebit is not None) else None

    cfo = facts.get("net_cash_cfo")
    fin_paid = abs(facts.get("finance_cost_paid") or 0.0)
    if finance_cost_in_cfo is None:
        cash_gen = facts.get("cash_generated_from_operations")
        taxes_paid = abs(facts.get("taxes_paid") or 0.0)
        if cash_gen is not None and cfo is not None and fin_paid > 0:
            err_with_fin = abs((cash_gen - fin_paid - taxes_paid) - cfo)
            err_without_fin = abs((cash_gen - taxes_paid) - cfo)
            finance_cost_in_cfo = err_with_fin <= err_without_fin
        else:
            finance_cost_in_cfo = True

    fcff_cfo = None
    if cfo is not None:
        add_back = (fin_paid * (1.0 - eff_tax)) if finance_cost_in_cfo else 0.0
        fcff_cfo = cfo + add_back - capex

    # Guard against balance-sheet Delta_NWC reclassification distortions on high-growth cash generators:
    # Only engage when audited Cash Flow Statement fcff_cfo is strictly positive and Delta_NWC alone
    # depresses fcff_nopat below 40% of verified fcff_cfo (never fabricates cash flow for cash-burners).
    fcff_source = "NOPAT_FCFF"
    if (
        fcff_nopat is not None
        and fcff_cfo is not None
        and fcff_cfo > 0
        and delta_nwc > 0
        and ebit is not None
        and ebit > 0
        and fcff_nopat < 0.40 * fcff_cfo
    ):
        pre_nwc_fcff = ebit * (1.0 - eff_tax) + da - capex
        primary_fcff = min(fcff_cfo, pre_nwc_fcff) if pre_nwc_fcff > 0 else fcff_cfo
        fcff_source = "CFO_VERIFIED_NWC_GUARD"
    else:
        primary_fcff = fcff_nopat if fcff_nopat is not None else fcff_cfo
    return {
        "status": "VALID" if primary_fcff is not None else "INVALID",
        "reason": None if primary_fcff is not None else "MISSING_FCFF_INPUTS",
        "da_scale_anomaly": False,
        "fcff_source": fcff_source,
        "fcff_pkr": primary_fcff,
        "fcff_nopat_pkr": fcff_nopat,
        "fcff_cfo_pkr": fcff_cfo,
        "ebit_pkr": ebit,
        "da_pkr": da,
        "capex_pkr": capex,
        "capex_source": capex_source,
        "delta_nwc_pkr": delta_nwc,
        "finance_cost_in_cfo": finance_cost_in_cfo,
    }


def _derive_fcf(facts: Dict[str, float], prev_facts: Optional[Dict[str, float]] = None, eff_tax: float = 0.39) -> Optional[float]:
    res = compute_unlevered_fcff(facts, prev_facts, eff_tax)
    return res["fcff_pkr"]


# ---------------------------------------------------------------------------
# 3. Circular Debt Haircut & Intrinsic Valuation Models
# ---------------------------------------------------------------------------

def compute_circular_debt_haircut(
    trade_debts_pkr: float,
    turnover_pkr: Optional[float],
    sector_code: str,
    haircut_lambda: float = DEFAULT_CIRCULAR_DEBT_LAMBDA,
    shares_outstanding: float = 1.0,
) -> Dict[str, Any]:
    """
    DSO-excess circular-debt receivables haircut for POWER / OMC / GAS_UTILITIES / E_AND_P:
      DSO = (Trade Debts / Turnover) * 365
      Excess Receivables = max(0, Trade Debts - Turnover * (DSO_norm / 365))
      Haircut PKR = lambda * Excess Receivables
    """
    if sector_code not in CIRCULAR_DEBT_DSO_NORM or haircut_lambda <= 0 or trade_debts_pkr <= 0:
        return {
            "applicable": False,
            "dso": None,
            "dso_norm": CIRCULAR_DEBT_DSO_NORM.get(sector_code),
            "excess_receivables_pkr": 0.0,
            "haircut_lambda": haircut_lambda,
            "haircut_pkr": 0.0,
            "haircut_per_share": 0.0,
        }

    dso_norm = CIRCULAR_DEBT_DSO_NORM[sector_code]
    if turnover_pkr and turnover_pkr > 0:
        dso = (trade_debts_pkr / turnover_pkr) * 365.0
        excess_rec = max(0.0, trade_debts_pkr - turnover_pkr * (dso_norm / 365.0))
    else:
        dso = None
        excess_rec = trade_debts_pkr

    haircut_pkr = max(0.0, haircut_lambda * excess_rec)
    per_share = (haircut_pkr / shares_outstanding) if shares_outstanding > 0 else 0.0
    return {
        "applicable": True,
        "dso": round(dso, 2) if dso is not None else None,
        "dso_norm": dso_norm,
        "excess_receivables_pkr": round(excess_rec, 2),
        "haircut_lambda": round(haircut_lambda, 4),
        "haircut_pkr": round(haircut_pkr, 2),
        "haircut_per_share": round(per_share, 2),
    }


def compute_cyclical_cycle_anchors(
    hist: Dict[int, Dict[str, float]],
    current_facts: Dict[str, float],
    ttm_facts: Optional[Dict[str, float]] = None,
    eff_tax: float = STATUTORY_TAX_FALLBACK,
) -> Optional[Dict[str, Any]]:
    """
    Compute 5-to-8-year through-the-cycle median EBIT margin, CapEx/Revenue, and D&A/Revenue
    across VERIFIED annual statements to eliminate boom/trough DCF extrapolation.
    """
    sorted_yrs = sorted(hist.keys())[-8:]
    ebit_margins: List[float] = []
    capex_ratios: List[float] = []
    da_ratios: List[float] = []
    years_used: List[int] = []

    for y in sorted_yrs:
        yf = hist[y]
        rev = float(yf.get("turnover_net") or 0.0)
        ebit = _derive_ebit(yf)
        if rev <= 0 or ebit is None:
            continue
        em = max(-0.50, min(0.80, ebit / rev))
        ebit_margins.append(em)
        years_used.append(y)
        if yf.get("capex") is not None:
            capex_ratios.append(max(0.0, min(0.50, abs(float(yf["capex"])) / rev)))
        if yf.get("depreciation_amortisation") is not None:
            da_ratios.append(max(0.0, min(0.30, abs(float(yf["depreciation_amortisation"])) / rev)))

    if len(ebit_margins) < 3:
        return None

    med_margin = statistics.median(ebit_margins)
    med_capex = statistics.median(capex_ratios) if capex_ratios else 0.03

    cur_src = (
        ttm_facts
        if (ttm_facts and (ttm_facts.get("turnover_net") or 0.0) > 0 and _derive_ebit(ttm_facts) is not None)
        else current_facts
    )
    cur_rev = float(cur_src.get("turnover_net") or 0.0)
    cur_ebit = _derive_ebit(cur_src)
    cur_margin = max(-0.50, min(0.80, cur_ebit / cur_rev)) if (cur_rev > 0 and cur_ebit is not None) else med_margin
    cur_capex = (
        max(0.0, min(0.50, abs(float(cur_src["capex"])) / cur_rev))
        if (cur_rev > 0 and cur_src.get("capex") is not None)
        else med_capex
    )
    if da_ratios:
        med_da = statistics.median(da_ratios)
    elif cur_rev > 0 and abs(float(cur_src.get("depreciation_amortisation") or 0.0)) > 0:
        med_da = max(0.0, min(0.30, abs(float(cur_src["depreciation_amortisation"])) / cur_rev))
    elif cur_rev > 0 and abs(float(cur_src.get("ppe") or 0.0)) > 0:
        # Realistic ~7% annual depreciation on net PPE instead of an arbitrary 3% of pass-through OMC revenue
        med_da = max(0.0005, min(0.03, (0.07 * abs(float(cur_src["ppe"]))) / cur_rev))
    else:
        med_da = med_capex

    return {
        "years_count": len(ebit_margins),
        "years_used": years_used,
        "base_revenue_pkr": cur_rev,
        "current_ebit_margin": round(cur_margin, 6),
        "median_ebit_margin": round(med_margin, 6),
        "current_capex_ratio": round(cur_capex, 6),
        "median_capex_ratio": round(med_capex, 6),
        "median_da_ratio": round(med_da, 6),
        "eff_tax": eff_tax,
    }


def compute_fcff_dcf(
    base_fcff: float,
    stage1_growth: float,
    terminal_growth: float,
    wacc: float,
    cash_pkr: float,
    total_debt_pkr: float,
    minority_interest_pkr: float,
    trade_debts_pkr: float,
    circular_debt_haircut: float,
    shares_outstanding: float,
    turnover_pkr: Optional[float] = None,
    sector_code: str = "",
    cyclical_anchors: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """5-year Stage-1 linear fade (with optional cyclical margin/CapEx normalization) to Terminal Value FCFF DCF."""
    if base_fcff is None or base_fcff <= 0 or shares_outstanding <= 0 or wacc is None or wacc <= 0:
        return {
            "status": "INVALID",
            "reason": "NON_POSITIVE_FCFF_OR_INVALID_WACC",
            "intrinsic_value_pkr": None,
            "unadjusted_fair_value": None,
            "circular_debt_haircut_per_share": 0.0,
            "adjusted_fair_value": None,
            "circular_debt_haircut_pkr": 0.0,
        }

    # Explicit check requested by Section 2.3 before capping terminal growth
    if wacc <= terminal_growth and terminal_growth <= min(0.06, settings.MAX_TERMINAL_GROWTH):
        return {
            "status": "INVALID",
            "reason": "WACC_LE_TERMINAL_GROWTH",
            "intrinsic_value_pkr": None,
            "unadjusted_fair_value": None,
            "circular_debt_haircut_per_share": 0.0,
            "adjusted_fair_value": None,
            "circular_debt_haircut_pkr": 0.0,
        }

    if wacc <= 0.03:
        return {
            "status": "INVALID",
            "reason": "WACC_TOO_LOW_FOR_TERMINAL_SPREAD",
            "intrinsic_value_pkr": None,
            "unadjusted_fair_value": None,
            "circular_debt_haircut_per_share": 0.0,
            "adjusted_fair_value": None,
            "circular_debt_haircut_pkr": 0.0,
        }

    max_tg = min(0.06, settings.MAX_TERMINAL_GROWTH, wacc - 0.03)
    tg = min(terminal_growth, max_tg)

    use_cyclical = bool(
        sector_code in CYCLICAL_SECTORS
        and cyclical_anchors
        and cyclical_anchors.get("years_count", 0) >= 3
        and (cyclical_anchors.get("base_revenue_pkr") or 0.0) > 0
    )

    pv_stage1 = 0.0
    fcff_t = base_fcff
    projected = []
    if use_cyclical:
        assert cyclical_anchors is not None
        rev_t = float(cyclical_anchors["base_revenue_pkr"])
        m0 = float(cyclical_anchors["current_ebit_margin"])
        m_med = float(cyclical_anchors["median_ebit_margin"])
        c0 = float(cyclical_anchors["current_capex_ratio"])
        c_med = float(cyclical_anchors["median_capex_ratio"])
        d_med = float(cyclical_anchors["median_da_ratio"])
        t_eff_c = float(cyclical_anchors.get("eff_tax", STATUTORY_TAX_FALLBACK))
        for t in range(1, 6):
            g_t = stage1_growth + (tg - stage1_growth) * ((t - 1) / 4.0)
            rev_t = rev_t * (1.0 + g_t)
            m_t = m0 + (m_med - m0) * (t / 5.0)
            c_t = c0 + (c_med - c0) * (t / 5.0)
            fcff_t = rev_t * (m_t * (1.0 - t_eff_c) + d_med - c_t)
            df = (1.0 + wacc) ** t
            pv = fcff_t / df
            pv_stage1 += pv
            projected.append({
                "year": t,
                "growth": round(g_t, 4),
                "ebit_margin": round(m_t, 4),
                "capex_ratio": round(c_t, 4),
                "fcff_pkr": round(fcff_t, 2),
                "pv_pkr": round(pv, 2),
            })
    else:
        for t in range(1, 6):
            g_t = stage1_growth + (tg - stage1_growth) * ((t - 1) / 4.0)
            fcff_t = fcff_t * (1.0 + g_t)
            df = (1.0 + wacc) ** t
            pv = fcff_t / df
            pv_stage1 += pv
            projected.append({"year": t, "growth": round(g_t, 4), "fcff_pkr": round(fcff_t, 2), "pv_pkr": round(pv, 2)})

    if use_cyclical:
        assert cyclical_anchors is not None
        m_med = float(cyclical_anchors["median_ebit_margin"])
        c_med = float(cyclical_anchors["median_capex_ratio"])
        d_med = float(cyclical_anchors["median_da_ratio"])
        t_eff_c = float(cyclical_anchors.get("eff_tax", STATUTORY_TAX_FALLBACK))
        # Sustaining Terminal Value Invariant: a perpetual going concern cannot have negative steady-state
        # operating margin (m_med <= 0) nor rely on D&A permanently exceeding CapEx (PPE liquidation).
        c_term = max(c_med, d_med)
        fcff_term_base = rev_t * (m_med * (1.0 - t_eff_c) + d_med - c_term)
        if m_med <= 0 or fcff_term_base <= 0:
            return {
                "status": "INVALID",
                "reason": "NON_POSITIVE_TERMINAL_FCFF",
                "intrinsic_value_pkr": None,
                "unadjusted_fair_value": None,
                "circular_debt_haircut_per_share": 0.0,
                "adjusted_fair_value": None,
                "circular_debt_haircut_pkr": 0.0,
                "cyclical_normalization": cyclical_anchors,
            }
        tv = (fcff_term_base * (1.0 + tg)) / (wacc - tg)
    else:
        if fcff_t <= 0:
            return {
                "status": "INVALID",
                "reason": "NON_POSITIVE_TERMINAL_FCFF",
                "intrinsic_value_pkr": None,
                "unadjusted_fair_value": None,
                "circular_debt_haircut_per_share": 0.0,
                "adjusted_fair_value": None,
                "circular_debt_haircut_pkr": 0.0,
                "cyclical_normalization": None,
            }
        tv = (fcff_t * (1.0 + tg)) / (wacc - tg)
    pv_tv = tv / ((1.0 + wacc) ** 5)
    ev = pv_stage1 + pv_tv

    if ev <= 0:
        return {
            "status": "INVALID",
            "reason": "NON_POSITIVE_ENTERPRISE_VALUE",
            "intrinsic_value_pkr": None,
            "enterprise_value_pkr": round(ev, 2),
            "unadjusted_fair_value": None,
            "circular_debt_haircut_per_share": 0.0,
            "adjusted_fair_value": None,
            "circular_debt_haircut_pkr": 0.0,
        }

    if sector_code in CIRCULAR_DEBT_DSO_NORM and turnover_pkr is not None and turnover_pkr > 0:
        cd_info = compute_circular_debt_haircut(
            trade_debts_pkr=trade_debts_pkr,
            turnover_pkr=turnover_pkr,
            sector_code=sector_code,
            haircut_lambda=circular_debt_haircut,
            shares_outstanding=shares_outstanding,
        )
        haircut_pkr = cd_info["haircut_pkr"]
        haircut_per_share = cd_info["haircut_per_share"]
    else:
        haircut_pkr = max(0.0, trade_debts_pkr * circular_debt_haircut)
        haircut_per_share = haircut_pkr / shares_outstanding
        cd_info = {
            "applicable": haircut_pkr > 0,
            "dso": None,
            "dso_norm": None,
            "excess_receivables_pkr": trade_debts_pkr if haircut_pkr > 0 else 0.0,
            "haircut_lambda": circular_debt_haircut,
        }

    unadj_eq_val = ev + cash_pkr - total_debt_pkr - max(0.0, minority_interest_pkr)
    adj_eq_val = unadj_eq_val - haircut_pkr
    unadj_per_share = unadj_eq_val / shares_outstanding
    adj_per_share = adj_eq_val / shares_outstanding

    if adj_per_share <= 0:
        return {
            "status": "INVALID",
            "reason": "NON_POSITIVE_EQUITY_VALUE",
            "intrinsic_value_pkr": None,
            "unadjusted_fair_value": round(unadj_per_share, 2),
            "circular_debt_haircut_per_share": round(haircut_per_share, 2),
            "adjusted_fair_value": None,
            "enterprise_value_pkr": round(ev, 2),
            "pv_stage1_pkr": round(pv_stage1, 2),
            "pv_terminal_value_pkr": round(pv_tv, 2),
            "terminal_value_pct_of_ev": round(pv_tv / ev, 4),
            "circular_debt_haircut_pkr": round(haircut_pkr, 2),
            "circular_debt_detail": cd_info,
            "equity_value_pkr": round(adj_eq_val, 2),
            "wacc_used": round(wacc, 5),
            "terminal_growth_used": round(tg, 5),
            "cyclical_normalization": cyclical_anchors if use_cyclical else None,
            "projections": projected,
        }

    return {
        "status": "VALID",
        "reason": None,
        "intrinsic_value_pkr": round(adj_per_share, 2),
        "unadjusted_fair_value": round(unadj_per_share, 2),
        "circular_debt_haircut_per_share": round(haircut_per_share, 2),
        "adjusted_fair_value": round(adj_per_share, 2),
        "enterprise_value_pkr": round(ev, 2),
        "pv_stage1_pkr": round(pv_stage1, 2),
        "pv_terminal_value_pkr": round(pv_tv, 2),
        "terminal_value_pct_of_ev": round(pv_tv / ev, 4),
        "circular_debt_haircut_pkr": round(haircut_pkr, 2),
        "circular_debt_detail": cd_info,
        "equity_value_pkr": round(adj_eq_val, 2),
        "wacc_used": round(wacc, 5),
        "terminal_growth_used": round(tg, 5),
        "cyclical_normalization": cyclical_anchors if use_cyclical else None,
        "projections": projected,
    }


def compute_dcf_sensitivity_grid(
    base_fcff: float,
    stage1_growth: float,
    base_wacc: float,
    base_tg: float,
    cash_pkr: float,
    total_debt_pkr: float,
    minority_interest_pkr: float,
    trade_debts_pkr: float,
    circular_debt_haircut: float,
    shares_outstanding: float,
    turnover_pkr: Optional[float] = None,
    sector_code: str = "",
    cyclical_anchors: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    wacc_steps = [round(max(0.08, base_wacc + d), 4) for d in (-0.02, -0.01, 0.0, 0.01, 0.02)]
    tg_steps = [0.015, 0.020, 0.025, 0.030, min(0.035, settings.MAX_TERMINAL_GROWTH)]
    matrix: List[List[Optional[float]]] = []
    for w in wacc_steps:
        row_vals: List[Optional[float]] = []
        for g in tg_steps:
            res = compute_fcff_dcf(
                base_fcff=base_fcff,
                stage1_growth=stage1_growth,
                terminal_growth=g,
                wacc=w,
                cash_pkr=cash_pkr,
                total_debt_pkr=total_debt_pkr,
                minority_interest_pkr=minority_interest_pkr,
                trade_debts_pkr=trade_debts_pkr,
                circular_debt_haircut=circular_debt_haircut,
                shares_outstanding=shares_outstanding,
                turnover_pkr=turnover_pkr,
                sector_code=sector_code,
                cyclical_anchors=cyclical_anchors,
            )
            row_vals.append(res["intrinsic_value_pkr"])
        matrix.append(row_vals)
    return {
        "row_label": "WACC",
        "col_label": "Terminal Growth",
        "wacc_values": wacc_steps,
        "terminal_growth_values": tg_steps,
        "matrix_pkr": matrix,
    }


def compute_two_stage_ddm(
    base_dps: float,
    stage1_growth: float,
    terminal_growth: float,
    ke: float,
    g_div_cap: float = 0.08,
) -> Dict[str, Any]:
    if base_dps is None or base_dps <= 0:
        return {"status": "INVALID", "reason": "NON_MEANINGFUL_DIVIDEND", "intrinsic_value_pkr": None}

    g1 = min(max(0.0, stage1_growth), g_div_cap)
    tg = min(terminal_growth, min(0.06, settings.MAX_TERMINAL_GROWTH))
    if ke <= tg or ke <= g1:
        return {"status": "INVALID", "reason": "KE_LE_GROWTH", "intrinsic_value_pkr": None}

    pv_div = 0.0
    dps_t = base_dps
    for t in range(1, 6):
        g_t = g1 + (tg - g1) * ((t - 1) / 4.0)
        dps_t = dps_t * (1.0 + g_t)
        pv_div += dps_t / ((1.0 + ke) ** t)
    tv = (dps_t * (1.0 + tg)) / (ke - tg)
    pv_tv = tv / ((1.0 + ke) ** 5)
    iv = pv_div + pv_tv
    if iv <= 0:
        return {"status": "INVALID", "reason": "NON_POSITIVE_DDM", "intrinsic_value_pkr": None}
    return {
        "status": "VALID",
        "reason": None,
        "intrinsic_value_pkr": round(iv, 2),
        "pv_stage1_dps": round(pv_div, 2),
        "pv_terminal_pkr": round(pv_tv, 2),
        "ke_used": round(ke, 5),
        "stage1_growth_used": round(g1, 5),
        "terminal_growth_used": round(tg, 5),
    }


def compute_bank_residual_income(
    bvps: float,
    normalized_roe: float,
    ke: float,
    payout_ratio: float = 0.45,
    terminal_growth: float = 0.025,
    persistence_omega: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Bank Residual Income Model (Section 3.A):
      - 5-year linear ROE fade from normalized 3Y avg ROE toward ROE_term = min(ROE_avg, Ke + 0.04)
      - Book value roll-forward: B_t = B_{t-1} * (1 + ROE_t * (1 - Payout))
      - V_0 = B_0 + sum_{t=1..5} (ROE_t - Ke)*B_{t-1} / (1+Ke)^t + ((ROE_term - g)/(Ke - g) - 1)*B_5 / (1+Ke)^5
    """
    if bvps <= 0 or normalized_roe is None or normalized_roe <= 0 or ke <= terminal_growth or ke <= 0.03:
        return {
            "status": "INVALID",
            "reason": "INVALID_BANK_RIM_INPUTS",
            "intrinsic_value_pkr": None,
            "justified_pb": None,
        }

    roe_avg = normalized_roe
    roe_term = min(roe_avg, ke + 0.04)
    g = min(terminal_growth, min(0.06, settings.MAX_TERMINAL_GROWTH, ke - 0.03))
    payout = max(0.0, min(0.90, payout_ratio))

    b_t = bvps
    pv_ri = 0.0
    for t in range(1, 6):
        b_prev = b_t
        roe_t = roe_avg + (roe_term - roe_avg) * (t / 5.0)
        ri_t = (roe_t - ke) * b_prev
        pv_ri += ri_t / ((1.0 + ke) ** t)
        b_t = b_prev * (1.0 + roe_t * (1.0 - payout))

    tv_ri = (((roe_term - g) / (ke - g)) - 1.0) * b_t
    pv_term_ri = tv_ri / ((1.0 + ke) ** 5)
    iv = bvps + pv_ri + pv_term_ri
    if iv <= 0:
        return {
            "status": "INVALID",
            "reason": "NON_POSITIVE_RIM_VALUE",
            "intrinsic_value_pkr": None,
            "justified_pb": None,
        }

    return {
        "status": "VALID",
        "reason": None,
        "intrinsic_value_pkr": round(iv, 2),
        "bvps": round(bvps, 2),
        "normalized_roe": round(roe_avg, 4),
        "roe_terminal": round(roe_term, 4),
        "payout_ratio": round(payout, 4),
        "ke_used": round(ke, 5),
        "terminal_growth_used": round(g, 5),
        "justified_pb": round(iv / bvps, 3),
        "pv_residual_income": round(pv_ri + pv_term_ri, 2),
    }


def compute_justified_pb(
    bvps: float,
    roe_sustainable: float,
    ke: float,
    terminal_growth: float = 0.025,
) -> Dict[str, Any]:
    """Justified P/B Valuation Model: V_PB = B_0 * (ROE_sustainable - g) / (Ke - g)."""
    g = min(terminal_growth, min(0.06, settings.MAX_TERMINAL_GROWTH))
    if bvps <= 0 or roe_sustainable is None or ke <= g or roe_sustainable <= g:
        return {
            "status": "INVALID",
            "reason": "INVALID_JUSTIFIED_PB_INPUTS",
            "intrinsic_value_pkr": None,
            "justified_pb": None,
        }
    jpb = (roe_sustainable - g) / (ke - g)
    iv = bvps * jpb
    if iv <= 0:
        return {
            "status": "INVALID",
            "reason": "NON_POSITIVE_JUSTIFIED_PB",
            "intrinsic_value_pkr": None,
            "justified_pb": None,
        }
    return {
        "status": "VALID",
        "reason": None,
        "intrinsic_value_pkr": round(iv, 2),
        "justified_pb": round(jpb, 3),
        "bvps": round(bvps, 2),
        "roe_sustainable": round(roe_sustainable, 4),
        "ke_used": round(ke, 5),
        "terminal_growth_used": round(g, 5),
    }


def compute_bottom_up_beta(
    sector_unlevered_beta: float,
    debt_to_equity: float,
    tax_rate: float,
) -> float:
    """Hamada bottom-up relevered equity beta: beta_L = beta_U * (1 + (1 - t) * D/E)."""
    de_clamped = max(0.0, min(debt_to_equity, 4.0))
    t_clamped = max(0.0, min(tax_rate, 0.55))
    return round(sector_unlevered_beta * (1.0 + (1.0 - t_clamped) * de_clamped), 4)


def compute_epv(
    ebit_pkr: Optional[float],
    tax_rate: float,
    wacc: Optional[float],
    cash_pkr: float,
    total_debt_pkr: float,
    minority_interest_pkr: float,
    shares_outstanding: float,
) -> Dict[str, Any]:
    """Greenwald Earnings Power Value (no-growth floor): EPV = (NOPAT / WACC + Cash - Debt - NCI) / Shares."""
    if not ebit_pkr or ebit_pkr <= 0 or not wacc or wacc <= 0.04 or not shares_outstanding or shares_outstanding <= 0:
        return {"status": "INVALID", "reason": "NON_POSITIVE_EBIT_OR_WACC", "intrinsic_value_pkr": None}
    nopat = ebit_pkr * (1.0 - max(0.0, min(tax_rate, 0.55)))
    ev_epv = nopat / wacc
    eq_epv = ev_epv + max(0.0, cash_pkr) - max(0.0, total_debt_pkr) - max(0.0, minority_interest_pkr)
    if eq_epv <= 0:
        return {"status": "INVALID", "reason": "NEGATIVE_EPV_EQUITY", "intrinsic_value_pkr": None}
    return {
        "status": "VALID",
        "reason": None,
        "intrinsic_value_pkr": round(eq_epv / shares_outstanding, 2),
        "nopat_pkr": round(nopat, 2),
        "enterprise_epv_pkr": round(ev_epv, 2),
        "wacc_used": round(wacc, 5),
    }


def compute_reverse_dcf_implied_growth(
    market_price_pkr: float,
    base_fcff: Optional[float],
    wacc: Optional[float],
    terminal_growth: float,
    cash_pkr: float,
    total_debt_pkr: float,
    minority_interest_pkr: float,
    shares_outstanding: float,
) -> Optional[float]:
    """Solve via bisection for the 5-year FCF CAGR implied by the current market price."""
    if (
        not market_price_pkr or market_price_pkr <= 0
        or not base_fcff or base_fcff <= 0
        or not wacc or wacc <= terminal_growth + 0.01
        or not shares_outstanding or shares_outstanding <= 0
    ):
        return None
    tg = min(terminal_growth, settings.MAX_TERMINAL_GROWTH)

    def _iv_at(g: float) -> float:
        pv = 0.0
        cf = base_fcff
        for yr in range(1, 6):
            cf = cf * (1.0 + g)
            pv += cf / ((1.0 + wacc) ** yr)
        tv = (cf * (1.0 + tg)) / (wacc - tg)
        pv += tv / ((1.0 + wacc) ** 5)
        eq = pv + max(0.0, cash_pkr) - max(0.0, total_debt_pkr) - max(0.0, minority_interest_pkr)
        return eq / shares_outstanding

    lo, hi = -0.35, 0.75
    if _iv_at(lo) > market_price_pkr:
        return round(lo, 4)
    if _iv_at(hi) < market_price_pkr:
        return round(hi, 4)
    for _ in range(36):
        mid = (lo + hi) / 2.0
        if _iv_at(mid) < market_price_pkr:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2.0, 4)


def compute_monte_carlo_dcf(
    base_fcff: Optional[float],
    stage1_growth: float,
    base_wacc: Optional[float],
    base_tg: float,
    cash_pkr: float,
    total_debt_pkr: float,
    minority_interest_pkr: float,
    shares_outstanding: float,
    n_draws: int = 1000,
    seed: int = 42,
) -> Optional[Dict[str, Any]]:
    """Deterministic-seed Monte Carlo simulation over WACC, growth, and terminal growth."""
    if not base_fcff or base_fcff <= 0 or not base_wacc or base_wacc <= 0.06 or not shares_outstanding or shares_outstanding <= 0:
        return None
    rng = random.Random(seed)
    draws: List[float] = []
    for _ in range(n_draws):
        w = max(0.09, rng.gauss(base_wacc, 0.015))
        g1 = max(-0.12, min(0.25, rng.gauss(stage1_growth, 0.025)))
        tg = max(0.01, min(settings.MAX_TERMINAL_GROWTH, rng.gauss(base_tg, 0.005)))
        if w <= tg + 0.015:
            w = tg + 0.02
        pv = 0.0
        cf = base_fcff
        for yr in range(1, 6):
            cf = cf * (1.0 + g1)
            pv += cf / ((1.0 + w) ** yr)
        tv = (cf * (1.0 + tg)) / (w - tg)
        pv += tv / ((1.0 + w) ** 5)
        eq = pv + max(0.0, cash_pkr) - max(0.0, total_debt_pkr) - max(0.0, minority_interest_pkr)
        if eq > 0:
            draws.append(eq / shares_outstanding)
    if len(draws) < 20:
        return None
    draws.sort()
    n = len(draws)
    def _pct(p: float) -> float:
        idx = min(n - 1, max(0, int(round(p * (n - 1)))))
        return round(draws[idx], 2)
    return {
        "n_draws": n,
        "p10": _pct(0.10),
        "p25": _pct(0.25),
        "p50": _pct(0.50),
        "p75": _pct(0.75),
        "p90": _pct(0.90),
        "conservative_entry_range_pkr": [_pct(0.10), _pct(0.25)],
    }


# ---------------------------------------------------------------------------
# 4. Dividends (Split/Bonus Adjusted), Winsorized Multiples, Sector Routing, Composite Blending
# ---------------------------------------------------------------------------

def compute_trailing_dps(
    db: Session,
    company_id: int,
    current_price: Optional[float],
    as_of_year: Optional[int] = None,
    eps_pkr: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Compute split/bonus-adjusted trailing ordinary cash DPS and enforce CFA/Damodaran DDM suitability gate:
      1. Non-meaningful dividend: trailing_dps <= 0, trailing_yield < 0.5%, or paid in < 2 of last 3 years
         -> reason = 'NON_MEANINGFUL_DIVIDEND'.
      2. Unsuitable low-payout reinvestor: trailing_yield < 2.0% OR payout_ratio (DPS / EPS) < 30%
         -> reason = 'UNSUITABLE_LOW_PAYOUT_REINVESTOR' (retains >70% of earnings; an 8%-capped DDM under
         high nominal Pakistan Ke systematically ignores reinvested earnings value).
    """
    actions = (
        db.query(CorporateAction)
        .filter(CorporateAction.company_id == company_id)
        .order_by(CorporateAction.ex_date.asc())
        .all()
    )
    divs = [a for a in actions if a.action_type == "CASH_DIVIDEND" and a.dividend_rate_pkr and a.dividend_rate_pkr > 0]
    if not divs:
        return {
            "trailing_dps": 0.0,
            "trailing_yield": 0.0,
            "payout_ratio": None,
            "years_paid_in_last_3": 0,
            "is_meaningful": False,
            "reason": "NON_MEANINGFUL_DIVIDEND",
            "annual_history": {},
        }

    # Adjustment factors strictly AFTER each cash dividend's ex_date
    adj_events: List[Tuple[dt.date, float]] = []
    for a in actions:
        if a.action_type == "SPLIT" and a.split_ratio and a.split_ratio > 0 and a.split_ratio != 1.0:
            adj_events.append((a.ex_date, float(a.split_ratio)))
        elif a.action_type == "BONUS_ISSUE" and a.bonus_percentage and a.bonus_percentage > 0:
            adj_events.append((a.ex_date, 1.0 + float(a.bonus_percentage) / 100.0))

    by_yr_div: Dict[int, float] = {}
    adj_div_list: List[Tuple[int, float]] = []
    for d in divs:
        factor = 1.0
        for ev_date, mult in adj_events:
            if ev_date > d.ex_date:
                factor *= mult
        adj_dps = float(d.dividend_rate_pkr) / factor
        by_yr_div[d.ex_date.year] = by_yr_div.get(d.ex_date.year, 0.0) + adj_dps
        adj_div_list.append((d.ex_date.year, adj_dps))

    max_div_yr = max(by_yr_div.keys())
    ref_yr = as_of_year if as_of_year is not None else max(max_div_yr, 2026)
    if max_div_yr > ref_yr:
        ref_yr = max_div_yr
    window_3y = [ref_yr - 2, ref_yr - 1, ref_yr]
    years_paid = sum(1 for y in window_3y if by_yr_div.get(y, 0.0) > 0)

    # Trailing 12M annual dividend respecting payout frequency (never double-count 2 annual payouts)
    cnt_cur = sum(1 for yr, _ in adj_div_list if yr == max_div_yr)
    cnt_prev = sum(1 for yr, _ in adj_div_list if yr == max_div_yr - 1)
    if cnt_prev > cnt_cur and cnt_prev <= len(adj_div_list):
        trailing_dps = sum(val for _, val in adj_div_list[-cnt_prev:])
    else:
        trailing_dps = by_yr_div[max_div_yr]

    # If no dividend in either ref_yr or ref_yr - 1, trailing cash yield is stale / inactive
    if by_yr_div.get(ref_yr, 0.0) <= 0 and by_yr_div.get(ref_yr - 1, 0.0) <= 0:
        trailing_dps = 0.0

    trailing_yield = (trailing_dps / current_price) if (current_price and current_price > 0 and trailing_dps > 0) else 0.0
    payout_ratio = (trailing_dps / eps_pkr) if (eps_pkr is not None and eps_pkr > 0 and trailing_dps > 0) else None

    basic_div = (trailing_dps > 0 and trailing_yield >= 0.005 and years_paid >= 2)
    if not basic_div:
        is_meaningful = False
        reason: Optional[str] = "NON_MEANINGFUL_DIVIDEND"
        suitability_note = "Insufficient dividend history (<2 of last 3 years) or negligible trailing cash yield (<0.5%)."
    elif trailing_yield < 0.020 or (payout_ratio is not None and payout_ratio < 0.30):
        is_meaningful = False
        reason = "UNSUITABLE_LOW_PAYOUT_REINVESTOR"
        pay_txt = f"{payout_ratio * 100:.1f}% payout" if payout_ratio is not None else "low payout"
        suitability_note = (
            f"DDM excluded ({pay_txt}, {trailing_yield * 100:.2f}% yield): below CFA DDM suitability floor "
            "(>=30% payout & >=2.0% yield). Reinvesting >70% of earnings makes an 8%-capped DDM under ~22-24% Ke economically unsuitable."
        )
    else:
        is_meaningful = True
        reason = None
        suitability_note = "Meets CFA DDM suitability criteria (>=2/3 years paid, >=2.0% yield, >=30% payout)."

    return {
        "trailing_dps": round(trailing_dps, 4),
        "trailing_yield": round(trailing_yield, 5),
        "payout_ratio": round(payout_ratio, 4) if payout_ratio is not None else None,
        "years_paid_in_last_3": years_paid,
        "is_meaningful": is_meaningful,
        "reason": reason,
        "suitability_note": suitability_note,
        "annual_history": {str(k): round(v, 4) for k, v in sorted(by_yr_div.items())},
    }


def _winsorize_95(vals: List[float]) -> List[float]:
    """Winsorize upper outliers at the 95th percentile before computing sector median."""
    if len(vals) < 3:
        return list(vals)
    s = sorted(vals)
    idx = 0.95 * (len(s) - 1)
    lo = int(math.floor(idx))
    hi = min(len(s) - 1, lo + 1)
    frac = idx - lo
    p95 = s[lo] + frac * (s[hi] - s[lo])
    return [min(v, p95) for v in vals]


def get_sector_model_weights(
    sector_code: str,
    tech_ddm_enabled: bool = False,
) -> Tuple[Dict[str, float], List[str]]:
    """
    Return (base_weights_by_model, disabled_models) per Section 3 Sector Routing Table.
    """
    if sector_code in BANK_SECTOR_CODES:
        return (
            {"RESIDUAL_INCOME": 0.55, "JUSTIFIED_PB": 0.30, "DDM_TWO_STAGE": 0.15},
            ["DCF_FCFF", "EV_EBITDA"],
        )
    if sector_code in CIRCULAR_DEBT_SECTORS:
        return (
            {"DCF_FCFF": 0.45, "RELATIVE_MULTIPLES": 0.35, "DDM_TWO_STAGE": 0.20},
            [],
        )
    if sector_code == "TECH_AND_COMM":
        if tech_ddm_enabled:
            return (
                {"DCF_FCFF": 0.50, "RELATIVE_MULTIPLES": 0.40, "DDM_TWO_STAGE": 0.10},
                [],
            )
        return (
            {"DCF_FCFF": 0.55, "RELATIVE_MULTIPLES": 0.45},
            ["DDM_TWO_STAGE"],
        )
    return (
        {"DCF_FCFF": 0.50, "RELATIVE_MULTIPLES": 0.35, "DDM_TWO_STAGE": 0.15},
        [],
    )


def classify_divergence_cause(
    sector_code: str,
    div_details: Optional[Dict[str, Any]],
    ke: float,
    wacc: Optional[float],
    circular_debt_haircut_ps: float = 0.0,
    cyclical_anchors: Optional[Dict[str, Any]] = None,
    excluded_models: Optional[Dict[str, str]] = None,
    net_cash_to_mcap: Optional[float] = None,
) -> Optional[Dict[str, str]]:
    """Produce a transparent, data-backed economic explanation whenever active valuation models diverge >50%."""
    if not div_details:
        return None
    hm = str(div_details.get("high_model", ""))
    lm = str(div_details.get("low_model", ""))
    hv = float(div_details.get("high_value_pkr", 0.0))
    lv = float(div_details.get("low_value_pkr", 0.0))
    ratio = float(div_details.get("max_min_ratio", 0.0))
    excl = excluded_models or {}

    if sector_code in BANK_SECTOR_CODES:
        return {
            "category": "BANK_ROE_REINVESTMENT_VS_DIVIDEND_DISCOUNT",
            "explanation": (
                f"{hm} (PKR {hv:.2f}) exceeds {lm} (PKR {lv:.2f}, {ratio:.2f}x): bank ROE (~33%+) substantially exceeds "
                f"Pakistan Ke ({ke*100:.1f}%), so Justified P/B & Residual Income capitalize retained equity compounding "
                "while DDM discounts only distributed cash dividends."
            ),
        }
    if sector_code == "REFINERY" and hm == "DCF_FCFF" and net_cash_to_mcap is not None and net_cash_to_mcap > 0.70:
        return {
            "category": "REFINERY_NET_CASH_VS_RESTRICTED_RESERVE_MULTIPLES",
            "explanation": (
                f"DCF_FCFF (PKR {hv:.2f}) far exceeds RELATIVE_MULTIPLES (PKR {lv:.2f}, {ratio:.2f}x): balance-sheet "
                "cash/short-term investments exceed 70% of market cap, whereas PSX refinery peers trade at depressed P/E (~2x) "
                "and P/B (~0.5x) due to Petroleum Policy special-reserve dividend restrictions and volatile GRMs."
            ),
        }
    if sector_code in CIRCULAR_DEBT_SECTORS and circular_debt_haircut_ps > 0:
        return {
            "category": "CIRCULAR_DEBT_AND_SOVEREIGN_WACC_DISCOUNT",
            "explanation": (
                f"{hm} (PKR {hv:.2f}) exceeds {lm} (PKR {lv:.2f}, {ratio:.2f}x): DSO-benchmarked circular-debt receivables "
                f"haircut (-PKR {circular_debt_haircut_ps:.2f}/sh) and high nominal Ke/WACC ({(wacc or ke)*100:.1f}%) weigh on "
                "intrinsic cash-flow models relative to spot sector multiples."
            ),
        }
    if "DCF_FCFF" in excl and lm == "DDM_TWO_STAGE":
        return {
            "category": "NEGATIVE_FCFF_GROWTH_VS_HIGH_KE_DDM",
            "explanation": (
                f"DCF_FCFF is excluded ({excl['DCF_FCFF']}); remaining RELATIVE_MULTIPLES (PKR {hv:.2f}) prices growth/earnings "
                f"while DDM_TWO_STAGE (PKR {lv:.2f}, {ratio:.2f}x) heavily discounts dividends under Pakistan Ke ({ke*100:.1f}%)."
            ),
        }
    if lm == "DDM_TWO_STAGE":
        return {
            "category": "HIGH_PAKISTAN_KE_DEPRESSES_DDM_VS_MULTIPLES",
            "explanation": (
                f"{hm} (PKR {hv:.2f}) exceeds DDM_TWO_STAGE (PKR {lv:.2f}, {ratio:.2f}x): elevated Pakistan nominal Ke "
                f"({ke*100:.1f}%) with 8%-capped Stage-1 dividend growth discounts cash payouts below peer earnings multiples."
            ),
        }
    if cyclical_anchors and hm in ("DCF_FCFF", "RELATIVE_MULTIPLES") and lm in ("DCF_FCFF", "RELATIVE_MULTIPLES"):
        m0 = cyclical_anchors.get("current_ebit_margin", 0.0) * 100.0
        mm = cyclical_anchors.get("median_ebit_margin", 0.0) * 100.0
        return {
            "category": "CYCLICAL_MARGIN_FADE_VS_SPOT_MULTIPLES",
            "explanation": (
                f"{hm} (PKR {hv:.2f}) diverges from {lm} (PKR {lv:.2f}, {ratio:.2f}x): 8-year cyclical DCF fades EBIT margin "
                f"from {m0:.1f}% toward {mm:.1f}% median under {(wacc or ke)*100:.1f}% WACC, while Relative Multiples capitalize spot TTM earnings/book."
            ),
        }
    return {
        "category": "DISCOUNTED_CASH_FLOW_VS_MARKET_MULTIPLES",
        "explanation": (
            f"{hm} (PKR {hv:.2f}) diverges from {lm} (PKR {lv:.2f}, {ratio:.2f}x): market multiples reflect higher growth/recovery "
            f"expectations than fundamental cash flows discounted at {(wacc or ke)*100:.1f}% nominal cost of capital."
        ),
    }


def blend_composite_models(
    model_outputs: Dict[str, Dict[str, Any]],
    base_weights: Dict[str, float],
) -> Dict[str, Any]:
    """
    Exclude any invalid/non-positive model, re-normalize remaining weights to 1.0,
    compute blended fair_value, and detect model divergence (>50% spread or >3.0x ratio).
    """
    valid_models: List[str] = []
    excluded_models: Dict[str, str] = {}

    for m_name, w in base_weights.items():
        if w <= 0:
            continue
        out = model_outputs.get(m_name)
        if not out:
            excluded_models[m_name] = "NOT_COMPUTED"
            continue
        iv = out.get("intrinsic_value_pkr")
        st = out.get("status", "INVALID")
        if st != "VALID" or iv is None or iv <= 0:
            excluded_models[m_name] = out.get("reason") or f"STATUS_{st}_OR_NON_POSITIVE"
            continue
        valid_models.append(m_name)

    if not valid_models:
        return {
            "status": "INSUFFICIENT_VERIFIED_DATA",
            "fair_value": None,
            "normalized_weights": {},
            "excluded_models": excluded_models,
            "valuation_divergence_warning": False,
            "divergence_details": None,
            "unadjusted_fair_value": None,
            "circular_debt_haircut_per_share": 0.0,
            "adjusted_fair_value": None,
        }

    total_w = sum(base_weights[m] for m in valid_models)
    norm_weights = {m: base_weights[m] / total_w for m in valid_models}

    fair_value = round(sum(norm_weights[m] * float(model_outputs[m]["intrinsic_value_pkr"]) for m in valid_models), 2)

    # Composite circular-debt attribution when DCF_FCFF is active
    dcf_hc_ps = 0.0
    if "DCF_FCFF" in norm_weights:
        dcf_hc_ps = float(model_outputs["DCF_FCFF"].get("circular_debt_haircut_per_share") or 0.0) * norm_weights["DCF_FCFF"]
    unadj_fv = round(fair_value + dcf_hc_ps, 2) if dcf_hc_ps > 0 else fair_value

    div_warn = False
    div_details: Optional[Dict[str, Any]] = None
    if len(valid_models) >= 2:
        vals = {m: float(model_outputs[m]["intrinsic_value_pkr"]) for m in valid_models}
        high_m = max(vals, key=lambda k: vals[k])
        low_m = min(vals, key=lambda k: vals[k])
        med_v = statistics.median(vals.values())
        spread_ratio = (vals[high_m] - vals[low_m]) / med_v if med_v > 0 else 0.0
        max_min_ratio = (vals[high_m] / vals[low_m]) if vals[low_m] > 0 else float("inf")
        if spread_ratio > 0.50 or max_min_ratio > 3.0:
            div_warn = True
            div_details = {
                "high_model": high_m,
                "high_value_pkr": round(vals[high_m], 2),
                "low_model": low_m,
                "low_value_pkr": round(vals[low_m], 2),
                "median_value_pkr": round(med_v, 2),
                "spread_ratio": round(spread_ratio, 4),
                "max_min_ratio": round(max_min_ratio, 4),
            }

    return {
        "status": "VALID",
        "fair_value": fair_value,
        "normalized_weights": {m: round(w, 6) for m, w in norm_weights.items()},
        "excluded_models": excluded_models,
        "valuation_divergence_warning": div_warn,
        "divergence_details": div_details,
        "unadjusted_fair_value": unadj_fv,
        "circular_debt_haircut_per_share": round(dcf_hc_ps, 2),
        "adjusted_fair_value": fair_value,
    }


# ---------------------------------------------------------------------------
# 5. Full KMI-30 Multi-Model Pipeline
# ---------------------------------------------------------------------------

def run_valuation_pipeline(tickers: Optional[List[str]] = None) -> Dict[str, Any]:
    """Execute complete Phase 4 audit-grade valuation pipeline across KMI-30."""
    VALUATION_SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    macro = load_macro_rates()
    rf = float(macro.get("risk_free_rate", settings.SBP_RISK_FREE_RATE))
    erp = float(macro.get("equity_risk_premium", settings.EQUITY_RISK_PREMIUM))
    crp = float(macro.get("country_risk_premium", settings.COUNTRY_RISK_PREMIUM))
    market_summary = _load_market_summary()

    db: Session = SessionLocal()
    try:
        all_rows = (
            db.query(Company, Sector)
            .join(Sector, Company.sector_id == Sector.id)
            .order_by(Company.ticker)
            .all()
        )

        # Pass 1: VERIFIED-only snapshots across ALL 30 companies for winsorized sector medians
        company_snapshots: Dict[str, Dict[str, Any]] = {}
        sector_pe: Dict[str, List[float]] = {}
        sector_pb: Dict[str, List[float]] = {}
        sector_evebitda: Dict[str, List[float]] = {}

        for comp, sec in all_rows:
            mkt = market_summary.get(comp.ticker, {})
            price = comp.latest_price_pkr or mkt.get("latest_close_pkr")
            shares = comp.shares_outstanding
            mcap = comp.market_cap_pkr or ((price * shares) if (price and shares) else None)

            basis, hist, gate_meta = get_verified_company_history_with_meta(db, comp.id, market_cap_pkr=mcap)
            latest_yr = gate_meta.get("latest_verified_fy")
            facts = hist.get(latest_yr, {}) if latest_yr else {}
            prev_facts = hist.get(latest_yr - 1, {}) if (latest_yr and (latest_yr - 1) in hist) else {}

            ttm_snap: Dict[str, Any] = {"has_ttm": False, "base_period": f"FY{latest_yr}" if latest_yr else None}
            if gate_meta.get("status") == "OK":
                ttm_snap = compute_company_ttm_snapshot(
                    db,
                    comp,
                    sec.code,
                    preferred_basis=basis,
                    market_price_pkr=price,
                )

            has_ttm = bool(ttm_snap.get("has_ttm"))
            ttm_facts = ttm_snap.get("ttm_facts") if has_ttm else None
            da_ok, _ = check_da_sanity(facts) if facts else (True, None)

            pat = (
                ttm_snap.get("ttm_pat_pkr")
                if (has_ttm and ttm_snap.get("ttm_pat_pkr") is not None)
                else ((facts.get("profit_attributable_owners") or facts.get("profit_after_tax")) if facts else None)
            )
            te = (
                ttm_snap.get("latest_equity_pkr")
                if (ttm_snap.get("latest_equity_pkr") is not None)
                else (facts.get("total_equity") if facts else None)
            )
            debt = (
                float(ttm_snap["latest_debt_pkr"])
                if ttm_snap.get("latest_debt_pkr") is not None
                else (_derive_debt(facts) if facts else 0.0)
            )
            cash = (
                float(ttm_snap["latest_cash_pkr"])
                if ttm_snap.get("latest_cash_pkr") is not None
                else ((abs(facts.get("cash_and_equivalents", 0.0)) + abs(facts.get("short_term_investments", 0.0))) if facts else 0.0)
            )
            ebit = (
                ttm_snap.get("ttm_ebit_pkr")
                if (has_ttm and ttm_snap.get("ttm_ebit_pkr") is not None)
                else (_derive_ebit(facts) if facts else None)
            )
            depr = abs(facts.get("depreciation_amortisation", 0.0)) if facts else 0.0
            ebitda = (
                ttm_snap.get("ttm_ebitda_pkr")
                if (has_ttm and ttm_snap.get("ttm_ebitda_pkr") is not None and da_ok)
                else ((ebit + depr) if (ebit is not None and da_ok) else None)
            )

            pe = (mcap / pat) if (mcap and pat and pat > 0 and 1.0 < mcap / pat < 100.0) else None
            pb = (mcap / te) if (mcap and te and te > 0 and 0.1 < mcap / te < 30.0) else None
            ev = (mcap + debt - cash) if (mcap is not None) else None
            ev_ebitda = (ev / ebitda) if (da_ok and ev and ebitda and ebitda > 0 and 0.5 < ev / ebitda < 50.0) else None

            if pe is not None:
                sector_pe.setdefault(sec.code, []).append(pe)
            if pb is not None:
                sector_pb.setdefault(sec.code, []).append(pb)
            if ev_ebitda is not None and sec.code not in BANK_SECTOR_CODES:
                sector_evebitda.setdefault(sec.code, []).append(ev_ebitda)

            forensic_rows = (
                db.query(FundamentalMetric)
                .filter(
                    FundamentalMetric.company_id == comp.id,
                    FundamentalMetric.category == "FORENSIC",
                    FundamentalMetric.basis == basis,
                    FundamentalMetric.fiscal_year == latest_yr,
                )
                .all()
                if (basis and latest_yr)
                else []
            )
            f_map = {r.metric_code: r.value for r in forensic_rows if r.is_applicable}

            eps_for_div = (pat / shares) if (pat is not None and pat > 0 and shares and shares > 0) else None
            div_info = compute_trailing_dps(db, comp.id, price, as_of_year=latest_yr, eps_pkr=eps_for_div)

            company_snapshots[comp.ticker] = {
                "company": comp,
                "sector": sec,
                "basis": basis,
                "hist": hist,
                "gate_meta": gate_meta,
                "latest_yr": latest_yr,
                "facts": facts,
                "prev_facts": prev_facts,
                "ttm": ttm_snap,
                "ttm_facts": ttm_facts,
                "mkt": mkt,
                "price": price,
                "shares": shares,
                "mcap": mcap,
                "da_scale_anomaly": not da_ok,
                "pe": pe,
                "pb": pb,
                "ev_ebitda": ev_ebitda,
                "forensic": f_map,
                "div_info": div_info,
            }

        # Winsorized sector medians + universe fallbacks (strictly medians, never means)
        all_pe = _winsorize_95([v for vals in sector_pe.values() for v in vals])
        all_pb = _winsorize_95([v for vals in sector_pb.values() for v in vals])
        all_ev = _winsorize_95([v for vals in sector_evebitda.values() for v in vals])
        univ_med_pe = statistics.median(all_pe) if all_pe else 8.5
        univ_med_pb = statistics.median(all_pb) if all_pb else 1.4
        univ_med_ev = statistics.median(all_ev) if all_ev else 5.5

        target_tickers = [t.upper() for t in tickers] if tickers else sorted(company_snapshots.keys())
        target_cids = [company_snapshots[t]["company"].id for t in target_tickers if t in company_snapshots]

        if not tickers:
            db.query(ValuationRun).delete()
        elif target_cids:
            db.query(ValuationRun).filter(ValuationRun.company_id.in_(target_cids)).delete(synchronize_session=False)
        db.flush()

        summary_list: List[Dict[str, Any]] = []

        for ticker in target_tickers:
            snap = company_snapshots.get(ticker)
            if not snap:
                continue
            comp: Company = snap["company"]
            sec: Sector = snap["sector"]
            hist: Dict[int, Dict[str, float]] = snap["hist"]
            facts: Dict[str, float] = snap["facts"]
            gate_meta: Dict[str, Any] = snap["gate_meta"]
            ttm_snap: Dict[str, Any] = snap["ttm"]
            has_ttm: bool = bool(ttm_snap.get("has_ttm"))
            price = snap["price"]
            shares = snap["shares"]
            mcap = snap["mcap"]
            mkt = snap["mkt"]
            is_bank = sec.code in BANK_SECTOR_CODES

            # Hard Data-Quality Gate check
            if (
                gate_meta.get("status") != "OK"
                or not facts
                or not price
                or not shares
                or shares <= 0
            ):
                reason_txt = (
                    "No VERIFIED (BS + PL) statements pass the data-quality gate."
                    if gate_meta.get("status") != "OK"
                    else "Missing market price or shares outstanding."
                )
                params_blocked = {
                    "status": "INSUFFICIENT_VERIFIED_DATA",
                    "fair_value": None,
                    "valuation_data_warning": gate_meta.get("valuation_data_warning") or "INSUFFICIENT_VERIFIED_DATA",
                    "gate_meta": gate_meta,
                    "reason": reason_txt,
                }
                db.add(
                    ValuationRun(
                        company_id=comp.id,
                        model_type="COMPOSITE",
                        scenario="BASE",
                        methodology_version=METHODOLOGY_VERSION,
                        is_applicable=False,
                        data_quality_score=0.0,
                        intrinsic_value_pkr=0.0,
                        current_price_pkr=float(price or 0.0),
                        implied_upside=0.0,
                        margin_of_safety=0.0,
                        classification="Insufficient Verified Data",
                        wacc=None,
                        parameters_json=json.dumps(params_blocked),
                        notes=reason_txt,
                    )
                )
                summary_list.append({
                    "ticker": ticker,
                    "sector": sec.code,
                    "status": "INSUFFICIENT_VERIFIED_DATA",
                    "valuation_data_warning": params_blocked["valuation_data_warning"],
                    "price_pkr": round(float(price), 2) if price else None,
                    "fair_value": None,
                    "base_intrinsic_pkr": None,
                    "classification": "Insufficient Verified Data",
                    "verified_fy": None,
                    "all_max_fy": gate_meta.get("all_max_fy"),
                })
                continue

            # Cost of Capital & ICAP Effective Tax Rate
            beta_adj = mkt.get("blume_adjusted_beta")
            beta_note = "Empirical 2Y Blume-adjusted beta vs KMI-30 proxy"
            if beta_adj is None:
                beta_adj = blume_adjust_beta(1.0)
                beta_note = "Fallback beta=1.0 (insufficient 60d return history)"
            ke = compute_ke(rf, erp, float(beta_adj), crp)

            eff_tax, tax_rate_source, tax_meta = compute_normalized_effective_tax_rate(hist, snap["latest_yr"], facts)
            debt_curr = _derive_debt(facts)
            debt_prev = _derive_debt(snap["prev_facts"]) if snap["prev_facts"] else debt_curr
            avg_debt = (debt_curr + debt_prev) / 2.0
            fin_cost = abs(facts.get("finance_cost", 0.0))

            kd_raw = compute_kd(fin_cost, avg_debt) if (fin_cost > 0 and avg_debt > 0) else None
            # Corporate pre-tax borrowing cost in Pakistan cannot sit below sovereign risk-free rate (SBP/PIB floor)
            kd = min(0.26, max(rf, kd_raw)) if kd_raw is not None else None

            wacc_sovereign_floor = rf + 0.01  # Domestic corporate WACC cannot sit below sovereign PIB yield + 100bps
            wacc_floor_applied = False
            raw_wacc_pre_floor: Optional[float] = None
            if is_bank:
                wacc = None
            elif kd is None or debt_curr <= 0:
                raw_wacc_pre_floor = ke
                wacc = max(ke, wacc_sovereign_floor)
                wacc_floor_applied = bool(wacc > ke + 1e-6)
            else:
                ev_denom = (mcap or 0.0) + debt_curr
                eq_w = (mcap / ev_denom) if ev_denom > 0 else 1.0
                debt_w = 1.0 - eq_w
                raw_wacc_pre_floor = compute_wacc(ke, kd, eq_w, debt_w, eff_tax, sector_code=sec.code)
                wacc = compute_wacc(ke, kd, eq_w, debt_w, eff_tax, sector_code=sec.code, sovereign_floor=wacc_sovereign_floor)
                wacc_floor_applied = bool(raw_wacc_pre_floor is not None and wacc is not None and wacc > raw_wacc_pre_floor + 1e-6)

            macro_provenance = {
                "risk_free_rate": rf,
                "observation_date": macro.get("observation_date"),
                "effective_date": macro.get("effective_date"),
                "as_of_date": macro.get("as_of_date"),
                "sbp_policy_rate": macro.get("sbp_policy_rate", settings.SBP_POLICY_RATE),
                "sbp_policy_effective_date": macro.get("sbp_policy_effective_date"),
                "source": macro.get("source"),
                "source_url": macro.get("source_url"),
                "erp": erp,
                "crp": crp,
                "erp_crp_source": macro.get("erp_crp_source"),
                "wacc_sovereign_floor": round(wacc_sovereign_floor, 5) if not is_bank else None,
                "wacc_sovereign_floor_spread_bps": macro.get("wacc_sovereign_floor_spread_bps", 100),
                "wacc_sovereign_floor_applied": wacc_floor_applied,
                "raw_wacc_pre_floor": round(raw_wacc_pre_floor, 5) if raw_wacc_pre_floor is not None else None,
                "wacc_sovereign_floor_rationale": macro.get("wacc_sovereign_floor_rationale"),
            }

            # Data Completeness Score (among VERIFIED statements)
            key_fields = ("turnover_net" if not is_bank else "total_bank_income", "profit_after_tax", "total_assets", "total_equity", "net_cash_cfo")
            completeness = sum(1 for k in key_fields if k in facts) / len(key_fields)
            years_avail = len(hist)
            dq_score = round(min(1.0, 0.7 * completeness + 0.3 * min(1.0, years_avail / 5.0)), 3)

            # Unlevered FCFF + D&A Sanity Guard across recent VERIFIED years
            da_anomaly = snap["da_scale_anomaly"]
            latest_fcff_info = compute_unlevered_fcff(facts, snap["prev_facts"] or None, eff_tax) if not is_bank else {"da_scale_anomaly": False}
            if latest_fcff_info.get("da_scale_anomaly"):
                da_anomaly = True

            fcf_series: List[float] = []
            sorted_yrs = sorted(hist.keys())
            if not is_bank and not da_anomaly:
                for y in sorted_yrs[-3:]:
                    y_facts = hist[y]
                    y_prev = hist.get(y - 1)
                    y_tax, _, _ = compute_effective_tax_rate(y_facts)
                    f_res = compute_unlevered_fcff(y_facts, y_prev, y_tax)
                    if f_res["status"] == "VALID" and f_res["fcff_pkr"] is not None:
                        fcf_series.append(float(f_res["fcff_pkr"]))
            base_fcff = statistics.median(fcf_series) if fcf_series else None

            rev_key = "total_bank_income" if is_bank else "turnover_net"
            rev_yrs = [(y, hist[y][rev_key]) for y in sorted_yrs if hist[y].get(rev_key, 0) > 0]
            hist_rev_growth = 0.08
            if len(rev_yrs) >= 2:
                y0, r0 = rev_yrs[0]
                y1, r1 = rev_yrs[-1]
                if y1 > y0 and r0 > 0 and r1 > 0:
                    cagr = (r1 / r0) ** (1.0 / (y1 - y0)) - 1.0
                    hist_rev_growth = max(-0.04, min(0.14, cagr))

            cash_total = (
                float(ttm_snap["latest_cash_pkr"])
                if ttm_snap.get("latest_cash_pkr") is not None
                else (abs(facts.get("cash_and_equivalents", 0.0)) + abs(facts.get("short_term_investments", 0.0)))
            )
            debt_curr_bs = (
                float(ttm_snap["latest_debt_pkr"])
                if ttm_snap.get("latest_debt_pkr") is not None
                else debt_curr
            )
            trade_debts = (
                float(ttm_snap["latest_trade_debts_pkr"])
                if ttm_snap.get("latest_trade_debts_pkr") is not None
                else abs(facts.get("trade_debts", 0.0))
            )
            turnover_latest = (
                float(ttm_snap["ttm_revenue_pkr"])
                if (has_ttm and ttm_snap.get("ttm_revenue_pkr"))
                else abs(facts.get("turnover_net", 0.0))
            )
            minority = abs(facts.get("non_controlling_interest", 0.0))

            # Winsorized Sector Median Multiples
            sec_pe_list = _winsorize_95(sector_pe.get(sec.code, []))
            sec_pb_list = _winsorize_95(sector_pb.get(sec.code, []))
            sec_ev_list = _winsorize_95(sector_evebitda.get(sec.code, []))
            med_pe = statistics.median(sec_pe_list) if len(sec_pe_list) >= 2 else univ_med_pe
            med_pb = statistics.median(sec_pb_list) if len(sec_pb_list) >= 2 else univ_med_pb
            med_ev = statistics.median(sec_ev_list) if len(sec_ev_list) >= 2 else univ_med_ev

            pat = (
                ttm_snap.get("ttm_pat_pkr")
                if (has_ttm and ttm_snap.get("ttm_pat_pkr") is not None)
                else (facts.get("profit_attributable_owners") or facts.get("profit_after_tax"))
            )
            te = (
                ttm_snap.get("latest_equity_pkr")
                if ttm_snap.get("latest_equity_pkr") is not None
                else facts.get("total_equity")
            )
            ebit = (
                ttm_snap.get("ttm_ebit_pkr")
                if (has_ttm and ttm_snap.get("ttm_ebit_pkr") is not None)
                else _derive_ebit(facts)
            )
            ebitda = (
                ttm_snap.get("ttm_ebitda_pkr")
                if (has_ttm and ttm_snap.get("ttm_ebitda_pkr") is not None and not da_anomaly)
                else ((ebit + abs(facts.get("depreciation_amortisation", 0.0))) if (ebit is not None and not da_anomaly) else None)
            )

            cyclical_anchors = (
                compute_cyclical_cycle_anchors(hist, facts, ttm_facts=snap.get("ttm_facts"), eff_tax=eff_tax)
                if (not is_bank and sec.code in CYCLICAL_SECTORS and not da_anomaly)
                else None
            )

            rel_candidates: List[float] = []
            rel_used_multiples: List[str] = []
            if pat and pat > 0:
                rel_candidates.append((pat / shares) * med_pe)
                rel_used_multiples.append("P/E")
            if te and te > 0:
                rel_candidates.append((te / shares) * med_pb)
                rel_used_multiples.append("P/B")
            if not is_bank and not da_anomaly and ebitda and ebitda > 0:
                rel_ev_eq = (ebitda * med_ev) + cash_total - debt_curr_bs - minority
                if rel_ev_eq > 0:
                    rel_candidates.append(rel_ev_eq / shares)
                    rel_used_multiples.append("EV/EBITDA")
            rel_iv_base = round(statistics.median(rel_candidates), 2) if rel_candidates else None

            # Bank RIM / Justified P/B inputs
            bvps = (te / shares) if (te and te > 0) else None
            roe_hist = []
            for y in sorted_yrs[-3:]:
                fy_pat = hist[y].get("profit_after_tax")
                fy_eq = hist[y].get("total_equity")
                if fy_pat and fy_eq and fy_eq > 0:
                    roe_hist.append(fy_pat / fy_eq)
            norm_roe = statistics.mean(roe_hist) if roe_hist else None

            div_info = snap["div_info"]
            dps = div_info["trailing_dps"] if div_info["is_meaningful"] else 0.0
            payout_est = 0.45
            if pat and pat > 0 and dps > 0:
                eps_cur = pat / shares
                if eps_cur > 0:
                    payout_est = max(0.15, min(0.85, dps / eps_cur))

            base_weights, disabled_models = get_sector_model_weights(
                sec.code,
                tech_ddm_enabled=bool(div_info["is_meaningful"]),
            )

            scenarios_cfg = {
                "BEAR": {
                    "tg": 0.020,
                    "wacc_d": +0.020,
                    "ke_d": +0.020,
                    "g_d": -0.04,
                    "haircut": 0.40 if sec.code in CIRCULAR_DEBT_SECTORS else 0.0,
                    "rel_mult": 0.85,
                },
                "BASE": {
                    "tg": settings.DEFAULT_TERMINAL_GROWTH,
                    "wacc_d": 0.0,
                    "ke_d": 0.0,
                    "g_d": 0.0,
                    "haircut": DEFAULT_CIRCULAR_DEBT_LAMBDA if sec.code in CIRCULAR_DEBT_SECTORS else 0.0,
                    "rel_mult": 1.00,
                },
                "BULL": {
                    "tg": min(0.035, settings.MAX_TERMINAL_GROWTH),
                    "wacc_d": -0.015,
                    "ke_d": -0.015,
                    "g_d": +0.03,
                    "haircut": 0.15 if sec.code in CIRCULAR_DEBT_SECTORS else 0.0,
                    "rel_mult": 1.15,
                },
            }

            scenario_blends: Dict[str, Dict[str, Any]] = {}
            base_model_outputs: Dict[str, Dict[str, Any]] = {}
            base_cd_info: Optional[Dict[str, Any]] = None
            sensitivity_grid = None

            for sc_name, sc in scenarios_cfg.items():
                sc_ke = max(rf, ke + sc["ke_d"])
                sc_wacc = max(rf, wacc + sc["wacc_d"]) if wacc is not None else None
                sc_g1 = max(-0.06, min(0.16, hist_rev_growth + sc["g_d"]))

                sc_cd_info = (
                    compute_circular_debt_haircut(
                        trade_debts_pkr=trade_debts,
                        turnover_pkr=turnover_latest,
                        sector_code=sec.code,
                        haircut_lambda=sc["haircut"],
                        shares_outstanding=shares,
                    )
                    if (not is_bank and sec.code in CIRCULAR_DEBT_SECTORS and turnover_latest > 0)
                    else None
                )

                sc_models: Dict[str, Dict[str, Any]] = {}

                if is_bank:
                    # COMMERCIAL_BANKS: Residual Income (55%), Justified P/B (30%), DDM (15%); FCFF & EV/EBITDA disabled
                    if bvps and norm_roe:
                        sc_models["RESIDUAL_INCOME"] = compute_bank_residual_income(
                            bvps=bvps,
                            normalized_roe=norm_roe,
                            ke=sc_ke,
                            payout_ratio=payout_est,
                            terminal_growth=sc["tg"],
                        )
                        sc_models["JUSTIFIED_PB"] = compute_justified_pb(
                            bvps=bvps,
                            roe_sustainable=norm_roe,
                            ke=sc_ke,
                            terminal_growth=sc["tg"],
                        )
                    else:
                        sc_models["RESIDUAL_INCOME"] = {"status": "INVALID", "reason": "MISSING_BVPS_OR_ROE", "intrinsic_value_pkr": None}
                        sc_models["JUSTIFIED_PB"] = {"status": "INVALID", "reason": "MISSING_BVPS_OR_ROE", "intrinsic_value_pkr": None}
                else:
                    if da_anomaly:
                        sc_models["DCF_FCFF"] = {"status": "INVALID", "reason": "DA_SCALE_ANOMALY", "intrinsic_value_pkr": None}
                        if sc_cd_info is not None:
                            sc_models["DCF_FCFF"]["circular_debt_haircut_per_share"] = sc_cd_info["haircut_per_share"]
                            sc_models["DCF_FCFF"]["circular_debt_haircut_pkr"] = sc_cd_info["haircut_pkr"]
                            sc_models["DCF_FCFF"]["circular_debt_detail"] = sc_cd_info
                    elif base_fcff is not None and base_fcff > 0 and sc_wacc is not None:
                        dcf = compute_fcff_dcf(
                            base_fcff=base_fcff,
                            stage1_growth=sc_g1,
                            terminal_growth=sc["tg"],
                            wacc=sc_wacc,
                            cash_pkr=cash_total,
                            total_debt_pkr=debt_curr_bs,
                            minority_interest_pkr=minority,
                            trade_debts_pkr=trade_debts,
                            circular_debt_haircut=sc["haircut"],
                            shares_outstanding=shares,
                            turnover_pkr=turnover_latest,
                            sector_code=sec.code,
                            cyclical_anchors=cyclical_anchors,
                        )
                        sc_models["DCF_FCFF"] = dcf
                        if sc_cd_info is not None and "circular_debt_detail" not in dcf:
                            dcf["circular_debt_detail"] = sc_cd_info
                            dcf["circular_debt_haircut_per_share"] = sc_cd_info["haircut_per_share"]
                            dcf["circular_debt_haircut_pkr"] = sc_cd_info["haircut_pkr"]
                        if sc_name == "BASE" and dcf.get("status") == "VALID":
                            sensitivity_grid = compute_dcf_sensitivity_grid(
                                base_fcff=base_fcff,
                                stage1_growth=sc_g1,
                                base_wacc=sc_wacc,
                                base_tg=sc["tg"],
                                cash_pkr=cash_total,
                                total_debt_pkr=debt_curr_bs,
                                minority_interest_pkr=minority,
                                trade_debts_pkr=trade_debts,
                                circular_debt_haircut=sc["haircut"],
                                shares_outstanding=shares,
                                turnover_pkr=turnover_latest,
                                sector_code=sec.code,
                                cyclical_anchors=cyclical_anchors,
                            )
                    else:
                        sc_models["DCF_FCFF"] = {"status": "INVALID", "reason": "NON_POSITIVE_OR_MISSING_FCFF", "intrinsic_value_pkr": None}
                        if sc_cd_info is not None:
                            sc_models["DCF_FCFF"]["circular_debt_haircut_per_share"] = sc_cd_info["haircut_per_share"]
                            sc_models["DCF_FCFF"]["circular_debt_haircut_pkr"] = sc_cd_info["haircut_pkr"]
                            sc_models["DCF_FCFF"]["circular_debt_detail"] = sc_cd_info

                    if rel_iv_base is not None and rel_iv_base > 0:
                        rel_sc = round(rel_iv_base * sc["rel_mult"], 2)
                        sc_models["RELATIVE_MULTIPLES"] = {
                            "status": "VALID",
                            "reason": None,
                            "intrinsic_value_pkr": rel_sc,
                            "multiples_used": rel_used_multiples,
                            "med_pe": round(med_pe, 2),
                            "med_pb": round(med_pb, 2),
                            "med_ev_ebitda": round(med_ev, 2) if not da_anomaly else None,
                            "da_scale_anomaly": da_anomaly,
                        }
                    else:
                        sc_models["RELATIVE_MULTIPLES"] = {"status": "INVALID", "reason": "NEGATIVE_OR_MISSING_MULTIPLES", "intrinsic_value_pkr": None}

                if "DDM_TWO_STAGE" in base_weights:
                    if div_info["is_meaningful"]:
                        g_div = (norm_roe * (1.0 - payout_est)) if (norm_roe and norm_roe > 0) else sc_g1
                        sc_models["DDM_TWO_STAGE"] = compute_two_stage_ddm(
                            base_dps=dps,
                            stage1_growth=min(max(0.0, g_div), 0.08),
                            terminal_growth=sc["tg"],
                            ke=sc_ke,
                        )
                    else:
                        sc_models["DDM_TWO_STAGE"] = {
                            "status": "INVALID",
                            "reason": div_info.get("reason") or "NON_MEANINGFUL_DIVIDEND",
                            "suitability_note": div_info.get("suitability_note"),
                            "intrinsic_value_pkr": None,
                            "trailing_dps": div_info["trailing_dps"],
                            "trailing_yield": div_info["trailing_yield"],
                            "payout_ratio": div_info.get("payout_ratio"),
                            "years_paid_in_last_3": div_info["years_paid_in_last_3"],
                        }

                blend = blend_composite_models(sc_models, base_weights)
                if blend.get("valuation_divergence_warning") and isinstance(blend.get("divergence_details"), dict):
                    nc_ratio = ((cash_total - debt_curr_bs) / mcap) if (mcap and mcap > 0) else None
                    diag = classify_divergence_cause(
                        sector_code=sec.code,
                        div_details=blend["divergence_details"],
                        ke=sc_ke,
                        wacc=sc_wacc,
                        circular_debt_haircut_ps=float(
                            (sc_cd_info or {}).get("haircut_per_share") or blend.get("circular_debt_haircut_per_share") or 0.0
                        ),
                        cyclical_anchors=cyclical_anchors,
                        excluded_models=blend.get("excluded_models"),
                        net_cash_to_mcap=nc_ratio,
                    )
                    if diag:
                        blend["divergence_details"]["category"] = diag["category"]
                        blend["divergence_details"]["explanation"] = diag["explanation"]
                scenario_blends[sc_name] = blend
                if sc_name == "BASE":
                    base_model_outputs = sc_models
                    base_cd_info = sc_cd_info

            base_blend = scenario_blends["BASE"]
            base_iv = base_blend["fair_value"]
            bear_iv = scenario_blends["BEAR"]["fair_value"]
            bull_iv = scenario_blends["BULL"]["fair_value"]

            # Stage 4: Additional independent diagnostics — Bottom-up Beta, EPV, Reverse DCF, Monte Carlo, Confidence Gate
            _sec_unlev_beta = {
                "CEMENT": 0.95, "FERTILIZER": 0.72, "E_AND_P": 0.85, "OMC": 0.88,
                "REFINERY": 1.05, "POWER": 0.70, "AUTOMOBILE_ASSEMBLER": 0.98,
                "TECH_AND_COMM": 1.02, "PHARMA": 0.75, "TEXTILE_COMPOSITE": 0.88,
                "FOOD_AND_P_CARE": 0.72, "ENGINEERING": 0.95, "MISCELLANEOUS": 0.85,
            }.get(sec.code, 0.85)
            de_ratio_val = (debt_curr_bs / te) if (te and te > 0) else 0.0
            bottom_up_beta = None if is_bank else compute_bottom_up_beta(_sec_unlev_beta, de_ratio_val, eff_tax)
            ebit_for_epv = ttm_snap.get("ttm_ebit_pkr") if (has_ttm and ttm_snap.get("ttm_ebit_pkr")) else facts.get("operating_profit_ebit")
            if ebit_for_epv is None and not is_bank:
                ebit_for_epv = facts.get("gross_profit")
            epv_out = (
                {"status": "NOT_APPLICABLE", "reason": "BANK_SECTOR", "intrinsic_value_pkr": None}
                if is_bank
                else compute_epv(ebit_for_epv, eff_tax, wacc, cash_total, debt_curr_bs, minority, shares)
            )
            reverse_dcf_g = (
                None
                if is_bank
                else compute_reverse_dcf_implied_growth(
                    price, base_fcff, wacc, settings.DEFAULT_TERMINAL_GROWTH, cash_total, debt_curr_bs, minority, shares
                )
            )
            monte_carlo_out = (
                None
                if is_bank
                else compute_monte_carlo_dcf(
                    base_fcff, max(-0.06, min(0.16, hist_rev_growth)), wacc, settings.DEFAULT_TERMINAL_GROWTH,
                    cash_total, debt_curr_bs, minority, shares,
                )
            )
            active_model_count = len(base_blend["normalized_weights"])
            val_confidence = (
                "LOW"
                if (
                    base_iv is None
                    or active_model_count < 2
                    or base_blend["valuation_divergence_warning"]
                    or gate_meta.get("valuation_data_warning")
                    or dq_score < 0.60
                )
                else ("MODERATE" if active_model_count == 2 and dq_score < 0.80 else "HIGH")
            )

            # Classification honoring Margin of Safety >= 25%, multi-model convergence, & data quality
            f_score = snap["forensic"].get("piotroski_f_score")
            m_score = snap["forensic"].get("beneish_m_score")
            if base_iv is None or base_iv <= 0:
                classification = "Insufficient Verified Data"
            else:
                mos_base = (base_iv - price) / base_iv
                spread = ((bull_iv - bear_iv) / base_iv) if (bull_iv and bear_iv) else 0.0
                uncertainty_flag = (
                    dq_score < 0.55
                    or active_model_count < 2
                    or spread > 1.35
                    or base_blend["valuation_divergence_warning"]
                    or (f_score is not None and f_score <= 2)
                )
                if uncertainty_flag:
                    classification = "High Uncertainty"
                elif mos_base >= settings.MIN_MARGIN_OF_SAFETY:
                    classification = "Potentially Undervalued"
                elif mos_base <= -0.15:
                    classification = "Potentially Overvalued"
                else:
                    classification = "Approximately Fairly Valued"

            # Persist COMPOSITE for BEAR, BASE, BULL
            for sc_name, blend in scenario_blends.items():
                sc_cfg = scenarios_cfg[sc_name]
                sc_wacc = max(rf, wacc + sc_cfg["wacc_d"]) if wacc is not None else None
                sc_ke = max(rf, ke + sc_cfg["ke_d"])
                sc_iv = blend["fair_value"]
                is_app = sc_iv is not None and sc_iv > 0
                upside = ((sc_iv - price) / price) if (is_app and price > 0) else 0.0
                mos = ((sc_iv - price) / sc_iv) if is_app else -1.0

                comp_models_serialized = {}
                if sc_name == "BASE":
                    for m_name, out in base_model_outputs.items():
                        comp_models_serialized[m_name] = {
                            "weight": blend["normalized_weights"].get(m_name, 0.0),
                            "base_weight": base_weights.get(m_name, 0.0),
                            **out,
                        }

                ttm_summary_payload = {
                    k: ttm_snap.get(k)
                    for k in (
                        "base_period",
                        "latest_bs_period",
                        "ttm_revenue_pkr",
                        "ttm_ebit_pkr",
                        "ttm_ebitda_pkr",
                        "ttm_pat_pkr",
                        "ttm_eps",
                        "ttm_cfo_pkr",
                        "ttm_fcf_pkr",
                        "ttm_pe",
                        "ttm_ev_ebitda",
                        "ttm_roe",
                        "dso_days",
                        "fcf_to_pat_conversion",
                    )
                } if has_ttm else None

                params_payload = {
                    "status": blend["status"],
                    "fair_value": sc_iv,
                    "valuation_data_warning": gate_meta.get("valuation_data_warning"),
                    "basis": snap["basis"],
                    "latest_fiscal_year": snap["latest_yr"],
                    "all_max_fiscal_year": gate_meta.get("all_max_fy"),
                    "base_period": ttm_snap.get("base_period") or f"FY{snap['latest_yr']}",
                    "has_ttm": has_ttm,
                    "ttm_metrics": ttm_summary_payload if sc_name == "BASE" else None,
                    "cyclical_normalization": cyclical_anchors if sc_name == "BASE" else None,
                    "beta_adjusted": beta_adj,
                    "beta_bottom_up": bottom_up_beta,
                    "beta_note": beta_note,
                    "epv_model": epv_out if sc_name == "BASE" else None,
                    "reverse_dcf_implied_growth": reverse_dcf_g if sc_name == "BASE" else None,
                    "monte_carlo": monte_carlo_out if sc_name == "BASE" else None,
                    "valuation_confidence": val_confidence if sc_name == "BASE" else None,
                    "risk_free_rate": rf,
                    "erp": erp,
                    "crp": crp,
                    "kd": round(kd, 5) if kd is not None else None,
                    "wacc_sovereign_floor": round(wacc_sovereign_floor, 5) if not is_bank else None,
                    "wacc_sovereign_floor_applied": wacc_floor_applied,
                    "raw_wacc_pre_floor": round(raw_wacc_pre_floor, 5) if raw_wacc_pre_floor is not None else None,
                    "macro_provenance": macro_provenance if sc_name == "BASE" else None,
                    "effective_tax_rate": round(eff_tax, 4),
                    "tax_rate_source": tax_rate_source,
                    "tax_meta": tax_meta,
                    "scale_anomalies_blocked": len(gate_meta.get("scale_anomaly_blocked") or []),
                    "verified_statement_types_latest": gate_meta.get("verified_statement_types_latest", []),
                    "latest_beneish_m_score": round(float(m_score), 4) if m_score is not None else None,
                    "latest_piotroski_f_score": int(f_score) if f_score is not None else None,
                    "latest_sloan_accrual_ratio": round(float(snap["forensic"]["sloan_accrual_ratio"]), 4) if snap["forensic"].get("sloan_accrual_ratio") is not None else None,
                    "latest_altman_z_prime": round(float(snap["forensic"]["altman_z_prime"]), 4) if snap["forensic"].get("altman_z_prime") is not None else None,
                    "da_scale_anomaly": da_anomaly,
                    "base_fcff_pkr": round(base_fcff, 2) if base_fcff is not None else None,
                    "fcff_breakdown": latest_fcff_info if sc_name == "BASE" else None,
                    "dps_pkr": round(dps, 4) if dps else 0.0,
                    "dividend_guard": div_info if sc_name == "BASE" else None,
                    "base_weights": base_weights,
                    "normalized_weights": blend["normalized_weights"],
                    "disabled_models": disabled_models,
                    "excluded_models": blend["excluded_models"],
                    "unadjusted_fair_value": blend["unadjusted_fair_value"],
                    "circular_debt_haircut_per_share": blend["circular_debt_haircut_per_share"],
                    "adjusted_fair_value": blend["adjusted_fair_value"],
                    "dcf_circular_debt_haircut_per_share": (
                        base_model_outputs.get("DCF_FCFF", {}).get("circular_debt_haircut_per_share", 0.0)
                        if sc_name == "BASE"
                        else None
                    ),
                    "circular_debt_detail": base_cd_info if sc_name == "BASE" else None,
                    "valuation_divergence_warning": blend["valuation_divergence_warning"],
                    "divergence_details": blend["divergence_details"],
                    "component_models": comp_models_serialized if sc_name == "BASE" else None,
                }
                db.add(
                    ValuationRun(
                        company_id=comp.id,
                        model_type="COMPOSITE",
                        scenario=sc_name,
                        methodology_version=METHODOLOGY_VERSION,
                        is_applicable=is_app,
                        data_quality_score=dq_score,
                        intrinsic_value_pkr=round(sc_iv, 2) if is_app else 0.0,
                        current_price_pkr=round(float(price), 2),
                        implied_upside=round(upside, 4),
                        margin_of_safety=round(mos, 4),
                        classification=classification,
                        wacc=round(sc_wacc, 5) if sc_wacc is not None else None,
                        cost_of_equity=round(sc_ke, 5),
                        terminal_growth_rate=sc_cfg["tg"],
                        exit_multiple=round(med_pe, 2),
                        circular_debt_haircut=sc_cfg["haircut"],
                        parameters_json=json.dumps(params_payload),
                        sensitivity_json=json.dumps(sensitivity_grid) if (sc_name == "BASE" and sensitivity_grid) else None,
                        notes=(
                            f"{sec.code} composite valuation ({sc_name}). "
                            f"Gate={gate_meta.get('valuation_data_warning') or 'VERIFIED_LATEST'}. {beta_note}."
                        ),
                    )
                )

            # Persist individual BASE sub-models (including disabled/excluded models with is_applicable=False for full transparency)
            for m_name, out in base_model_outputs.items():
                sub_iv = out.get("intrinsic_value_pkr")
                is_app = out.get("status") == "VALID" and sub_iv is not None and sub_iv > 0
                upside = ((sub_iv - price) / price) if (is_app and price > 0) else 0.0
                mos = ((sub_iv - price) / sub_iv) if is_app else -1.0
                w_norm = base_blend["normalized_weights"].get(m_name, 0.0)
                db.add(
                    ValuationRun(
                        company_id=comp.id,
                        model_type=m_name,
                        scenario="BASE",
                        methodology_version=METHODOLOGY_VERSION,
                        is_applicable=is_app,
                        data_quality_score=dq_score,
                        intrinsic_value_pkr=round(sub_iv, 2) if is_app else 0.0,
                        current_price_pkr=round(float(price), 2),
                        implied_upside=round(upside, 4),
                        margin_of_safety=round(mos, 4),
                        classification=classification,
                        wacc=round(wacc, 5) if (wacc is not None and not is_bank and m_name == "DCF_FCFF") else None,
                        cost_of_equity=round(ke, 5),
                        terminal_growth_rate=settings.DEFAULT_TERMINAL_GROWTH,
                        exit_multiple=round(med_pe, 2) if m_name == "RELATIVE_MULTIPLES" else None,
                        circular_debt_haircut=scenarios_cfg["BASE"]["haircut"] if m_name == "DCF_FCFF" else 0.0,
                        parameters_json=json.dumps({"weight": w_norm, "base_weight": base_weights.get(m_name, 0.0), **out}),
                        sensitivity_json=json.dumps(sensitivity_grid) if (m_name == "DCF_FCFF" and sensitivity_grid and is_app) else None,
                        notes=f"Model {m_name} status={out.get('status')} weight={w_norm:.3f}" + (f" reason={out.get('reason')}" if out.get("reason") else ""),
                    )
                )

            dcf_out = base_model_outputs.get("DCF_FCFF", {})
            summary_list.append(
                {
                    "ticker": ticker,
                    "sector": sec.code,
                    "status": base_blend["status"],
                    "valuation_data_warning": gate_meta.get("valuation_data_warning"),
                    "verified_fy": snap["latest_yr"],
                    "all_max_fy": gate_meta.get("all_max_fy"),
                    "base_period": ttm_snap.get("base_period") or f"FY{snap['latest_yr']}",
                    "has_ttm": has_ttm,
                    "cyclical_years": cyclical_anchors["years_count"] if cyclical_anchors else 0,
                    "cycle_median_ebit_margin": cyclical_anchors["median_ebit_margin"] if cyclical_anchors else None,
                    "basis": snap["basis"],
                    "price_pkr": round(float(price), 2),
                    "bear_intrinsic_pkr": bear_iv,
                    "base_intrinsic_pkr": base_iv,
                    "fair_value": base_iv,
                    "bull_intrinsic_pkr": bull_iv,
                    "unadjusted_fair_value": base_blend["unadjusted_fair_value"],
                    "circular_debt_haircut_per_share": base_blend["circular_debt_haircut_per_share"],
                    "adjusted_fair_value": base_blend["adjusted_fair_value"],
                    "dcf_unadjusted_fair_value": dcf_out.get("unadjusted_fair_value"),
                    "dcf_circular_debt_haircut_per_share": dcf_out.get("circular_debt_haircut_per_share", 0.0) if dcf_out else 0.0,
                    "dcf_adjusted_fair_value": dcf_out.get("adjusted_fair_value"),
                    "scale_anomalies_blocked": len(gate_meta.get("scale_anomaly_blocked") or []),
                    "margin_of_safety": round((base_iv - price) / base_iv, 4) if (base_iv and base_iv > 0) else None,
                    "implied_upside": round((base_iv - price) / price, 4) if (base_iv and base_iv > 0 and price > 0) else None,
                    "wacc": round(wacc, 4) if wacc is not None else None,
                    "ke": round(ke, 4),
                    "effective_tax_rate": round(eff_tax, 4),
                    "tax_rate_source": tax_rate_source,
                    "da_scale_anomaly": da_anomaly,
                    "normalized_weights": base_blend["normalized_weights"],
                    "disabled_models": disabled_models,
                    "excluded_models": base_blend["excluded_models"],
                    "valuation_divergence_warning": base_blend["valuation_divergence_warning"],
                    "divergence_details": base_blend["divergence_details"],
                    "classification": classification,
                    "data_quality_score": dq_score,
                }
            )

        db.commit()
        payload = {
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "methodology_version": METHODOLOGY_VERSION,
            "macro_assumptions": macro,
            "companies": summary_list,
        }
        VALUATION_SUMMARY_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    res = run_valuation_pipeline()
    for r in res["companies"]:
        print(
            f"[{r['ticker']:8s}] status={r['status']:24s} fv={r.get('fair_value')} "
            f"px={r.get('price_pkr')} div_warn={r.get('valuation_divergence_warning')} "
            f"data_warn={r.get('valuation_data_warning')} class={r['classification']}"
        )
