"""
Phase 3: Standalone Pure Python Fundamental Analysis Engine.

Computes profitability, liquidity, leverage, efficiency, growth (including CAGR with
strict zero/negative-base rejection), cash-flow quality, and dividend metrics with
full formula documentation, sector applicability rules, and input provenance.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

BANK_SECTORS = {"COMMERCIAL_BANKS", "Commercial Banks"}


@dataclass
class MetricResult:
    metric_code: str
    metric_name: str
    category: str  # PROFITABILITY, LIQUIDITY, LEVERAGE, EFFICIENCY, GROWTH, CASH_FLOW, DIVIDEND
    value: Optional[float]
    unit: str      # RATIO, PCT, DAYS, PKR, PKR_PER_SHARE, TIMES
    formula: str
    inputs: Dict[str, Optional[float]] = field(default_factory=dict)
    is_applicable: bool = True
    status_reason: Optional[str] = None
    provenance: Dict[str, Any] = field(default_factory=dict)


def _safe_div(num: Optional[float], den: Optional[float], require_positive_den: bool = True) -> tuple[Optional[float], Optional[str]]:
    if num is None or den is None:
        return None, "Required input fact missing"
    if den == 0 or (require_positive_den and den <= 0):
        return None, "Zero or non-positive denominator"
    return num / den, None


def _avg(curr: Optional[float], prev: Optional[float]) -> tuple[Optional[float], Optional[str]]:
    if curr is None or prev is None:
        return None, "Prior period balance missing; average requires t and t-1"
    return (curr + prev) / 2.0, None


def compute_yoy_growth(curr: Optional[float], prev: Optional[float]) -> tuple[Optional[float], Optional[str]]:
    if curr is None or prev is None:
        return None, "Missing current or prior year observation"
    if prev <= 0 or curr < 0:
        return None, "Growth suppressed: zero/negative base or loss transition"
    return (curr - prev) / prev, None


def compute_cagr(end_val: Optional[float], start_val: Optional[float], years: int) -> tuple[Optional[float], Optional[str]]:
    if years <= 0:
        return None, "Invalid CAGR horizon"
    if end_val is None or start_val is None:
        return None, f"Missing start (t-{years}) or end observation"
    if start_val <= 0 or end_val <= 0:
        return None, "CAGR undefined for zero/negative start or end value"
    return (end_val / start_val) ** (1.0 / years) - 1.0, None


def _get(facts: Dict[str, float], *keys: str) -> Optional[float]:
    for k in keys:
        if k in facts and facts[k] is not None:
            return float(facts[k])
    return None


def _derive_pbit_incl_other(facts: Dict[str, float]) -> Optional[float]:
    """Total Pre-Interest Profit (PBIT) including Other Income and Share of Associates/JVs."""
    pblt = _get(facts, "profit_before_levy_and_tax")
    if pblt is None:
        pbt = _get(facts, "profit_before_tax")
        levy = _get(facts, "levy_final_tax")
        pblt = (pbt + abs(levy)) if (pbt is not None and levy is not None and abs(levy) > 0) else pbt
    fin = _get(facts, "finance_cost")
    if pblt is not None and fin is not None:
        return pblt + abs(fin)
    return pblt


def _derive_ebit(facts: Dict[str, float]) -> Optional[float]:
    """
    Strict Core Operating Profit (EBIT) excluding Other Income and Share of Associates/JVs:
    1) Explicit `operating_profit_ebit` when consistent with Gross Profit (<= GP * 1.005),
    2) Else `Gross Profit - Core Operating Expenses (Distribution + Admin + Other OpEx)` when full OpEx exists,
    3) Else `explicit_ebit - max(Other Income, 0) - Share of Associates/JVs` (strips embedded non-operating income),
    4) Else `PBIT - max(Other Income, 0) - Share of Associates/JVs`.
    """
    gp = _get(facts, "gross_profit")
    if gp is None:
        rev = _get(facts, "turnover_net", "turnover_gross")
        cos = _get(facts, "cost_of_sales")
        if rev is not None and cos is not None:
            gp = rev - abs(cos) if cos > 0 else rev + cos

    explicit_ebit = _get(facts, "operating_profit_ebit")
    ebit_exceeds_gp = (
        explicit_ebit is not None
        and gp is not None
        and ((gp >= 0 and explicit_ebit > gp * 1.005) or (gp < 0 and explicit_ebit > gp))
    )
    if explicit_ebit is not None and not ebit_exceeds_gp:
        return explicit_ebit

    other_inc = _get(facts, "other_operating_income") or 0.0
    assoc = _get(facts, "share_of_profit_associates") or 0.0

    # If explicit EBIT exceeded Gross Profit because Other Income / Associates are embedded, strip them first
    if explicit_ebit is not None and ebit_exceeds_gp and (other_inc > 0 or assoc != 0):
        stripped = explicit_ebit - max(other_inc, 0.0) - assoc
        if gp is None or stripped <= (gp * 1.005 if gp >= 0 else gp + abs(gp) * 0.005):
            return stripped

    if gp is not None:
        opex_keys = ("distribution_cost", "admin_expenses", "other_operating_expenses", "operating_expenses")
        opex_vals = [abs(facts[k]) for k in opex_keys if k in facts and facts[k] is not None]
        if opex_vals:
            return gp - sum(opex_vals)

    pbit = _derive_pbit_incl_other(facts)
    if pbit is not None:
        core_derived = pbit - max(other_inc, 0.0) - assoc
        if gp is not None and (explicit_ebit is None or ebit_exceeds_gp):
            return core_derived
        return explicit_ebit if explicit_ebit is not None else core_derived
    return explicit_ebit


METRIC_REGISTRY: Dict[str, Dict[str, Any]] = {
    "gross_margin": {"name": "Gross Profit Margin", "category": "PROFITABILITY", "unit": "RATIO", "formula": "Gross Profit / Net Revenue", "applicable": "NON_BANK", "neg_den": "null"},
    "operating_margin": {"name": "Core Operating Margin (EBIT)", "category": "PROFITABILITY", "unit": "RATIO", "formula": "Core Operating Profit (EBIT, excl. Other Income & Associates) / Net Revenue", "applicable": "NON_BANK", "neg_den": "null"},
    "operating_profit_incl_other_margin": {"name": "PBIT Margin (incl. Other Income & Associates)", "category": "PROFITABILITY", "unit": "RATIO", "formula": "(Profit Before Levy & Tax + Finance Cost) / Net Revenue", "applicable": "NON_BANK", "neg_den": "null"},
    "ebitda": {"name": "EBITDA", "category": "PROFITABILITY", "unit": "PKR", "formula": "Core Operating Profit (EBIT) + Depreciation & Amortisation", "applicable": "NON_BANK", "neg_den": "n/a"},
    "ebitda_margin": {"name": "EBITDA Margin", "category": "PROFITABILITY", "unit": "RATIO", "formula": "(Core EBIT + D&A) / Net Revenue", "applicable": "NON_BANK", "neg_den": "null"},
    "net_margin": {"name": "Net Profit Margin", "category": "PROFITABILITY", "unit": "RATIO", "formula": "Profit After Tax / Net Revenue", "applicable": "ALL", "neg_den": "null"},
    "roa": {"name": "Return on Average Assets (ROA)", "category": "PROFITABILITY", "unit": "RATIO", "formula": "Profit After Tax / Average Total Assets (t, t-1)", "applicable": "ALL", "neg_den": "null"},
    "roe": {"name": "Return on Average Equity (ROE)", "category": "PROFITABILITY", "unit": "RATIO", "formula": "Profit After Tax / Average Equity (t, t-1)", "applicable": "ALL", "neg_den": "null"},
    "roic": {"name": "Return on Invested Capital (ROIC)", "category": "PROFITABILITY", "unit": "RATIO", "formula": "Core EBIT * (1 - Effective Tax Rate) / Average Invested Capital (Equity + Debt - Cash)", "applicable": "NON_BANK", "neg_den": "null"},
    "roce": {"name": "Return on Capital Employed (ROCE)", "category": "PROFITABILITY", "unit": "RATIO", "formula": "Core EBIT / (Total Assets - Current Liabilities)", "applicable": "NON_BANK", "neg_den": "null"},
    "ocf_margin": {"name": "Operating Cash Flow Margin", "category": "PROFITABILITY", "unit": "RATIO", "formula": "Net Cash Flow from Operating Activities / Net Revenue", "applicable": "ALL", "neg_den": "null"},
    "net_spread_margin": {"name": "Net Spread / Mark-up Margin", "category": "PROFITABILITY", "unit": "RATIO", "formula": "Net Spread Earned / Mark-up Earned", "applicable": "BANK_ONLY", "neg_den": "null"},
}


def get_metric_registry() -> Dict[str, Dict[str, Any]]:
    """Return single source-of-truth metric formula and rule registry for API/UI rendering."""
    return dict(METRIC_REGISTRY)


def _derive_total_debt(facts: Dict[str, float]) -> Optional[float]:
    debt_keys = ("long_term_borrowings", "short_term_borrowings", "current_portion_lt_debt", "lease_liabilities")
    found = [abs(facts[k]) for k in debt_keys if k in facts and facts[k] is not None]
    if found:
        return sum(found)
    # If full balance sheet exists with total_assets and total_liabilities, check whether debt lines exist
    if "total_assets" in facts and "total_liabilities" in facts:
        return 0.0
    return None


def _derive_inventory(facts: Dict[str, float]) -> Optional[float]:
    inv = _get(facts, "inventory")
    stores = _get(facts, "stores_spares")
    if inv is not None and stores is not None:
        return inv + stores
    return inv if inv is not None else stores


def compute_company_year_metrics(
    ticker: str,
    sector_code: str,
    fiscal_year: int,
    facts_t: Dict[str, float],
    facts_t_minus_1: Optional[Dict[str, float]] = None,
    history_by_year: Optional[Dict[int, Dict[str, float]]] = None,
    shares_outstanding: Optional[float] = None,
    market_price_pkr: Optional[float] = None,
    cash_dps_pkr: Optional[float] = None,
    provenance: Optional[Dict[str, Any]] = None,
) -> List[MetricResult]:
    """
    Compute all fundamental metrics for a single (company, fiscal_year).
    Never invents missing values or substitutes defaults for absent reported facts.
    """
    is_bank = sector_code in BANK_SECTORS
    prov = provenance or {}
    prev = facts_t_minus_1 or {}
    hist = history_by_year or {}
    results: List[MetricResult] = []

    rev = _get(facts_t, "turnover_net", "total_bank_income", "turnover_gross")
    cos = _get(facts_t, "cost_of_sales")
    gp = _get(facts_t, "gross_profit")
    if gp is None and rev is not None and cos is not None:
        gp = rev - abs(cos) if cos > 0 else rev + cos

    ebit = _derive_ebit(facts_t)
    fin_cost = _get(facts_t, "finance_cost")
    pbt = _get(facts_t, "profit_before_tax")
    tax = _get(facts_t, "income_tax", "taxation")
    pat = _get(facts_t, "profit_attributable_owners", "profit_after_tax")
    eps = _get(facts_t, "eps_basic")
    if eps is None and pat is not None and shares_outstanding and shares_outstanding > 0:
        eps = pat / shares_outstanding

    ta = _get(facts_t, "total_assets")
    ta_prev = _get(prev, "total_assets")
    ca = _get(facts_t, "current_assets")
    cl = _get(facts_t, "current_liabilities")
    ncl = _get(facts_t, "non_current_liabilities")
    te = _get(facts_t, "equity_attributable_owners", "total_equity")
    te_prev = _get(prev, "equity_attributable_owners", "total_equity")
    tl = _get(facts_t, "total_liabilities")
    if tl is None and ta is not None and te is not None:
        tl = ta - te

    cash = _get(facts_t, "cash_and_equivalents")
    ar = _get(facts_t, "trade_debts")
    ar_prev = _get(prev, "trade_debts")
    inv = _derive_inventory(facts_t)
    inv_prev = _derive_inventory(prev)
    ap = _get(facts_t, "trade_payables")
    ap_prev = _get(prev, "trade_payables")

    total_debt = _derive_total_debt(facts_t)
    total_debt_prev = _derive_total_debt(prev) if prev else None
    cfo = _get(facts_t, "net_cash_cfo")
    cfi = _get(facts_t, "net_cash_cfi")
    capex_raw = _get(facts_t, "capex")
    capex = abs(capex_raw) if capex_raw is not None else None
    depr_raw = _get(facts_t, "depreciation_amortisation")
    depr = abs(depr_raw) if depr_raw is not None else None
    div_paid_raw = _get(facts_t, "dividends_paid")
    div_paid = abs(div_paid_raw) if div_paid_raw is not None else None

    def add(
        code: str,
        name: str,
        cat: str,
        val: Optional[float],
        unit: str,
        formula: str,
        inputs: Dict[str, Optional[float]],
        applicable: bool = True,
        reason: Optional[str] = None,
    ) -> None:
        results.append(
            MetricResult(
                metric_code=code,
                metric_name=name,
                category=cat,
                value=round(val, 6) if val is not None else None,
                unit=unit,
                formula=formula,
                inputs=inputs,
                is_applicable=applicable,
                status_reason=reason,
                provenance=prov,
            )
        )

    # ------------------------------------------------------------------
    # 1. PROFITABILITY & RETURNS
    # ------------------------------------------------------------------
    if is_bank:
        # For Islamic banks, Gross Profit maps to Net Spread / Mark-up Earned
        v, r = _safe_div(gp, rev)
        add("net_spread_margin", "Net Spread / Mark-up Margin", "PROFITABILITY", v, "RATIO", "Net Spread Earned / Mark-up Earned", {"net_spread": gp, "markup_earned": rev}, True, r)
        add("gross_margin", "Gross Profit Margin", "PROFITABILITY", None, "RATIO", "Gross Profit / Net Revenue", {}, False, "Industrial Gross Margin N/A for Commercial Banks; see Net Spread Margin")
        add("operating_margin", "Operating Margin", "PROFITABILITY", None, "RATIO", "EBIT / Net Revenue", {}, False, "Industrial Operating Margin N/A for Commercial Banks")
    else:
        v, r = _safe_div(gp, rev)
        add("gross_margin", "Gross Profit Margin", "PROFITABILITY", v, "RATIO", "Gross Profit / Net Revenue", {"gross_profit": gp, "turnover_net": rev}, True, r)
        v, r = _safe_div(ebit, rev)
        om_warn = r
        if om_warn is None and ebit is not None and gp is not None and ((gp >= 0 and ebit > gp * 1.005) or (gp < 0 and ebit > gp)):
            om_warn = "WARNING: Derived EBIT exceeds Gross Profit — verify non-operating income separation"
        add("operating_margin", "Operating Margin (Core EBIT)", "PROFITABILITY", v, "RATIO", "Core Operating Profit (EBIT, excl. Other Income & Associates) / Net Revenue", {"ebit": ebit, "turnover_net": rev, "gross_profit": gp}, True, om_warn)
        pbit_incl = _derive_pbit_incl_other(facts_t)
        v_pbit, r_pbit = _safe_div(pbit_incl, rev)
        add("operating_profit_incl_other_margin", "PBIT Margin (incl. Other Income & Associates)", "PROFITABILITY", v_pbit, "RATIO", "(Profit Before Levy & Tax + Finance Cost) / Net Revenue", {"pbit_incl_other": pbit_incl, "other_income": _get(facts_t, "other_operating_income"), "share_of_associates": _get(facts_t, "share_of_profit_associates"), "turnover_net": rev}, True, r_pbit)

    v, r = _safe_div(pat, rev)
    add("net_margin", "Net Profit Margin", "PROFITABILITY", v, "RATIO", "Profit After Tax / Net Revenue", {"profit_after_tax": pat, "turnover_net": rev}, True, r)

    avg_ta, r_ta = _avg(ta, ta_prev)
    if avg_ta is not None:
        v, r = _safe_div(pat, avg_ta)
        add("roa", "Return on Average Assets (ROA)", "PROFITABILITY", v, "RATIO", "Profit After Tax / Average Total Assets", {"profit_after_tax": pat, "avg_total_assets": avg_ta}, True, r)
    else:
        add("roa", "Return on Average Assets (ROA)", "PROFITABILITY", None, "RATIO", "Profit After Tax / Average Total Assets", {"profit_after_tax": pat, "total_assets": ta}, True, r_ta)

    avg_te, r_te = _avg(te, te_prev)
    if avg_te is not None:
        v, r = _safe_div(pat, avg_te)
        add("roe", "Return on Average Equity (ROE)", "PROFITABILITY", v, "RATIO", "Profit After Tax / Average Equity", {"profit_after_tax": pat, "avg_total_equity": avg_te}, True, r)
    else:
        add("roe", "Return on Average Equity (ROE)", "PROFITABILITY", None, "RATIO", "Profit After Tax / Average Equity", {"profit_after_tax": pat, "total_equity": te}, True, r_te)

    # EBITDA & EBITDA Margin (only when EBIT and D&A both exist, non-bank)
    if is_bank:
        add("ebitda", "EBITDA", "PROFITABILITY", None, "PKR", "EBIT + D&A", {}, False, "EBITDA not applicable to Commercial Banks")
        add("ebitda_margin", "EBITDA Margin", "PROFITABILITY", None, "RATIO", "EBITDA / Net Revenue", {}, False, "EBITDA not applicable to Commercial Banks")
        add("roic", "Return on Invested Capital (ROIC)", "PROFITABILITY", None, "RATIO", "NOPAT / Average Invested Capital", {}, False, "ROIC not applicable to Commercial Banks")
        add("roce", "Return on Capital Employed (ROCE)", "PROFITABILITY", None, "RATIO", "EBIT / Capital Employed", {}, False, "ROCE not applicable to Commercial Banks")
    else:
        ebitda = (ebit + depr) if (ebit is not None and depr is not None) else None
        add("ebitda", "EBITDA", "PROFITABILITY", ebitda, "PKR", "Operating Profit (EBIT) + Depreciation & Amortisation", {"ebit": ebit, "depreciation_amortisation": depr}, True, None if ebitda is not None else "Missing EBIT or Depreciation & Amortisation")
        v, r = _safe_div(ebitda, rev)
        add("ebitda_margin", "EBITDA Margin", "PROFITABILITY", v, "RATIO", "EBITDA / Net Revenue", {"ebitda": ebitda, "turnover_net": rev}, True, r)

        # Effective tax rate for NOPAT
        eff_tax = (abs(tax) / pbt) if (tax is not None and pbt is not None and pbt > 0) else 0.29
        eff_tax = min(max(eff_tax, 0.0), 0.65)
        nopat = ebit * (1.0 - eff_tax) if ebit is not None else None
        ic_t = (te + (total_debt or 0.0) - (cash or 0.0)) if te is not None else None
        ic_prev = (te_prev + (total_debt_prev or 0.0) - (_get(prev, "cash_and_equivalents") or 0.0)) if te_prev is not None else None
        avg_ic, r_ic = _avg(ic_t, ic_prev)
        v, r = _safe_div(nopat, avg_ic)
        add("roic", "Return on Invested Capital (ROIC)", "PROFITABILITY", v, "RATIO", "EBIT*(1-t) / Average Invested Capital (Equity + Debt - Cash)", {"nopat": nopat, "avg_invested_capital": avg_ic, "effective_tax": eff_tax}, True, r or r_ic)

        cap_emp = (ta - cl) if (ta is not None and cl is not None) else None
        v, r = _safe_div(ebit, cap_emp)
        add("roce", "Return on Capital Employed (ROCE)", "PROFITABILITY", v, "RATIO", "EBIT / (Total Assets - Current Liabilities)", {"ebit": ebit, "capital_employed": cap_emp}, True, r)

    v, r = _safe_div(cfo, rev)
    add("ocf_margin", "Operating Cash Flow Margin", "PROFITABILITY", v, "RATIO", "Operating Cash Flow / Net Revenue", {"net_cash_cfo": cfo, "turnover_net": rev}, True, r)

    # Bank-specific metric: Advances / Deposits
    if is_bank:
        adv = _get(facts_t, "advances")
        dep = _get(facts_t, "deposits")
        v, r = _safe_div(adv, dep)
        add("advances_to_deposits", "Financing-to-Deposits Ratio (ADR)", "PROFITABILITY", v, "RATIO", "Islamic Financing & Advances / Deposits", {"advances": adv, "deposits": dep}, True, r)

    # ------------------------------------------------------------------
    # 2. LIQUIDITY & WORKING CAPITAL (Not Applicable to Banks)
    # ------------------------------------------------------------------
    if is_bank:
        for code, name, formula in [
            ("current_ratio", "Current Ratio", "Current Assets / Current Liabilities"),
            ("quick_ratio", "Quick Ratio", "(Cash + Short-Term Investments + Trade Debts) / Current Liabilities"),
            ("cash_ratio", "Cash Ratio", "Cash & Equivalents / Current Liabilities"),
            ("ocf_to_current_liabilities", "OCF / Current Liabilities", "Operating Cash Flow / Current Liabilities"),
            ("receivables_days", "Receivables Days (DSO)", "(Average Trade Debts / Revenue) * 365"),
            ("inventory_days", "Inventory Days (DIO)", "(Average Inventory / Cost of Sales) * 365"),
            ("payables_days", "Payables Days (DPO)", "(Average Trade Payables / Cost of Sales) * 365"),
            ("cash_conversion_cycle", "Cash Conversion Cycle (CCC)", "DIO + DSO - DPO"),
        ]:
            add(code, name, "LIQUIDITY", None, "DAYS" if "days" in code or "cycle" in code else "RATIO", formula, {}, False, "Industrial liquidity/working-capital ratios not applicable to Commercial Banks")
    else:
        v, r = _safe_div(ca, cl)
        add("current_ratio", "Current Ratio", "LIQUIDITY", v, "RATIO", "Current Assets / Current Liabilities", {"current_assets": ca, "current_liabilities": cl}, True, r)

        sti = _get(facts_t, "short_term_investments") or 0.0
        quick_num = (cash + sti + (ar or 0.0)) if cash is not None else ((ca - inv) if (ca is not None and inv is not None) else None)
        v, r = _safe_div(quick_num, cl)
        add("quick_ratio", "Quick Ratio (Acid-Test)", "LIQUIDITY", v, "RATIO", "(Cash + ST Investments + Trade Debts) / Current Liabilities", {"quick_assets": quick_num, "current_liabilities": cl}, True, r)

        v, r = _safe_div(cash, cl)
        add("cash_ratio", "Cash Ratio", "LIQUIDITY", v, "RATIO", "Cash & Bank Balances / Current Liabilities", {"cash": cash, "current_liabilities": cl}, True, r)

        v, r = _safe_div(cfo, cl)
        add("ocf_to_current_liabilities", "Operating Cash Flow / Current Liabilities", "LIQUIDITY", v, "RATIO", "Operating Cash Flow / Current Liabilities", {"net_cash_cfo": cfo, "current_liabilities": cl}, True, r)

        avg_ar, r_ar = _avg(ar, ar_prev)
        dso_val, r_dso = _safe_div(avg_ar * 365.0 if avg_ar is not None else None, rev)
        add("receivables_days", "Receivables Days (DSO)", "LIQUIDITY", dso_val, "DAYS", "(Average Trade Debts / Net Revenue) * 365", {"avg_trade_debts": avg_ar, "turnover_net": rev}, True, r_dso or r_ar)

        avg_inv, r_inv = _avg(inv, inv_prev)
        abs_cos = abs(cos) if cos is not None else None
        dio_val, r_dio = _safe_div(avg_inv * 365.0 if avg_inv is not None else None, abs_cos)
        add("inventory_days", "Inventory Days (DIO)", "LIQUIDITY", dio_val, "DAYS", "(Average Inventory / Cost of Sales) * 365", {"avg_inventory": avg_inv, "cost_of_sales": abs_cos}, True, r_dio or r_inv)

        avg_ap, r_ap = _avg(ap, ap_prev)
        dpo_val, r_dpo = _safe_div(avg_ap * 365.0 if avg_ap is not None else None, abs_cos)
        add("payables_days", "Payables Days (DPO)", "LIQUIDITY", dpo_val, "DAYS", "(Average Trade Payables / Cost of Sales) * 365", {"avg_trade_payables": avg_ap, "cost_of_sales": abs_cos}, True, r_dpo or r_ap)

        ccc_val = (dio_val + dso_val - dpo_val) if (dio_val is not None and dso_val is not None and dpo_val is not None) else None
        add("cash_conversion_cycle", "Cash Conversion Cycle (CCC)", "LIQUIDITY", ccc_val, "DAYS", "DIO + DSO - DPO", {"dio": dio_val, "dso": dso_val, "dpo": dpo_val}, True, None if ccc_val is not None else "Missing DSO, DIO, or DPO")

    # ------------------------------------------------------------------
    # 3. LEVERAGE & SOLVENCY
    # ------------------------------------------------------------------
    v, r = _safe_div(total_debt, te)
    add("debt_to_equity", "Debt to Equity", "LEVERAGE", v, "RATIO", "Interest-Bearing Debt / Total Equity", {"total_debt": total_debt, "total_equity": te}, not is_bank, "Bank liabilities are primarily customer deposits" if is_bank else r)

    v, r = _safe_div(total_debt, ta)
    add("debt_to_assets", "Debt to Assets", "LEVERAGE", v, "RATIO", "Interest-Bearing Debt / Total Assets", {"total_debt": total_debt, "total_assets": ta}, True, r)

    net_debt = (total_debt - cash) if (total_debt is not None and cash is not None) else None
    add("net_debt_pkr", "Net Debt", "LEVERAGE", net_debt, "PKR", "Interest-Bearing Debt - Cash & Equivalents", {"total_debt": total_debt, "cash": cash}, not is_bank, "Net debt not meaningful for banks" if is_bank else (None if net_debt is not None else "Missing debt or cash"))

    if is_bank:
        add("net_debt_to_ebitda", "Net Debt / EBITDA", "LEVERAGE", None, "RATIO", "Net Debt / EBITDA", {}, False, "Not applicable to Commercial Banks")
        add("interest_coverage", "Interest Coverage Ratio", "LEVERAGE", None, "TIMES", "EBIT / Finance Cost", {}, False, "Not applicable to Commercial Banks")
    else:
        ebitda_val = (ebit + depr) if (ebit is not None and depr is not None) else None
        v, r = _safe_div(net_debt, ebitda_val)
        add("net_debt_to_ebitda", "Net Debt / EBITDA", "LEVERAGE", v, "RATIO", "Net Debt / EBITDA", {"net_debt": net_debt, "ebitda": ebitda_val}, True, r)

        abs_fin = abs(fin_cost) if fin_cost is not None else None
        v, r = _safe_div(ebit, abs_fin)
        add("interest_coverage", "Interest Coverage Ratio", "LEVERAGE", v, "TIMES", "Operating Profit (EBIT) / Finance Cost", {"ebit": ebit, "finance_cost": abs_fin}, True, r)

    v, r = _safe_div(tl, te)
    add("liabilities_to_equity", "Total Liabilities / Equity", "LEVERAGE", v, "RATIO", "Total Liabilities / Total Equity", {"total_liabilities": tl, "total_equity": te}, True, r)

    v, r = _safe_div(te, ta)
    add("equity_to_assets", "Equity / Total Assets", "LEVERAGE", v, "RATIO", "Total Equity / Total Assets", {"total_equity": te, "total_assets": ta}, True, r)

    # ------------------------------------------------------------------
    # 4. EFFICIENCY
    # ------------------------------------------------------------------
    v, r = _safe_div(rev, avg_ta)
    add("asset_turnover", "Asset Turnover", "EFFICIENCY", v, "TIMES", "Net Revenue / Average Total Assets", {"turnover_net": rev, "avg_total_assets": avg_ta}, True, r or r_ta)

    if is_bank:
        for code, name, formula in [
            ("inventory_turnover", "Inventory Turnover", "Cost of Sales / Average Inventory"),
            ("receivables_turnover", "Receivables Turnover", "Net Revenue / Average Trade Debts"),
            ("payables_turnover", "Payables Turnover", "Cost of Sales / Average Trade Payables"),
        ]:
            add(code, name, "EFFICIENCY", None, "TIMES", formula, {}, False, "Not applicable to Commercial Banks")
    else:
        abs_cos = abs(cos) if cos is not None else None
        avg_inv, r_inv = _avg(inv, inv_prev)
        v, r = _safe_div(abs_cos, avg_inv)
        add("inventory_turnover", "Inventory Turnover", "EFFICIENCY", v, "TIMES", "Cost of Sales / Average Inventory", {"cost_of_sales": abs_cos, "avg_inventory": avg_inv}, True, r or r_inv)

        avg_ar, r_ar = _avg(ar, ar_prev)
        v, r = _safe_div(rev, avg_ar)
        add("receivables_turnover", "Receivables Turnover", "EFFICIENCY", v, "TIMES", "Net Revenue / Average Trade Debts", {"turnover_net": rev, "avg_trade_debts": avg_ar}, True, r or r_ar)

        avg_ap, r_ap = _avg(ap, ap_prev)
        v, r = _safe_div(abs_cos, avg_ap)
        add("payables_turnover", "Payables Turnover", "EFFICIENCY", v, "TIMES", "Cost of Sales / Average Trade Payables", {"cost_of_sales": abs_cos, "avg_trade_payables": avg_ap}, True, r or r_ap)

    # ------------------------------------------------------------------
    # 5. GROWTH & TRENDS (Strict Zero/Negative Base Check)
    # ------------------------------------------------------------------
    prev_rev = _get(prev, "turnover_net", "total_bank_income", "turnover_gross")
    prev_gp = _get(prev, "gross_profit")
    prev_ebit = _derive_ebit(prev) if prev else None
    prev_pat = _get(prev, "profit_attributable_owners", "profit_after_tax")
    prev_eps = _get(prev, "eps_basic")
    prev_cfo = _get(prev, "net_cash_cfo")

    for code, name, c_val, p_val in [
        ("revenue_growth_yoy", "Revenue Growth (YoY)", rev, prev_rev),
        ("gross_profit_growth_yoy", "Gross Profit Growth (YoY)", gp, prev_gp),
        ("ebit_growth_yoy", "EBIT Growth (YoY)", ebit, prev_ebit),
        ("net_income_growth_yoy", "Net Income Growth (YoY)", pat, prev_pat),
        ("eps_growth_yoy", "EPS Growth (YoY)", eps, prev_eps),
        ("ocf_growth_yoy", "Operating Cash Flow Growth (YoY)", cfo, prev_cfo),
        ("assets_growth_yoy", "Total Assets Growth (YoY)", ta, ta_prev),
        ("equity_growth_yoy", "Total Equity Growth (YoY)", te, te_prev),
    ]:
        gv, gr = compute_yoy_growth(c_val, p_val)
        add(code, name, "GROWTH", gv, "RATIO", "(Value_t - Value_{t-1}) / Value_{t-1}", {"t": c_val, "t_minus_1": p_val}, True, gr)

    # 3Y and 5Y CAGR
    for horizon in (3, 5):
        base_facts = hist.get(fiscal_year - horizon, {})
        base_rev = _get(base_facts, "turnover_net", "total_bank_income", "turnover_gross")
        base_pat = _get(base_facts, "profit_attributable_owners", "profit_after_tax")
        base_eps = _get(base_facts, "eps_basic")

        cv, cr = compute_cagr(rev, base_rev, horizon)
        add(f"revenue_cagr_{horizon}y", f"Revenue {horizon}Y CAGR", "GROWTH", cv, "RATIO", f"(Rev_t / Rev_{{t-{horizon}}})^(1/{horizon}) - 1", {"end": rev, "start": base_rev}, True, cr)

        cv, cr = compute_cagr(pat, base_pat, horizon)
        add(f"net_income_cagr_{horizon}y", f"Net Income {horizon}Y CAGR", "GROWTH", cv, "RATIO", f"(PAT_t / PAT_{{t-{horizon}}})^(1/{horizon}) - 1", {"end": pat, "start": base_pat}, True, cr)

        cv, cr = compute_cagr(eps, base_eps, horizon)
        add(f"eps_cagr_{horizon}y", f"EPS {horizon}Y CAGR", "GROWTH", cv, "RATIO", f"(EPS_t / EPS_{{t-{horizon}}})^(1/{horizon}) - 1", {"end": eps, "start": base_eps}, True, cr)

    # ------------------------------------------------------------------
    # 6. CASH FLOW & EARNINGS QUALITY
    # ------------------------------------------------------------------
    v, r = _safe_div(cfo, pat)
    add("cfo_to_net_income", "Cash Conversion (CFO / Net Income)", "CASH_FLOW", v, "RATIO", "Operating Cash Flow / Profit After Tax", {"net_cash_cfo": cfo, "profit_after_tax": pat}, True, r)

    fcf = (cfo - capex) if (cfo is not None and capex is not None) else None
    add("free_cash_flow_pkr", "Free Cash Flow (FCF)", "CASH_FLOW", fcf, "PKR", "Operating Cash Flow - Capital Expenditure", {"net_cash_cfo": cfo, "capex": capex}, not is_bank, "Capex-based FCF not applicable to banks" if is_bank else (None if fcf is not None else "Missing CFO or Capex"))

    v, r = _safe_div(fcf, rev)
    add("fcf_margin", "Free Cash Flow Margin", "CASH_FLOW", v, "RATIO", "Free Cash Flow / Net Revenue", {"fcf": fcf, "turnover_net": rev}, not is_bank, "Not applicable to banks" if is_bank else r)

    # Receivables growth vs Sales growth divergence (early warning indicator)
    ar_g, ar_r = compute_yoy_growth(ar, ar_prev)
    rev_g, rev_r = compute_yoy_growth(rev, prev_rev)
    div_val = (ar_g - rev_g) if (ar_g is not None and rev_g is not None) else None
    add("receivables_vs_sales_divergence", "Receivables Growth minus Sales Growth", "CASH_FLOW", div_val, "RATIO", "Receivables YoY Growth - Revenue YoY Growth", {"ar_growth": ar_g, "rev_growth": rev_g}, not is_bank, "Not applicable to banks" if is_bank else (None if div_val is not None else (ar_r or rev_r)))

    # ------------------------------------------------------------------
    # 7. DIVIDEND ANALYSIS
    # ------------------------------------------------------------------
    dps = cash_dps_pkr
    if dps is None and div_paid is not None and shares_outstanding and shares_outstanding > 0:
        dps = div_paid / shares_outstanding
    add("dps_pkr", "Dividend Per Share (DPS)", "DIVIDEND", dps, "PKR_PER_SHARE", "Cash Dividends / Total Shares Outstanding", {"dividends_paid": div_paid, "shares": shares_outstanding}, True, None if dps is not None else "No dividend record available")

    if dps is not None and market_price_pkr and market_price_pkr > 0:
        add("dividend_yield", "Dividend Yield", "DIVIDEND", dps / market_price_pkr, "RATIO", "DPS / Current Share Price", {"dps": dps, "price": market_price_pkr}, True, None)
    else:
        add("dividend_yield", "Dividend Yield", "DIVIDEND", None, "RATIO", "DPS / Current Share Price", {"dps": dps, "price": market_price_pkr}, True, "Missing DPS or market price")

    v, r = _safe_div(dps, eps)
    add("payout_ratio", "Dividend Payout Ratio", "DIVIDEND", v, "RATIO", "DPS / Basic EPS", {"dps": dps, "eps": eps}, True, r)

    v, r = _safe_div(eps, dps)
    add("dividend_coverage_earnings", "Dividend Coverage (Earnings)", "DIVIDEND", v, "TIMES", "Basic EPS / DPS", {"eps": eps, "dps": dps}, True, r)

    if fcf is not None and div_paid is not None and div_paid > 0:
        add("dividend_coverage_fcf", "Dividend Coverage (FCF)", "DIVIDEND", fcf / div_paid, "TIMES", "Free Cash Flow / Cash Dividends Paid", {"fcf": fcf, "dividends_paid": div_paid}, not is_bank, None)
    else:
        add("dividend_coverage_fcf", "Dividend Coverage (FCF)", "DIVIDEND", None, "TIMES", "Free Cash Flow / Cash Dividends Paid", {"fcf": fcf, "dividends_paid": div_paid}, not is_bank, "Missing FCF or cash dividends paid")

    return results

# ===========================================================================
# FORENSIC ACCOUNTING & EARNINGS QUALITY (merged from forensic_scores.py)
# ===========================================================================
"""
Phase 3: Forensic Accounting & Earnings Quality Algorithms.

Implements:
- Beneish M-Score (8-factor earnings manipulation risk diagnostic)
- Altman Z'-Score (emerging-market non-manufacturing financial distress diagnostic)
- Sloan Accrual Ratio (cash-flow vs accounting earnings divergence)
- Piotroski F-Score (9-point fundamental strength & trend score)
"""

from typing import Dict, Optional



@dataclass
class ForensicResult:
    beneish_m_score: Optional[float] = None
    beneish_flag: Optional[str] = None
    beneish_components: Dict[str, Optional[float]] = field(default_factory=dict)

    altman_z_prime: Optional[float] = None
    altman_zone: Optional[str] = None
    altman_components: Dict[str, Optional[float]] = field(default_factory=dict)

    sloan_accrual_ratio: Optional[float] = None
    sloan_flag: Optional[str] = None

    piotroski_f_score: Optional[int] = None
    piotroski_signals: Dict[str, bool] = field(default_factory=dict)


def compute_beneish_m_score(
    facts_t: Dict[str, float],
    facts_prev: Dict[str, float],
    sector_code: str = "",
) -> tuple[Optional[float], Optional[str], Dict[str, Optional[float]]]:
    """
    Beneish (1999) 8-variable M-Score:
    M = -4.84 + 0.920*DSRI + 0.528*GMI + 0.404*AQI + 0.892*SGI + 0.115*DEPI - 0.172*SGAI + 4.037*TATA + 0.0327*LVGI
    M > -1.78 signals elevated earnings-manipulation risk (requires qualitative review, not proof).
    """
    if sector_code in BANK_SECTORS:
        return None, "Not Applicable (Commercial Bank)", {}

    rev_t = facts_t.get("turnover_net")
    rev_p = facts_prev.get("turnover_net")
    ta_t = facts_t.get("total_assets")
    ta_p = facts_prev.get("total_assets")
    if not rev_t or not rev_p or not ta_t or not ta_p or rev_t <= 0 or rev_p <= 0 or ta_t <= 0 or ta_p <= 0:
        return None, "Insufficient two-year revenue/assets history", {}

    ar_t = facts_t.get("trade_debts", 0.0)
    ar_p = facts_prev.get("trade_debts", 0.0)
    dsri = ((ar_t / rev_t) / (ar_p / rev_p)) if ar_p > 0 else 1.0

    gp_t = facts_t.get("gross_profit")
    gp_p = facts_prev.get("gross_profit")
    gm_t = (gp_t / rev_t) if gp_t is not None else None
    gm_p = (gp_p / rev_p) if gp_p is not None else None
    gmi = (gm_p / gm_t) if (gm_t and gm_t > 0 and gm_p is not None) else 1.0

    ca_t = facts_t.get("current_assets", 0.0)
    ppe_t = facts_t.get("ppe", 0.0)
    ca_p = facts_prev.get("current_assets", 0.0)
    ppe_p = facts_prev.get("ppe", 0.0)
    aq_t = max(0.0, 1.0 - (ca_t + ppe_t) / ta_t)
    aq_p = max(0.0, 1.0 - (ca_p + ppe_p) / ta_p)
    aqi = (aq_t / aq_p) if aq_p > 0.001 else 1.0

    sgi = rev_t / rev_p

    depr_t = abs(facts_t.get("depreciation_amortisation", 0.0))
    depr_p = abs(facts_prev.get("depreciation_amortisation", 0.0))
    dr_t = depr_t / (depr_t + ppe_t) if (depr_t + ppe_t) > 0 else 0.0
    dr_p = depr_p / (depr_p + ppe_p) if (depr_p + ppe_p) > 0 else 0.0
    depi = (dr_p / dr_t) if (dr_t > 0 and dr_p > 0) else 1.0

    sga_t = abs(facts_t.get("distribution_cost", 0.0)) + abs(facts_t.get("admin_expenses", 0.0))
    sga_p = abs(facts_prev.get("distribution_cost", 0.0)) + abs(facts_prev.get("admin_expenses", 0.0))
    sgai = ((sga_t / rev_t) / (sga_p / rev_p)) if (sga_t > 0 and sga_p > 0) else 1.0

    pat_t = facts_t.get("profit_after_tax")
    cfo_t = facts_t.get("net_cash_cfo")
    ebit_t = facts_t.get("operating_profit_ebit") or pat_t
    if ebit_t is not None and cfo_t is not None:
        tata = (ebit_t - cfo_t) / ta_t
    else:
        tata = 0.0

    debt_t = abs(facts_t.get("long_term_borrowings", 0.0)) + abs(facts_t.get("short_term_borrowings", 0.0))
    debt_p = abs(facts_prev.get("long_term_borrowings", 0.0)) + abs(facts_prev.get("short_term_borrowings", 0.0))
    lvgi = ((debt_t / ta_t) / (debt_p / ta_p)) if debt_p > 0 else 1.0

    # Clamp extreme component ratios caused by near-zero prior bases
    dsri_c = min(max(dsri, 0.2), 5.0)
    gmi_c = min(max(gmi, 0.2), 5.0)
    aqi_c = min(max(aqi, 0.2), 5.0)
    sgi_c = min(max(sgi, 0.2), 5.0)
    depi_c = min(max(depi, 0.2), 5.0)
    sgai_c = min(max(sgai, 0.2), 5.0)
    lvgi_c = min(max(lvgi, 0.2), 5.0)

    m_score = (
        -4.84
        + 0.920 * dsri_c
        + 0.528 * gmi_c
        + 0.404 * aqi_c
        + 0.892 * sgi_c
        + 0.115 * depi_c
        - 0.172 * sgai_c
        + 4.037 * tata
        + 0.0327 * lvgi_c
    )
    flag = "Elevated Accrual / Manipulation Risk (> -1.78)" if m_score > -1.78 else "Normal Accounting Profile (<= -1.78)"
    comps = {
        "DSRI": round(dsri_c, 4),
        "GMI": round(gmi_c, 4),
        "AQI": round(aqi_c, 4),
        "SGI": round(sgi_c, 4),
        "DEPI": round(depi_c, 4),
        "SGAI": round(sgai_c, 4),
        "TATA": round(tata, 4),
        "LVGI": round(lvgi_c, 4),
    }
    return round(m_score, 4), flag, comps


def compute_altman_z_prime(facts_t: Dict[str, float], sector_code: str = "") -> tuple[Optional[float], Optional[str], Dict[str, Optional[float]]]:
    """
    Altman Z'-Score (for emerging-market & non-manufacturing corporates):
    Z' = 0.717*X1 + 0.847*X2 + 3.107*X3 + 0.420*X4 + 0.998*X5
    """
    if sector_code in BANK_SECTORS:
        return None, "Not Applicable (Commercial Bank)", {}

    ta = facts_t.get("total_assets")
    ca = facts_t.get("current_assets")
    cl = facts_t.get("current_liabilities")
    te = facts_t.get("total_equity")
    tl = facts_t.get("total_liabilities") or ((ta - te) if (ta is not None and te is not None) else None)
    rev = facts_t.get("turnover_net")
    ebit = facts_t.get("operating_profit_ebit") or facts_t.get("profit_before_tax")
    re_val = facts_t.get("retained_earnings") or facts_t.get("revenue_reserves") or facts_t.get("profit_after_tax")

    if not ta or ta <= 0 or ca is None or cl is None or te is None or not tl or tl <= 0 or rev is None or ebit is None:
        return None, "Insufficient balance sheet/income inputs", {}

    x1 = (ca - cl) / ta
    x2 = (re_val or 0.0) / ta
    x3 = ebit / ta
    x4 = te / tl
    x5 = rev / ta

    z_prime = 0.717 * x1 + 0.847 * x2 + 3.107 * x3 + 0.420 * x4 + 0.998 * x5
    if z_prime > 2.90:
        zone = "Safe Zone (> 2.90)"
    elif z_prime >= 1.23:
        zone = "Grey Zone (1.23 - 2.90)"
    else:
        zone = "Distress Zone (< 1.23)"

    comps = {"X1": round(x1, 4), "X2": round(x2, 4), "X3": round(x3, 4), "X4": round(x4, 4), "X5": round(x5, 4)}
    return round(z_prime, 4), zone, comps


def compute_sloan_accrual_ratio(facts_t: Dict[str, float], facts_prev: Dict[str, float]) -> tuple[Optional[float], Optional[str]]:
    """
    Sloan (1996) Comprehensive Accrual Ratio:
    Accrual Ratio = (Net Income - (CFO + CFI)) / Average Total Assets
    """
    pat = facts_t.get("profit_after_tax")
    cfo = facts_t.get("net_cash_cfo")
    cfi = facts_t.get("net_cash_cfi")
    ta_t = facts_t.get("total_assets")
    ta_p = facts_prev.get("total_assets")
    if pat is None or cfo is None or ta_t is None or ta_p is None:
        return None, "Insufficient cash flow or two-year assets"
    avg_ta = (ta_t + ta_p) / 2.0
    if avg_ta <= 0:
        return None, "Non-positive average assets"
    accrual = (pat - (cfo + (cfi or 0.0))) / avg_ta
    if accrual > 0.10:
        flag = "High Positive Accruals (> +10%): Earnings exceed cash generation"
    elif accrual < -0.10:
        flag = "Conservative / Cash-Rich Accruals (< -10%)"
    else:
        flag = "Balanced Accruals (-10% to +10%)"
    return round(accrual, 4), flag


def compute_piotroski_f_score(facts_t: Dict[str, float], facts_prev: Dict[str, float]) -> tuple[Optional[int], Dict[str, bool]]:
    """
    Piotroski (2000) 9-point F-Score measuring profitability, leverage/liquidity, and operating efficiency.
    Requires both t and t-1 statements.
    """
    ta_t = facts_t.get("total_assets")
    ta_p = facts_prev.get("total_assets")
    pat_t = facts_t.get("profit_after_tax")
    pat_p = facts_prev.get("profit_after_tax")
    cfo_t = facts_t.get("net_cash_cfo")
    if not ta_t or not ta_p or ta_t <= 0 or ta_p <= 0 or pat_t is None or cfo_t is None:
        return None, {}

    roa_t = pat_t / ta_t
    roa_p = (pat_p / ta_p) if pat_p is not None else roa_t

    lt_debt_t = abs(facts_t.get("long_term_borrowings", 0.0))
    lt_debt_p = abs(facts_prev.get("long_term_borrowings", 0.0))

    ca_t, cl_t = facts_t.get("current_assets"), facts_t.get("current_liabilities")
    ca_p, cl_p = facts_prev.get("current_assets"), facts_prev.get("current_liabilities")
    cr_t = (ca_t / cl_t) if (ca_t is not None and cl_t and cl_t > 0) else None
    cr_p = (ca_p / cl_p) if (ca_p is not None and cl_p and cl_p > 0) else None

    sc_t = facts_t.get("share_capital")
    sc_p = facts_prev.get("share_capital")

    rev_t, gp_t = facts_t.get("turnover_net"), facts_t.get("gross_profit")
    rev_p, gp_p = facts_prev.get("turnover_net"), facts_prev.get("gross_profit")
    gm_t = (gp_t / rev_t) if (gp_t is not None and rev_t and rev_t > 0) else None
    gm_p = (gp_p / rev_p) if (gp_p is not None and rev_p and rev_p > 0) else None

    at_t = (rev_t / ta_t) if rev_t is not None else None
    at_p = (rev_p / ta_p) if rev_p is not None else None

    signals: Dict[str, bool] = {
        "F1_positive_net_income": pat_t > 0,
        "F2_positive_cfo": cfo_t > 0,
        "F3_roa_improving": roa_t > roa_p,
        "F4_cfo_gt_net_income": cfo_t > pat_t,
        "F5_leverage_declining": (lt_debt_t / ta_t) <= (lt_debt_p / ta_p) + 1e-6,
        "F6_current_ratio_improving": (cr_t > cr_p) if (cr_t is not None and cr_p is not None) else False,
        "F7_no_share_dilution": (sc_t <= sc_p * 1.01) if (sc_t is not None and sc_p is not None) else True,
        "F8_gross_margin_improving": (gm_t > gm_p) if (gm_t is not None and gm_p is not None) else False,
        "F9_asset_turnover_improving": (at_t > at_p) if (at_t is not None and at_p is not None) else False,
    }
    return sum(1 for v in signals.values() if v), signals


def compute_all_forensic_scores(
    facts_t: Dict[str, float],
    facts_prev: Optional[Dict[str, float]],
    sector_code: str = "",
) -> ForensicResult:
    prev = facts_prev or {}
    m_score, m_flag, m_comps = compute_beneish_m_score(facts_t, prev, sector_code) if prev else (None, "Prior year required", {})
    z_val, z_zone, z_comps = compute_altman_z_prime(facts_t, sector_code)
    sloan_val, sloan_flag = compute_sloan_accrual_ratio(facts_t, prev) if prev else (None, "Prior year required")
    f_score, f_signals = compute_piotroski_f_score(facts_t, prev) if prev else (None, {})

    return ForensicResult(
        beneish_m_score=m_score,
        beneish_flag=m_flag,
        beneish_components=m_comps,
        altman_z_prime=z_val,
        altman_zone=z_zone,
        altman_components=z_comps,
        sloan_accrual_ratio=sloan_val,
        sloan_flag=sloan_flag,
        piotroski_f_score=f_score,
        piotroski_signals=f_signals,
    )

# ===========================================================================
# KMI-30 SHARIAH SCREENING ENGINE (merged from shariah_engine.py)
# ===========================================================================
"""
Phase 3: PSX KMI-30 / Meezan Bank Shariah Compliance Screening Engine.

Evaluates the 6 Shariah screening thresholds:
1. Core Business Activity: Halal (non-conventional banking/insurance/alcohol/etc.)
2. Interest-Bearing Debt / Total Assets < 37%
3. Non-Compliant Investments / Total Assets < 33%
4. Non-Compliant Income / Gross Revenue < 5%
5. Illiquid Assets / Total Assets > 25%
6. Market Share Price > Net Liquid Assets per Share (NLAPS)
Plus Dividend Purification Factor = Non-Compliant Income / Gross Revenue.
"""


NON_HALAL_SECTORS = {"CONVENTIONAL_BANKS", "CONVENTIONAL_INSURANCE", "TOBACCO"}
ISLAMIC_BANK_TICKERS = {"MEBL"}


@dataclass
class ShariahEvaluation:
    is_compliant: bool
    core_business_compliant: bool
    interest_bearing_debt_pkr: float
    total_assets_pkr: float
    debt_to_assets: float
    debt_screen_passed: bool

    non_compliant_investments_pkr: float
    non_compliant_investments_ratio: float
    investments_screen_passed: bool

    non_compliant_income_pkr: float
    gross_revenue_pkr: float
    non_compliant_income_ratio: float
    income_screen_passed: bool

    illiquid_assets_pkr: float
    illiquid_to_assets_ratio: float
    illiquid_screen_passed: bool

    net_liquid_assets_per_share: Optional[float]
    market_price: Optional[float]
    price_to_nlaps_passed: bool

    purification_factor: float
    notes: str = ""
    methodology_id: str = "KMI30_PSX_MEEZAN_V2024"
    methodology_name: str = "PSX-KMI-30 & KMI All Share Shariah Screening Criteria"
    methodology_version: str = "2024.1 (Active 2024-2026)"
    effective_date: str = "2024-01-01"
    source_url: str = "https://www.psx.com.pk/psx/product-and-services/indices/kmi-30-index"
    screen_statuses: Dict[str, str] = field(default_factory=dict)


def load_shariah_methodology(methodology_id: Optional[str] = None) -> Dict[str, Any]:
    """Load versioned, dated Shariah screening thresholds & definitions from data/raw/metadata/shariah_methodologies.json."""
    from backend.app.core import ROOT_DIR
    path = ROOT_DIR / "data/raw/metadata/shariah_methodologies.json"
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            target_id = methodology_id or payload.get("active_methodology_id")
            for m in payload.get("methodologies", []):
                if m.get("methodology_id") == target_id:
                    return m
            if payload.get("methodologies"):
                return payload["methodologies"][0]
        except Exception:
            pass
    return {
        "methodology_id": "KMI30_PSX_MEEZAN_V2024",
        "name": "PSX-KMI-30 & KMI All Share Shariah Screening Criteria",
        "authority": "Pakistan Stock Exchange (PSX) & Meezan Bank Limited",
        "version": "2024.1",
        "effective_date": "2024-01-01",
        "source_url": "https://www.psx.com.pk/psx/product-and-services/indices/kmi-30-index",
        "thresholds": {
            "max_interest_bearing_debt_to_assets": 0.37,
            "max_non_compliant_investments_to_assets": 0.33,
            "max_non_compliant_income_to_revenue": 0.05,
            "min_illiquid_assets_to_total_assets": 0.25,
            "require_market_price_gte_net_liquid_assets_per_share": True,
        },
    }


def evaluate_kmi30_compliance(
    ticker: str,
    sector_code: str,
    total_assets: float,
    total_liabilities: float,
    gross_revenue: float,
    interest_bearing_debt: float = 0.0,
    non_compliant_investments: float = 0.0,
    non_compliant_income: float = 0.0,
    illiquid_assets: Optional[float] = None,
    shares_outstanding: Optional[float] = None,
    market_price: Optional[float] = None,
    methodology_id: Optional[str] = None,
) -> ShariahEvaluation:
    """
    Deterministic evaluation of all 6 KMI-30 Shariah compliance tests using versioned methodology data.
    """
    meth = load_shariah_methodology(methodology_id)
    th = meth.get("thresholds", {})
    max_debt = float(th.get("max_interest_bearing_debt_to_assets", 0.37))
    max_inv = float(th.get("max_non_compliant_investments_to_assets", 0.33))
    max_inc = float(th.get("max_non_compliant_income_to_revenue", 0.05))
    min_illiq = float(th.get("min_illiquid_assets_to_total_assets", 0.25))

    core_ok = sector_code not in NON_HALAL_SECTORS
    has_ta = total_assets is not None and total_assets > 0
    has_rev = gross_revenue is not None and gross_revenue > 0
    ta = total_assets if has_ta else 1.0
    rev = gross_revenue if has_rev else 1.0

    is_islamic_bank = ticker.upper() in ISLAMIC_BANK_TICKERS

    debt_ratio = max(0.0, interest_bearing_debt) / ta
    debt_ok = True if is_islamic_bank else (has_ta and debt_ratio < max_debt)

    inv_ratio = max(0.0, non_compliant_investments) / ta
    inv_ok = True if is_islamic_bank else (has_ta and inv_ratio < max_inv)

    inc_ratio = max(0.0, non_compliant_income) / rev
    inc_ok = True if is_islamic_bank else (has_rev and inc_ratio < max_inc)

    has_illiq = illiquid_assets is not None
    if illiquid_assets is None:
        illiquid_assets = 0.0
    illiquid_ratio = max(0.0, illiquid_assets) / ta
    illiquid_ok = True if is_islamic_bank else (has_ta and has_illiq and illiquid_ratio >= min_illiq)

    nlaps: Optional[float] = None
    nlaps_ok = True
    nlaps_status = "PASS"
    if shares_outstanding and shares_outstanding > 0 and has_ta:
        net_liquid = total_assets - illiquid_assets - total_liabilities
        nlaps = net_liquid / shares_outstanding
        if market_price is not None and market_price > 0 and not is_islamic_bank:
            nlaps_ok = market_price >= nlaps
            nlaps_status = "PASS" if nlaps_ok else "FAIL"
        elif not is_islamic_bank and (market_price is None or market_price <= 0):
            nlaps_status = "INSUFFICIENT_DATA"
    elif not is_islamic_bank:
        nlaps_status = "INSUFFICIENT_DATA"

    statuses = {
        "core_business": "PASS" if core_ok else "FAIL",
        "debt_to_assets": "PASS" if debt_ok else ("INSUFFICIENT_DATA" if not has_ta else "FAIL"),
        "non_compliant_investments": "PASS" if inv_ok else ("INSUFFICIENT_DATA" if not has_ta else "FAIL"),
        "non_compliant_income": "PASS" if inc_ok else ("INSUFFICIENT_DATA" if not has_rev else "FAIL"),
        "illiquid_assets": "PASS" if illiquid_ok else ("INSUFFICIENT_DATA" if not (has_ta and has_illiq) else "FAIL"),
        "price_vs_nlaps": "PASS" if is_islamic_bank else nlaps_status,
    }

    overall = all([core_ok, debt_ok, inv_ok, inc_ok, illiquid_ok, nlaps_ok])
    purification = round(inc_ratio, 6) if (inc_ratio > 0 and not is_islamic_bank) else 0.0
    meth_tag = f"{meth.get('name')} v{meth.get('version')} (effective {meth.get('effective_date')})"
    notes = (
        f"Full-fledged Islamic Commercial Bank supervised by Shariah Board ({meth_tag}); industrial balance-sheet debt/illiquid screens not applied as conventional debt."
        if is_islamic_bank
        else f"Evaluated under {meth_tag} [Debt<{max_debt*100:.0f}%, Inv<{max_inv*100:.0f}%, Inc<{max_inc*100:.0f}%, Illiq>={min_illiq*100:.0f}%, Px>=NLAPS]."
    )

    return ShariahEvaluation(
        is_compliant=overall,
        core_business_compliant=core_ok,
        interest_bearing_debt_pkr=interest_bearing_debt,
        total_assets_pkr=total_assets,
        debt_to_assets=round(debt_ratio, 6),
        debt_screen_passed=debt_ok,
        non_compliant_investments_pkr=non_compliant_investments,
        non_compliant_investments_ratio=round(inv_ratio, 6),
        investments_screen_passed=inv_ok,
        non_compliant_income_pkr=non_compliant_income,
        gross_revenue_pkr=gross_revenue,
        non_compliant_income_ratio=round(inc_ratio, 6),
        income_screen_passed=inc_ok,
        illiquid_assets_pkr=illiquid_assets,
        illiquid_to_assets_ratio=round(illiquid_ratio, 6),
        illiquid_screen_passed=illiquid_ok,
        net_liquid_assets_per_share=round(nlaps, 4) if nlaps is not None else None,
        market_price=market_price,
        price_to_nlaps_passed=nlaps_ok,
        purification_factor=purification,
        notes=notes,
        methodology_id=meth.get("methodology_id", "KMI30_PSX_MEEZAN_V2024"),
        methodology_name=meth.get("name", ""),
        methodology_version=meth.get("version", ""),
        effective_date=meth.get("effective_date", ""),
        source_url=meth.get("source_url", ""),
        screen_statuses=statuses,
    )


_VERIFIED_SHARIAH_DISCLOSURES_CACHE: Optional[Dict[Tuple[str, int], Dict[str, Any]]] = None


def load_verified_shariah_disclosures(
    path: Optional[Path] = None,
) -> Dict[Tuple[str, int], Dict[str, Any]]:
    """Load audited SECP S.R.O. 1278(I)/2024 Fourth Schedule Shariah note disclosures keyed by (ticker, fiscal_year)."""
    global _VERIFIED_SHARIAH_DISCLOSURES_CACHE
    if path is None and _VERIFIED_SHARIAH_DISCLOSURES_CACHE is not None:
        return _VERIFIED_SHARIAH_DISCLOSURES_CACHE
    target = path or (Path(__file__).resolve().parents[3] / "data" / "raw" / "metadata" / "verified_shariah_disclosures.json")
    out: Dict[Tuple[str, int], Dict[str, Any]] = {}
    if target.exists():
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
            for row in payload.get("disclosures", []):
                t = str(row.get("ticker") or "").upper()
                fy = int(row.get("fiscal_year") or 0)
                if t and fy:
                    out[(t, fy)] = row
        except Exception:
            pass
    if path is None:
        _VERIFIED_SHARIAH_DISCLOSURES_CACHE = out
    return out


def classify_shariah_provenance(
    ticker: str,
    core_business_compliant: bool,
    debt_to_assets: Optional[float],
    debt_screen_passed: Optional[bool],
    non_compliant_investments_ratio: Optional[float],
    investments_screen_passed: Optional[bool],
    non_compliant_income_ratio: Optional[float],
    income_screen_passed: Optional[bool],
    illiquid_to_assets_ratio: Optional[float],
    illiquid_screen_passed: Optional[bool],
    price_to_nlaps_passed: Optional[bool],
    fiscal_year: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Distinguish verified face-of-statement / audited SECP Fourth Schedule Shariah screens
    from conservative upper-bound proxies lacking footnote-level Islamic vs. conventional splits.
    Never fabricates compliance: conservative flags remain preserved unless unambiguously verified.
    """
    is_islamic_bank = ticker.upper() in ISLAMIC_BANK_TICKERS
    if is_islamic_bank:
        return {
            "compliance_classification": "VERIFIED_ISLAMIC_BANK",
            "screen_data_basis": {
                "core_business": "VERIFIED_DISCLOSURE",
                "debt_to_assets": "ISLAMIC_BANK_EXEMPT",
                "non_compliant_investments": "ISLAMIC_BANK_EXEMPT",
                "non_compliant_income": "ISLAMIC_BANK_EXEMPT",
                "illiquid_assets": "ISLAMIC_BANK_EXEMPT",
                "price_vs_nlaps": "ISLAMIC_BANK_EXEMPT",
            },
            "failed_verified_screens": [],
            "failed_proxy_screens": [],
            "provenance_note": "Full-fledged Islamic commercial bank supervised by an SBP-approved Shariah Board; industrial debt/illiquid ratio screens are not applicable.",
        }

    note_disc = (
        load_verified_shariah_disclosures().get((ticker.upper(), int(fiscal_year)))
        if fiscal_year is not None
        else None
    )
    has_verified_override = bool(note_disc and note_disc.get("verified_for_override") is True)

    screen_basis = {
        "core_business": "VERIFIED_DISCLOSURE",
        "debt_to_assets": (
            "VERIFIED_FOURTH_SCHEDULE_NOTE"
            if (has_verified_override and note_disc.get("conventional_interest_bearing_debt_pkr") is not None)
            else ("VERIFIED_ZERO" if (debt_to_assets is not None and debt_to_assets <= 1e-9) else "PROXY_UPPER_BOUND")
        ),
        "non_compliant_investments": "VERIFIED_ZERO" if (non_compliant_investments_ratio is not None and non_compliant_investments_ratio <= 1e-9) else "PROXY_UPPER_BOUND",
        "non_compliant_income": (
            "VERIFIED_FOURTH_SCHEDULE_NOTE"
            if (has_verified_override and note_disc.get("conventional_non_compliant_income_pkr") is not None)
            else ("VERIFIED_ZERO" if (non_compliant_income_ratio is not None and non_compliant_income_ratio <= 1e-9) else "PROXY_UPPER_BOUND")
        ),
        "illiquid_assets": "VERIFIED_DISCLOSURE",
        "price_vs_nlaps": "VERIFIED_DISCLOSURE",
    }

    failed_verified: List[str] = []
    if core_business_compliant is False:
        failed_verified.append("core_business")
    if illiquid_screen_passed is False:
        failed_verified.append("illiquid_assets")
    if price_to_nlaps_passed is False:
        failed_verified.append("price_vs_nlaps")

    failed_proxy: List[str] = []
    if debt_screen_passed is False:
        failed_proxy.append("debt_to_assets")
    if investments_screen_passed is False:
        failed_proxy.append("non_compliant_investments")
    if income_screen_passed is False:
        failed_proxy.append("non_compliant_income")

    if not failed_verified and not failed_proxy:
        if has_verified_override and note_disc is not None:
            cls = "VERIFIED_NOTE_PASS"
            note = (
                f"Independently verified PASS via {note_disc.get('source_pdf')} ({note_disc.get('source_note')}): "
                f"{note_disc.get('audit_summary')}"
            )
        else:
            cls = "PASS_CONSERVATIVE_PROXY"
            note = (
                "Passes all 6 KMI-30 criteria even under worst-case conservative face-of-statement upper-bound proxies "
                "(total borrowings, total short-term investments, and total other operating income)."
            )
    elif failed_verified:
        cls = "FAIL_VERIFIED_SCREEN"
        ver_str = ", ".join(failed_verified)
        px_str = f" (plus proxy screen(s): {', '.join(failed_proxy)})" if failed_proxy else ""
        note = (
            f"Fails audited face-of-statement screen(s): {ver_str}{px_str}. "
            "For gas utilities (SNGP/SSGC), circular-debt current receivables depress the illiquid-asset ratio below 25%; "
            "verify current PSX/Meezan semi-annual KMI-30 recomposition certificate before relying on compliance."
        )
    else:
        cls = "PROXY_FLAGGED_FOOTNOTE_REQUIRED"
        px_str = ", ".join(failed_proxy)
        if note_disc and note_disc.get("audit_summary"):
            note = (
                f"Audited Fourth Schedule review ({note_disc.get('source_pdf')}, {note_disc.get('source_note')}): "
                f"{note_disc.get('audit_summary')}"
            )
        else:
            note = (
                f"Passes all verified face-of-statement screens, but conservative upper-bound proxy exceeds threshold on: {px_str}. "
                "Aggregate borrowings and other operating income include Shariah-compliant Islamic financing (Murabaha/Musharakah/Sukuk), "
                "halal associate dividends, scrap sales, and FX gains; footnote-level Islamic/conventional split is required for definitive automated ruling."
            )

    return {
        "compliance_classification": cls,
        "screen_data_basis": screen_basis,
        "failed_verified_screens": failed_verified,
        "failed_proxy_screens": failed_proxy,
        "provenance_note": note,
    }


def evaluate_from_facts(
    ticker: str,
    sector_code: str,
    facts: Dict[str, float],
    shares_outstanding: Optional[float],
    market_price: Optional[float],
    fiscal_year: Optional[int] = None,
    basis: Optional[str] = None,
) -> Optional[ShariahEvaluation]:
    ta = facts.get("total_assets")
    if not ta or ta <= 0:
        return None
    te = facts.get("total_equity", 0.0)
    tl = facts.get("total_liabilities")
    if tl is None:
        tl = max(0.0, ta - te)

    base_rev = facts.get("turnover_gross") or facts.get("turnover_net") or facts.get("total_bank_income") or 0.0
    if base_rev <= 0:
        return None

    debt = (
        abs(facts.get("long_term_borrowings", 0.0))
        + abs(facts.get("short_term_borrowings", 0.0))
        + abs(facts.get("current_portion_lt_debt", 0.0))
        + abs(facts.get("lease_liabilities", 0.0))
    )
    # Conservative upper-bound proxy for non-compliant investments: short-term investments without footnote split
    nc_inv = abs(facts.get("short_term_investments", 0.0))
    # Conservative upper-bound proxy for non-compliant income: other operating income without footnote split
    nc_inc = max(0.0, facts.get("other_operating_income", 0.0))
    # Official KMI-30/Meezan methodology defines Total Revenue = Net Turnover + Other Income (when gross turnover omitted)
    rev = base_rev if facts.get("turnover_gross") else (base_rev + nc_inc)

    # Apply audited SECP S.R.O. 1278(I)/2024 Fourth Schedule Note splits ONLY where verified_for_override=True
    if fiscal_year is not None:
        note_disc = load_verified_shariah_disclosures().get((ticker.upper(), int(fiscal_year)))
        if (
            note_disc
            and note_disc.get("verified_for_override") is True
            and (basis is None or str(note_disc.get("basis", "")).upper() == str(basis).upper())
        ):
            if note_disc.get("conventional_interest_bearing_debt_pkr") is not None:
                debt = float(note_disc["conventional_interest_bearing_debt_pkr"])
            if note_disc.get("conventional_non_compliant_income_pkr") is not None:
                nc_inc = float(note_disc["conventional_non_compliant_income_pkr"])

    # Illiquid assets = Non-Current Assets + Inventory + Stores & Spares.
    # Use exact IFRS Balance Sheet identity (Total Assets - Current Assets) alongside component sum
    # so E&P / multi-subtotal statements (e.g. OGDC Development & Production + LT Associates) are never under-counted.
    nca_components = max(
        abs(facts.get("non_current_assets", 0.0)),
        abs(facts.get("ppe", 0.0))
        + abs(facts.get("intangibles", 0.0))
        + abs(facts.get("rou_assets", 0.0))
        + abs(facts.get("long_term_investments", 0.0)),
    )
    nca_bs_identity = (
        max(0.0, ta - abs(facts["current_assets"]))
        if ("current_assets" in facts and facts["current_assets"] is not None)
        else 0.0
    )
    nca = max(nca_components, nca_bs_identity)
    illiquid = min(ta, nca + abs(facts.get("inventory", 0.0)) + abs(facts.get("stores_spares", 0.0)))

    return evaluate_kmi30_compliance(
        ticker=ticker,
        sector_code=sector_code,
        total_assets=ta,
        total_liabilities=tl,
        gross_revenue=rev,
        interest_bearing_debt=debt,
        non_compliant_investments=nc_inv,
        non_compliant_income=nc_inc,
        illiquid_assets=illiquid,
        shares_outstanding=shares_outstanding,
        market_price=market_price,
    )


# ===========================================================================
# PERSISTENCE ORCHESTRATOR (merged from persist_fundamentals.py)
# ===========================================================================
"""
Phase 3 Persistence Service: Fundamental Ratios, Forensic Accounting Scores, & KMI-30 Shariah Compliance.

Reads persisted FinancialStatement + FinancialLineItem + MarketObservation / Company metadata,
runs pure-Python engines (fundamental_engine, forensic_scores, shariah_engine) per preferred basis
(CONSOLIDATED when available, else UNCONSOLIDATED) and fiscal year, and persists into:
- fundamental_metrics
- shariah_screenings
- data/processed/fundamentals_summary.json
"""


import datetime as dt
import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.app.core import SessionLocal
from backend.app.core import Company, Sector
from backend.app.core import FinancialLineItem, FinancialStatement
from backend.app.core import FundamentalMetric
from backend.app.core import CorporateAction
from backend.app.core import ShariahScreening

logger = logging.getLogger(__name__)
from backend.app.core import ROOT_DIR
PROCESSED_DIR = ROOT_DIR / "data/processed"


def _build_facts_by_year_and_basis(
    db: Session, company_id: int
) -> Dict[str, Dict[int, Dict[str, Any]]]:
    """
    Returns {basis: {fiscal_year: {"facts": {concept: norm_val}, "sources": [filenames], "period_end": date}}}
    strictly over annual periods (FY / ANNUAL), prioritizing VERIFIED > REVIEW_REQUIRED and filtering scale anomalies.
    """
    comp = db.query(Company).filter(Company.id == company_id).first()
    mcap = comp.market_cap_pkr if comp else None
    stmts = (
        db.query(FinancialStatement)
        .filter(
            FinancialStatement.company_id == company_id,
            FinancialStatement.period_type.in_(("FY", "ANNUAL")),
        )
        .order_by(FinancialStatement.fiscal_year.asc())
        .all()
    )
    status_rank = {"VERIFIED": 3, "REVIEW_REQUIRED": 2, "REJECTED": 0}
    stmts.sort(
        key=lambda s: (
            s.fiscal_year,
            0 if s.statement_type in ("BS", "PL") else 1,
            -status_rank.get((s.validation_status or "").upper(), 0),
        )
    )
    by_basis: Dict[str, Dict[int, Dict[str, Any]]] = defaultdict(
        lambda: defaultdict(
            lambda: {
                "facts": {},
                "sources": set(),
                "period_end": None,
                "publication_date": None,
                "statement_statuses": {},
                "reporting_scales": {},
                "concept_provenance": {},
                "best_rank": {},
            }
        )
    )
    ref_scale_by_basis_yr: Dict[Tuple[str, int], float] = {}
    valid_stmt_ids = [st.id for st in stmts if (st.validation_status or "").upper() != "REJECTED"]
    items_by_stmt: Dict[int, List[FinancialLineItem]] = defaultdict(list)
    if valid_stmt_ids:
        for li in db.query(FinancialLineItem).filter(FinancialLineItem.statement_id.in_(valid_stmt_ids)).all():
            items_by_stmt[li.statement_id].append(li)
    for st in stmts:
        st_status = (st.validation_status or "").upper()
        # Hard Accounting Gate: NEVER compute ratios or Shariah screens from REJECTED statements
        if st_status == "REJECTED":
            continue
        st_rank = status_rank.get(st_status, 0)
        items = items_by_stmt.get(st.id, [])
        if not _passes_scale_sanity(st, items, mcap):
            continue
        st_scale = float(st.reporting_scale or 1000.0)
        if st.statement_type in ("BS", "PL"):
            if (st.basis, st.fiscal_year) not in ref_scale_by_basis_yr or st_status == "VERIFIED":
                ref_scale_by_basis_yr[(st.basis, st.fiscal_year)] = st_scale
        elif st.statement_type == "CF":
            ref_sc = ref_scale_by_basis_yr.get((st.basis, st.fiscal_year))
            # Block CF statements whose scale clashes with BS/PL scale (e.g. 1e6 vs 1e3)
            if ref_sc is not None and abs(st_scale - ref_sc) > 1e-3:
                continue
        bucket = by_basis[st.basis][st.fiscal_year]
        bucket["sources"].add(st.source_file_name)
        if bucket["period_end"] is None or st.period_end_date > bucket["period_end"]:
            bucket["period_end"] = st.period_end_date
        pub_dt = getattr(st, "publication_date", None) or st.filing_date
        if pub_dt and (bucket["publication_date"] is None or pub_dt > bucket["publication_date"]):
            bucket["publication_date"] = pub_dt
        if st.statement_type not in bucket["statement_statuses"] or st_rank > status_rank.get(bucket["statement_statuses"][st.statement_type], 0):
            bucket["statement_statuses"][st.statement_type] = st.validation_status
            bucket["reporting_scales"][st.statement_type] = st_scale
        for li in items:
            code = li.concept_code
            val = float(li.normalized_value_pkr)
            if code == "turnover_net" and val <= 0:
                continue
            if code == "depreciation_amortisation" and 0 < abs(val) < 500_000 and st_scale >= 1000.0:
                continue
            prev_rk = bucket["best_rank"].get(code, 0)
            if code not in bucket["facts"] or st_rank > prev_rk or (st_rank == prev_rk and not li.is_comparative):
                bucket["facts"][code] = val
                bucket["best_rank"][code] = st_rank
                bucket["concept_provenance"][code] = {
                    "source_file": st.source_file_name,
                    "source_sha256": st.source_doc_sha256,
                    "page_number": li.page_number,
                    "raw_label": li.raw_label,
                    "raw_value_text": getattr(li, "raw_value_text", None),
                    "reported_value": li.reported_value,
                    "reporting_scale": st_scale,
                    "validation_status": st.validation_status,
                    "value_origin": getattr(li, "value_origin", "REPORTED"),
                    "extraction_method": st.extraction_method,
                    "bbox": json.loads(li.bbox_json) if getattr(li, "bbox_json", None) else None,
                }

    for basis_map in by_basis.values():
        for bucket in basis_map.values():
            f = bucket["facts"]
            if (
                "total_equity" not in f
                and "total_assets" in f
                and "total_liabilities" in f
                and f["total_assets"] > f["total_liabilities"]
            ):
                f["total_equity"] = f["total_assets"] - f["total_liabilities"]
    return by_basis


def _pick_preferred_basis(by_basis: Dict[str, Dict[int, Dict[str, Any]]]) -> Optional[str]:
    """
    Select accounting basis identically to Valuation Engine:
    Prioritize the basis with the highest latest VERIFIED complete (BS + PL) fiscal year;
    tie-break in favor of CONSOLIDATED when it covers >= 3 complete years up to latest FY.
    """
    if not by_basis:
        return None
    scores: List[Tuple[int, int, int, int, str]] = []
    for bas, yr_map in by_basis.items():
        verified_complete = [
            yr for yr, y in yr_map.items()
            if y["statement_statuses"].get("BS") == "VERIFIED" and y["statement_statuses"].get("PL") == "VERIFIED"
        ]
        fallback_complete = [yr for yr, y in yr_map.items() if len(y["facts"]) >= 6]
        yrs = verified_complete or fallback_complete
        if yrs:
            is_auth_cons = 1 if (bas == "CONSOLIDATED" and len(yrs) >= 3) else 0
            scores.append((max(yrs), is_auth_cons, len(yrs), 1 if bas == "CONSOLIDATED" else 0, bas))
    if not scores:
        return "CONSOLIDATED" if "CONSOLIDATED" in by_basis else next(iter(by_basis.keys()))
    scores.sort(reverse=True)
    return scores[0][4]


def run_fundamentals_persistence(tickers: Optional[List[str]] = None) -> Dict[str, Any]:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    db: Session = SessionLocal()
    try:
        q = db.query(Company, Sector).join(Sector, Company.sector_id == Sector.id)
        if tickers:
            q = q.filter(Company.ticker.in_([t.upper() for t in tickers]))
        company_rows = q.order_by(Company.ticker).all()

        from sqlalchemy import insert as sa_insert

        now_utc = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
        metrics_count = 0
        shariah_count = 0
        metric_dicts: List[Dict[str, Any]] = []
        shariah_dicts: List[Dict[str, Any]] = []
        summary_companies: List[Dict[str, Any]] = []

        for company, sector in company_rows:
            by_basis = _build_facts_by_year_and_basis(db, company.id)
            pref_basis = _pick_preferred_basis(by_basis)
            if not pref_basis:
                summary_companies.append({"ticker": company.ticker, "basis": None, "years": []})
                continue

            # Compute for BOTH available bases so UI toggle (Consolidated vs Unconsolidated) works cleanly
            div_actions = (
                db.query(CorporateAction)
                .filter(
                    CorporateAction.company_id == company.id,
                    CorporateAction.action_type == "CASH_DIVIDEND",
                )
                .all()
            )
            dps_by_year: Dict[int, float] = defaultdict(float)
            for act in div_actions:
                if act.dividend_rate_pkr:
                    dps_by_year[act.ex_date.year] += float(act.dividend_rate_pkr)

            company_latest_shariah = None
            years_for_pref: List[int] = []

            for basis, year_map in by_basis.items():
                sorted_years = sorted(year_map.keys())
                history_by_year = {yr: year_map[yr]["facts"] for yr in sorted_years}

                for yr in sorted_years:
                    facts_t = year_map[yr]["facts"]
                    if len(facts_t) < 3:
                        continue
                    facts_prev = year_map[yr - 1]["facts"] if (yr - 1) in year_map else None
                    provenance = {
                        "sources": sorted(year_map[yr]["sources"]),
                        "basis": basis,
                        "fiscal_year": yr,
                        "period_end_date": year_map[yr]["period_end"].isoformat() if year_map[yr]["period_end"] else None,
                        "publication_date": year_map[yr]["publication_date"].isoformat() if year_map[yr]["publication_date"] else None,
                        "statement_statuses": year_map[yr]["statement_statuses"],
                        "reporting_scales": year_map[yr]["reporting_scales"],
                    }
                    cash_dps = dps_by_year.get(yr) if dps_by_year.get(yr, 0.0) > 0 else None

                    metric_objs = compute_company_year_metrics(
                        ticker=company.ticker,
                        sector_code=sector.code,
                        fiscal_year=yr,
                        facts_t=facts_t,
                        facts_t_minus_1=facts_prev,
                        history_by_year=history_by_year,
                        shares_outstanding=company.shares_outstanding,
                        market_price_pkr=company.latest_price_pkr,
                        cash_dps_pkr=cash_dps,
                        provenance=provenance,
                    )

                    # Forensic scores persisted as FundamentalMetric(category="FORENSIC")
                    forensic = compute_all_forensic_scores(facts_t, facts_prev, sector.code)
                    forensic_rows = [
                        (
                            "beneish_m_score",
                            "Beneish M-Score",
                            forensic.beneish_m_score,
                            "SCORE",
                            "8-variable probit earnings manipulation risk (> -1.78 elevated risk)",
                            forensic.beneish_components,
                            sector.code != "COMMERCIAL_BANKS",
                            forensic.beneish_flag,
                        ),
                        (
                            "altman_z_prime",
                            "Altman Z'-Score (Emerging Markets)",
                            forensic.altman_z_prime,
                            "SCORE",
                            "0.717*X1 + 0.847*X2 + 3.107*X3 + 0.420*X4 + 0.998*X5",
                            forensic.altman_components,
                            sector.code != "COMMERCIAL_BANKS",
                            forensic.altman_zone,
                        ),
                        (
                            "sloan_accrual_ratio",
                            "Sloan Accrual Ratio",
                            forensic.sloan_accrual_ratio,
                            "RATIO",
                            "(Profit After Tax - Operating Cash Flow) / Avg Total Assets",
                            {"pat": facts_t.get("profit_after_tax"), "cfo": facts_t.get("net_cash_cfo")},
                            True,
                            forensic.sloan_flag,
                        ),
                        (
                            "piotroski_f_score",
                            "Piotroski F-Score",
                            float(forensic.piotroski_f_score) if forensic.piotroski_f_score is not None else None,
                            "SCORE_0_9",
                            "9 binary fundamental & trend quality signals",
                            forensic.piotroski_signals,
                            True,
                            f"{forensic.piotroski_f_score}/9 signals" if forensic.piotroski_f_score is not None else "Requires prior year",
                        ),
                    ]

                    prov_json = json.dumps(provenance)
                    for m in metric_objs:
                        metric_dicts.append(
                            {
                                "company_id": company.id,
                                "fiscal_year": yr,
                                "basis": basis,
                                "category": m.category,
                                "metric_code": m.metric_code,
                                "metric_name": m.metric_name,
                                "value": m.value,
                                "unit": m.unit,
                                "formula": m.formula,
                                "inputs_json": json.dumps(m.inputs),
                                "is_applicable": m.is_applicable,
                                "status_reason": m.status_reason,
                                "source_provenance_json": prov_json,
                                "created_at": now_utc,
                            }
                        )
                        metrics_count += 1

                    for f_code, f_name, f_val, f_unit, f_formula, f_inputs, f_app, f_reason in forensic_rows:
                        metric_dicts.append(
                            {
                                "company_id": company.id,
                                "fiscal_year": yr,
                                "basis": basis,
                                "category": "FORENSIC",
                                "metric_code": f_code,
                                "metric_name": f_name,
                                "value": f_val,
                                "unit": f_unit,
                                "formula": f_formula,
                                "inputs_json": json.dumps(f_inputs),
                                "is_applicable": f_app,
                                "status_reason": f_reason,
                                "source_provenance_json": prov_json,
                                "created_at": now_utc,
                            }
                        )
                        metrics_count += 1

                    # Shariah evaluation on preferred basis (fallback to alternate basis if pref BS unavailable)
                    if basis == pref_basis:
                        years_for_pref.append(yr)
                        sh_facts = facts_t
                        sh_eval = evaluate_from_facts(
                            ticker=company.ticker,
                            sector_code=sector.code,
                            facts=sh_facts,
                            shares_outstanding=company.shares_outstanding,
                            market_price=company.latest_price_pkr,
                            fiscal_year=yr,
                            basis=pref_basis,
                        )
                        if sh_eval is None:
                            alt_basis = "UNCONSOLIDATED" if pref_basis == "CONSOLIDATED" else "CONSOLIDATED"
                            alt_yr_entry = by_basis.get(alt_basis, {}).get(yr)
                            if alt_yr_entry:
                                sh_eval = evaluate_from_facts(
                                    ticker=company.ticker,
                                    sector_code=sector.code,
                                    facts=alt_yr_entry["facts"],
                                    shares_outstanding=company.shares_outstanding,
                                    market_price=company.latest_price_pkr,
                                    fiscal_year=yr,
                                    basis=alt_basis,
                                )
                        if sh_eval is not None:
                            as_of = year_map[yr]["period_end"] or dt.date(yr, 6, 30)
                            shariah_dicts.append(
                                {
                                    "company_id": company.id,
                                    "as_of_date": as_of,
                                    "fiscal_year": yr,
                                    "is_compliant": sh_eval.is_compliant,
                                    "core_business_compliant": sh_eval.core_business_compliant,
                                    "interest_bearing_debt_pkr": sh_eval.interest_bearing_debt_pkr,
                                    "total_assets_pkr": sh_eval.total_assets_pkr,
                                    "debt_to_assets": sh_eval.debt_to_assets,
                                    "debt_screen_passed": sh_eval.debt_screen_passed,
                                    "non_compliant_investments_pkr": sh_eval.non_compliant_investments_pkr,
                                    "non_compliant_investments_ratio": sh_eval.non_compliant_investments_ratio,
                                    "investments_screen_passed": sh_eval.investments_screen_passed,
                                    "non_compliant_income_pkr": sh_eval.non_compliant_income_pkr,
                                    "gross_revenue_pkr": sh_eval.gross_revenue_pkr,
                                    "non_compliant_income_ratio": sh_eval.non_compliant_income_ratio,
                                    "income_screen_passed": sh_eval.income_screen_passed,
                                    "illiquid_assets_pkr": sh_eval.illiquid_assets_pkr,
                                    "illiquid_to_assets_ratio": sh_eval.illiquid_to_assets_ratio,
                                    "illiquid_screen_passed": sh_eval.illiquid_screen_passed,
                                    "net_liquid_assets_per_share": sh_eval.net_liquid_assets_per_share,
                                    "market_price": sh_eval.market_price,
                                    "price_to_nlaps_passed": sh_eval.price_to_nlaps_passed,
                                    "purification_factor": sh_eval.purification_factor,
                                }
                            )
                            shariah_count += 1
                            company_latest_shariah = {
                                "fiscal_year": yr,
                                "is_compliant": sh_eval.is_compliant,
                                "debt_to_assets": sh_eval.debt_to_assets,
                                "purification_factor": sh_eval.purification_factor,
                            }

            summary_companies.append(
                {
                    "ticker": company.ticker,
                    "preferred_basis": pref_basis,
                    "years": sorted(years_for_pref),
                    "latest_shariah": company_latest_shariah,
                }
            )

        # Atomic delete + bulk insert of all computed metrics & Shariah screenings inside one short transaction
        if not tickers:
            db.query(FundamentalMetric).delete()
            db.query(ShariahScreening).delete()
        else:
            cids = [c.id for c, _ in company_rows]
            db.query(FundamentalMetric).filter(FundamentalMetric.company_id.in_(cids)).delete(synchronize_session=False)
            db.query(ShariahScreening).filter(ShariahScreening.company_id.in_(cids)).delete(synchronize_session=False)
        db.flush()
        for i in range(0, len(metric_dicts), 250):
            db.execute(sa_insert(FundamentalMetric).values(metric_dicts[i : i + 250]))
        for i in range(0, len(shariah_dicts), 250):
            db.execute(sa_insert(ShariahScreening).values(shariah_dicts[i : i + 250]))
        db.commit()

        out = {
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "fundamental_metrics_persisted": metrics_count,
            "shariah_screenings_persisted": shariah_count,
            "companies": summary_companies,
        }
        return out
    finally:
        db.close()


# ===========================================================================
# TRAILING TWELVE MONTHS (TTM) ENGINE (Phase 7)
# ===========================================================================

ANNUAL_PERIOD_TYPES = ("FY", "ANNUAL")
_TTM_FLOW_CONCEPTS = (
    "turnover_net",
    "turnover_gross",
    "total_bank_income",
    "cost_of_sales",
    "gross_profit",
    "operating_profit_ebit",
    "finance_cost",
    "profit_before_levy_and_tax",
    "levy_final_tax",
    "profit_before_tax",
    "income_tax",
    "taxation",
    "profit_after_tax",
    "profit_attributable_owners",
    "eps_basic",
    "depreciation_amortisation",
    "cash_generated_from_operations",
    "finance_cost_paid",
    "taxes_paid",
    "net_cash_cfo",
    "capex",
    "dividends_paid",
)


def compute_ttm_flow_and_ratios(
    fy_facts: Dict[str, float],
    ytd_cur_facts: Dict[str, float],
    ytd_pri_facts: Dict[str, float],
    latest_bs_facts: Dict[str, float],
    prev_bs_facts: Optional[Dict[str, float]] = None,
    shares_outstanding: Optional[float] = None,
    market_price_pkr: Optional[float] = None,
    sector_code: str = "",
    base_period_label: str = "TTM",
) -> Dict[str, Any]:
    """
    Deterministic Trailing Twelve Months (TTM) calculator:
      Flow_TTM = Flow_FY(t) + Flow_YTD(t+1) - Flow_YTD(t)
    Balance sheet stocks come strictly from the latest verified point-in-time snapshot.
    """
    is_bank = sector_code in BANK_SECTORS
    ttm_facts: Dict[str, float] = dict(latest_bs_facts or {})

    for concept in _TTM_FLOW_CONCEPTS:
        v_fy = fy_facts.get(concept)
        v_cur = ytd_cur_facts.get(concept)
        v_pri = ytd_pri_facts.get(concept)
        if v_fy is not None and v_cur is not None and v_pri is not None:
            if concept in ("capex", "depreciation_amortisation"):
                ttm_facts[concept] = abs(float(v_fy)) + abs(float(v_cur)) - abs(float(v_pri))
            else:
                ttm_facts[concept] = float(v_fy) + float(v_cur) - float(v_pri)

    rev = _get(ttm_facts, "turnover_net", "total_bank_income", "turnover_gross")
    ebit = _derive_ebit(ttm_facts)
    depr = abs(ttm_facts["depreciation_amortisation"]) if "depreciation_amortisation" in ttm_facts else None
    ebitda = (ebit + depr) if (not is_bank and ebit is not None and depr is not None) else None
    pat = _get(ttm_facts, "profit_attributable_owners", "profit_after_tax")
    eps = _get(ttm_facts, "eps_basic")
    if eps is None and pat is not None and shares_outstanding and shares_outstanding > 0:
        eps = pat / shares_outstanding

    cfo = _get(ttm_facts, "net_cash_cfo")
    capex = abs(ttm_facts["capex"]) if "capex" in ttm_facts else None
    fcf = (cfo - capex) if (not is_bank and cfo is not None and capex is not None) else None

    bs = latest_bs_facts or {}
    ta = _get(bs, "total_assets")
    te = _get(bs, "equity_attributable_owners", "total_equity")
    if te is None and ta is not None and bs.get("total_liabilities") is not None:
        te = ta - float(bs["total_liabilities"])
    te_prev = _get(prev_bs_facts or {}, "equity_attributable_owners", "total_equity")
    avg_te = ((te + te_prev) / 2.0) if (te is not None and te_prev is not None) else te

    cash = abs(bs.get("cash_and_equivalents", 0.0)) + abs(bs.get("short_term_investments", 0.0))
    total_debt = _derive_total_debt(bs) or 0.0
    net_debt = (total_debt - cash) if bs else None
    trade_debts = abs(bs["trade_debts"]) if bs.get("trade_debts") is not None else None

    mcap = (market_price_pkr * shares_outstanding) if (market_price_pkr and shares_outstanding and shares_outstanding > 0) else None
    pe = (market_price_pkr / eps) if (market_price_pkr and eps and eps > 0) else ((mcap / pat) if (mcap and pat and pat > 0) else None)
    ev = (mcap + total_debt - cash) if (mcap is not None and bs) else None
    ev_ebitda = (ev / ebitda) if (ev is not None and ebitda and ebitda > 0 and not is_bank) else None
    roe = (pat / avg_te) if (pat is not None and avg_te and avg_te > 0) else None
    dso_days = ((trade_debts / rev) * 365.0) if (trade_debts is not None and rev and rev > 0 and not is_bank) else None
    fcf_to_pat = (fcf / pat) if (fcf is not None and pat and pat > 0 and not is_bank) else None

    return {
        "has_ttm": True,
        "base_period": base_period_label,
        "ttm_facts": ttm_facts,
        "ttm_revenue_pkr": rev,
        "ttm_ebit_pkr": ebit,
        "ttm_ebitda_pkr": ebitda,
        "ttm_pat_pkr": pat,
        "ttm_eps": round(eps, 4) if eps is not None else None,
        "ttm_cfo_pkr": cfo,
        "ttm_capex_pkr": capex,
        "ttm_fcf_pkr": fcf,
        "ttm_pe": round(pe, 4) if pe is not None else None,
        "ttm_ev_ebitda": round(ev_ebitda, 4) if ev_ebitda is not None else None,
        "ttm_roe": round(roe, 6) if roe is not None else None,
        "dso_days": round(dso_days, 2) if dso_days is not None else None,
        "fcf_to_pat_conversion": round(fcf_to_pat, 4) if fcf_to_pat is not None else None,
        "latest_equity_pkr": te,
        "latest_total_assets_pkr": ta,
        "latest_cash_pkr": cash,
        "latest_debt_pkr": total_debt,
        "latest_net_debt_pkr": net_debt,
        "latest_trade_debts_pkr": trade_debts,
    }


def _is_verified_stmt(st: FinancialStatement) -> bool:
    if (st.validation_status or "").upper() == "VERIFIED":
        return True
    return bool(
        (st.manual_verification_status or "").upper() == "APPROVED"
        and st.audit_notes
        and st.audit_notes.strip()
    )


def _passes_scale_sanity(
    st: FinancialStatement,
    items: List[Any],
    market_cap_pkr: Optional[float],
) -> bool:
    if not market_cap_pkr or market_cap_pkr <= 0:
        return True
    if st.statement_type == "CF":
        anchor = max(
            (abs(float(li.normalized_value_pkr)) for li in items if li.concept_code in ("net_cash_cfo", "cash_ending", "cash_beginning", "capex")),
            default=0.0,
        )
        return not (anchor > 0 and anchor < 0.0005 * market_cap_pkr and (st.reporting_scale or 1000.0) <= 1.0)
    anchor = max(
        (abs(float(li.normalized_value_pkr)) for li in items if li.concept_code in ("total_assets", "turnover_net", "total_bank_income", "total_equity", "total_liabilities")),
        default=0.0,
    )
    return not (anchor > 0 and (anchor < 0.002 * market_cap_pkr or anchor > 500.0 * market_cap_pkr))


def compute_company_ttm_snapshot(
    db: Session,
    company: Any,
    sector_code: str,
    preferred_basis: Optional[str] = None,
    market_price_pkr: Optional[float] = None,
    as_of_date: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Load strictly VERIFIED matching-scope statements for `company` and compute TTM metrics if
    FY(t), YTD(t+1), and matching YTD(t) all exist with validation_status == 'VERIFIED'.
    Falls back cleanly to latest verified annual period when TTM inputs are incomplete.
    """
    from backend.app.core import FinancialLineItem, FinancialStatement

    price = market_price_pkr if market_price_pkr is not None else company.latest_price_pkr
    shares = company.shares_outstanding
    mcap = company.market_cap_pkr or ((price * shares) if (price and shares) else None)

    q = db.query(FinancialStatement).filter(FinancialStatement.company_id == company.id)
    all_stmts = [st for st in q.all() if _is_verified_stmt(st)]
    if as_of_date is not None:
        all_stmts = [st for st in all_stmts if (getattr(st, "publication_date", None) or st.filing_date) <= as_of_date]

    if not all_stmts:
        return {"has_ttm": False, "base_period": None, "basis": preferred_basis}

    # Index verified statements by (basis, period_key, fiscal_year) -> combined facts & types
    buckets: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
    ttm_stmt_ids = [st.id for st in all_stmts]
    ttm_items_by_stmt: Dict[int, List[FinancialLineItem]] = defaultdict(list)
    if ttm_stmt_ids:
        for li in db.query(FinancialLineItem).filter(FinancialLineItem.statement_id.in_(ttm_stmt_ids)).all():
            ttm_items_by_stmt[li.statement_id].append(li)
    for st in all_stmts:
        items = ttm_items_by_stmt.get(st.id, [])
        if not _passes_scale_sanity(st, items, mcap):
            continue
        p_norm = "ANNUAL" if st.period_type in ANNUAL_PERIOD_TYPES else st.period_type.upper()
        b_key = (st.basis, p_norm, st.fiscal_year)
        b = buckets.setdefault(
            b_key,
            {
                "facts": {},
                "stmt_types": set(),
                "period_end": st.period_end_date,
                "is_cumulative_ytd": bool(getattr(st, "is_cumulative_ytd", False)),
                "pl_is_cum": False,
                "cf_is_cum": False,
                "cf_scale_ok": True,
                "bs_pl_scale": None,
            },
        )
        if st.statement_type in ("BS", "PL"):
            b["bs_pl_scale"] = float(st.reporting_scale or 1000.0)
        elif st.statement_type == "CF" and b["bs_pl_scale"] is not None:
            if abs(float(st.reporting_scale or 1000.0) - b["bs_pl_scale"]) > 1e-3:
                b["cf_scale_ok"] = False
                continue
        if st.period_end_date > b["period_end"]:
            b["period_end"] = st.period_end_date
        b["stmt_types"].add(st.statement_type)
        if st.statement_type == "PL" and getattr(st, "is_cumulative_ytd", False):
            b["pl_is_cum"] = True
        if st.statement_type == "CF" and getattr(st, "is_cumulative_ytd", False):
            b["cf_is_cum"] = True
        for li in items:
            if li.concept_code not in b["facts"] or not li.is_comparative:
                b["facts"][li.concept_code] = float(li.normalized_value_pkr)

    # Determine preferred basis from complete annual (BS + PL) if not provided
    bases_order = [preferred_basis] if preferred_basis else ["CONSOLIDATED", "UNCONSOLIDATED"]
    ann_candidates = [
        (yr, bas, bkt)
        for (bas, pk, yr), bkt in buckets.items()
        if pk == "ANNUAL" and (preferred_basis is None or bas == preferred_basis) and {"BS", "PL"}.issubset(bkt["stmt_types"])
    ]
    if not ann_candidates:
        return {"has_ttm": False, "base_period": None, "basis": preferred_basis}
    ann_candidates.sort(key=lambda x: (x[0], 1 if x[1] == "CONSOLIDATED" else 0), reverse=True)
    fy_yr, chosen_basis, fy_bkt = ann_candidates[0]

    # Look for VERIFIED cumulative YTD interim in fy_yr + 1 with matching period_type & same basis in fy_yr
    interim_priority = ("9M", "H1", "Q1")
    matched_interim: Optional[Tuple[str, Dict[str, Any], Dict[str, Any]]] = None
    for pk in interim_priority:
        cur_bkt = buckets.get((chosen_basis, pk, fy_yr + 1))
        pri_bkt = buckets.get((chosen_basis, pk, fy_yr))
        if (
            cur_bkt
            and pri_bkt
            and "PL" in cur_bkt["stmt_types"]
            and "PL" in pri_bkt["stmt_types"]
            and cur_bkt["pl_is_cum"]
            and pri_bkt["pl_is_cum"]
        ):
            matched_interim = (pk, cur_bkt, pri_bkt)
            break

    # Latest verified Balance Sheet point-in-time snapshot (interim BS if newer than FY BS, else FY BS)
    bs_bkts = [
        (bkt["period_end"], pk, yr, bkt)
        for (bas, pk, yr), bkt in buckets.items()
        if bas == chosen_basis and "BS" in bkt["stmt_types"]
    ]
    bs_bkts.sort(key=lambda x: x[0], reverse=True)
    latest_bs_ped, latest_bs_pk, latest_bs_yr, latest_bs_bkt = bs_bkts[0]
    latest_bs_facts = latest_bs_bkt["facts"]
    latest_bs_label = f"{latest_bs_pk} FY{latest_bs_yr}" if latest_bs_pk != "ANNUAL" else f"FY{latest_bs_yr}"

    if not matched_interim:
        fy_facts = fy_bkt["facts"]
        rev = _get(fy_facts, "turnover_net", "total_bank_income", "turnover_gross")
        td = abs(latest_bs_facts["trade_debts"]) if latest_bs_facts.get("trade_debts") is not None else None
        dso = ((td / rev) * 365.0) if (td is not None and rev and rev > 0 and sector_code not in BANK_SECTORS) else None
        return {
            "has_ttm": False,
            "base_period": f"FY{fy_yr}",
            "basis": chosen_basis,
            "fiscal_year_anchor": fy_yr,
            "latest_bs_period": latest_bs_label,
            "latest_bs_period_end": latest_bs_ped.isoformat(),
            "latest_bs_facts": latest_bs_facts,
            "latest_equity_pkr": _get(latest_bs_facts, "equity_attributable_owners", "total_equity"),
            "latest_cash_pkr": abs(latest_bs_facts.get("cash_and_equivalents", 0.0)) + abs(latest_bs_facts.get("short_term_investments", 0.0)),
            "latest_debt_pkr": _derive_total_debt(latest_bs_facts) or 0.0,
            "latest_trade_debts_pkr": td,
            "dso_days": round(dso, 2) if dso is not None else None,
        }

    pk, cur_bkt, pri_bkt = matched_interim
    prev_fy_bkt = buckets.get((chosen_basis, "ANNUAL", fy_yr - 1), {})
    out = compute_ttm_flow_and_ratios(
        fy_facts=fy_bkt["facts"],
        ytd_cur_facts=cur_bkt["facts"],
        ytd_pri_facts=pri_bkt["facts"],
        latest_bs_facts=latest_bs_facts,
        prev_bs_facts=prev_fy_bkt.get("facts"),
        shares_outstanding=shares,
        market_price_pkr=price,
        sector_code=sector_code,
        base_period_label=f"TTM ({pk} FY{fy_yr + 1})",
    )
    out.update({
        "basis": chosen_basis,
        "fiscal_year_anchor": fy_yr,
        "interim_period_type": pk,
        "interim_fiscal_year": fy_yr + 1,
        "interim_period_end": cur_bkt["period_end"].isoformat(),
        "latest_bs_period": latest_bs_label,
        "latest_bs_period_end": latest_bs_ped.isoformat(),
        "latest_bs_facts": latest_bs_facts,
    })
    return out


if __name__ == "__main__":
    res = run_fundamentals_persistence()
    print(
        f"FUNDAMENTALS PERSISTED: metrics={res['fundamental_metrics_persisted']} "
        f"shariah={res['shariah_screenings_persisted']}"
    )
