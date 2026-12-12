"""
Phase 6A: Sector Intelligence & Intra-Sector Peer Comparison Engine.

Computes sector aggregates, peer median multiples & fundamental ratios,
and domain structural macro/tariff/cyclical profiles across all KMI-30 sectors.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.db.session import SessionLocal
from backend.app.models.company import Company, IndexMembership, Sector
from backend.app.models.financial_statement import FinancialStatement
from backend.app.models.fundamental_metric import FundamentalMetric
from backend.app.models.quant import FactorScore
from backend.app.models.shariah import ShariahScreening
from backend.app.models.valuation import ValuationRun
from backend.app.schemas.valuation import extract_composite_contract

logger = logging.getLogger(__name__)
SECTOR_INTEL_PATH = Path(__file__).resolve().parents[4] / "data/processed/sector_intelligence.json"

SECTOR_DOMAIN_PROFILES: Dict[str, Dict[str, Any]] = {
    "E_AND_P": {
        "key_drivers": ["PKR/USD wellhead pricing linkage", "Circular debt cash recovery (gas/oil receivables)", "Hydrocarbon reserve replacement & tight gas pricing", "Exploration capex intensity"],
        "macro_sensitivities": {"fx_pkr_usd": "Positive (USD-indexed wellhead tariffs)", "sbp_policy_rate": "Moderate (cash-rich treasury income vs capex)", "circular_debt": "HIGH (sui gas companies receivables drag)"},
        "preferred_multiples": ["P/E", "P/B", "EV/EBITDA", "FCF Yield after Circular Debt Haircut"],
    },
    "CEMENT": {
        "key_drivers": ["Domestic cement dispatches vs PSDP/construction demand", "Imported Afghan/South African coal & petcoke cost", "Captive solar/WHR energy cost optimization", "Capacity utilization & North/South retention prices"],
        "macro_sensitivities": {"fx_pkr_usd": "Mixed (imported coal cost vs export clinker revenue)", "sbp_policy_rate": "High (housing & private construction cycle + leverage)", "circular_debt": "Low"},
        "preferred_multiples": ["EV/EBITDA", "P/E", "P/B", "EV/Ton (where capacity disclosed)"],
    },
    "FERTILIZER": {
        "key_drivers": ["Feed/fuel gas allocation & Mari/SNGP tariff harmonization", "Domestic urea & DAP offtake vs import parity pricing", "Gas Infrastructure Development Cess (GIDC) settlements", "High dividend payout cash-cow economics"],
        "macro_sensitivities": {"fx_pkr_usd": "Neutral/Positive (import parity urea ceiling)", "sbp_policy_rate": "Low (strong net cash / steady farmer demand)", "circular_debt": "Low (subsidy receivables moderate)"},
        "preferred_multiples": ["Dividend Yield / DDM", "P/E", "EV/EBITDA"],
    },
    "COMMERCIAL_BANKS": {
        "key_drivers": ["Islamic financing growth vs MDR exemption dynamics (MEBL)", "Net Interest/Spread Margin compression as SBP policy rate cuts occur", "Investment book revaluation & Capital Adequacy Ratio (CAR)", "Deposit CASA mix & cost of risk"],
        "macro_sensitivities": {"fx_pkr_usd": "Low (FX fee income)", "sbp_policy_rate": "HIGH Direct (asset repricing vs fixed-term sukuk/PIB yield)", "circular_debt": "Low"},
        "preferred_multiples": ["P/B", "Justified P/B (ROE / Ke)", "Residual Income Model", "Dividend Yield"],
    },
    "POWER": {
        "key_drivers": ["PPA tariff indexation & capacity payment renegotiations", "Circular debt overdue receivables & sovereign guarantees", "Imported vs Thar coal dispatch merit order"],
        "macro_sensitivities": {"fx_pkr_usd": "USD-indexed ROE component", "sbp_policy_rate": "High (KIBOR-linked project debt & delayed payment mark-up)", "circular_debt": "CRITICAL"},
        "preferred_multiples": ["DDM / FCFF with Receivables Haircut", "Dividend Yield", "P/B"],
    },
    "TECH_AND_COMM": {
        "key_drivers": ["USD/EUR/AED IT export billing & digital hardware demand", "MENA/North America BFSI & digital transformation client backlog", "Tax exemption regime & mobile/device localization policy"],
        "macro_sensitivities": {"fx_pkr_usd": "Mixed/Positive (IT exports net positive; handset CKD imports negative)", "sbp_policy_rate": "Low (asset-light / low leverage)", "circular_debt": "None"},
        "preferred_multiples": ["P/E", "EV/EBITDA", "EV/Sales", "PEG"],
    },
    "PHARMA": {
        "key_drivers": ["DRAP deregulation of non-essential drug pricing", "Imported API raw-material PKR exposure", "Prescription volume & working capital cycle"],
        "macro_sensitivities": {"fx_pkr_usd": "Negative short-term (imported API cost)", "sbp_policy_rate": "Moderate (working capital finance)", "circular_debt": "None"},
        "preferred_multiples": ["P/E", "EV/EBITDA", "Gross Margin Recovery"],
    },
    "OMC": {
        "key_drivers": ["Regulated OMC margins on MS & HSD vs throughput volumes & gas tariff recovery", "Inventory holding gains/losses on Arab Gulf pricing & FX", "Working capital / circular debt exposure (LNG/PSO/SNGP/SSGC receivables)"],
        "macro_sensitivities": {"fx_pkr_usd": "Short-term FX exchange loss risk", "sbp_policy_rate": "High (heavy short-term working capital lines)", "circular_debt": "HIGH (PSO/SNGP/SSGC sovereign energy receivables)"},
        "preferred_multiples": ["P/B", "P/E", "Working-Capital Adjusted EV/EBITDA"],
    },
    "AUTOMOBILE_ASSEMBLER": {
        "key_drivers": ["CKD kit import costs (JPY/USD) & localization ratio", "Auto financing rates driven by SBP policy rate", "NEV / hybrid / commercial vehicle mix (SAZEW/HCAR/GAL/GHNI)"],
        "macro_sensitivities": {"fx_pkr_usd": "High Sensitivity (CKD kit BOM cost)", "sbp_policy_rate": "Very High (consumer auto leases)", "circular_debt": "None"},
        "preferred_multiples": ["Mid-Cycle Normalized P/E", "P/B", "EV/EBITDA"],
    },
    "REFINERY": {
        "key_drivers": ["Singapore/Arab Gulf crack spreads (FO, HSD, MS)", "Refinery upgrade brownfield policy incentives", "PKR exchange losses & throughput utilization"],
        "macro_sensitivities": {"fx_pkr_usd": "Negative (USD crude payables)", "sbp_policy_rate": "High", "circular_debt": "Moderate"},
        "preferred_multiples": ["EV/EBITDA", "P/B", "Normalized Thru-Cycle FCF"],
    },
    "ENGINEERING": {
        "key_drivers": ["Domestic home appliance & power equipment demand (PAEL)", "Steel/copper/compressor import input costs", "Consumer credit & construction cycle sensitivity"],
        "macro_sensitivities": {"fx_pkr_usd": "Negative (imported raw materials & kits)", "sbp_policy_rate": "High (working capital & consumer durables)", "circular_debt": "Moderate (WAPDA/DISCO transformer orders)"},
        "preferred_multiples": ["P/E", "EV/EBITDA", "P/B"],
    },
    "FOOD_AND_P_CARE": {
        "key_drivers": ["Packaged dairy & consumer brand volume growth (FFL)", "Milk/commodity input inflation & gross margin recovery", "Retail cold-chain distribution & capacity utilization"],
        "macro_sensitivities": {"fx_pkr_usd": "Moderate (packaging & imported SMP)", "sbp_policy_rate": "Moderate", "circular_debt": "None"},
        "preferred_multiples": ["EV/EBITDA", "EV/Sales", "P/E"],
    },
    "MISCELLANEOUS": {
        "key_drivers": ["Diversified industrial, packaging & battery segment mix (TREET)", "Raw material lead/pulp costs & power tariff inflation", "Subsidiary restructuring & debt deleveraging"],
        "macro_sensitivities": {"fx_pkr_usd": "Moderate", "sbp_policy_rate": "High (leveraged industrial ops)", "circular_debt": "None"},
        "preferred_multiples": ["EV/EBITDA", "P/B", "SOTP"],
    },
    "TEXTILE_COMPOSITE": {
        "key_drivers": ["EU GSP+ / US apparel export demand", "Domestic vs imported cotton & RLNG/captive energy cost", "Export refinance / green banking rates"],
        "macro_sensitivities": {"fx_pkr_usd": "Positive revenue translation vs energy tariffs", "sbp_policy_rate": "Moderate/High (working capital)", "circular_debt": "Low"},
        "preferred_multiples": ["P/E", "P/B", "EV/EBITDA"],
    },
}

CIRCULAR_DEBT_SECTORS = {"E_AND_P", "POWER", "OMC", "GAS_UTILITIES"}
SECTOR_VALUATION_MODEL_PREF: Dict[str, str] = {
    "COMMERCIAL_BANKS": "RESIDUAL_INCOME",
    "FERTILIZER": "DDM_TWO_STAGE",
    "POWER": "DDM_TWO_STAGE",
}


def _median_or_none(vals: List[Optional[float]]) -> Optional[float]:
    clean = [float(v) for v in vals if v is not None]
    return round(statistics.median(clean), 4) if clean else None


def build_sector_intelligence(db: Optional[Session] = None) -> Dict[str, Any]:
    SECTOR_INTEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    own_db = db is None
    if own_db:
        db = SessionLocal()
    assert db is not None

    try:
        sectors = db.query(Sector).order_by(Sector.name).all()
        companies = db.query(Company).order_by(Company.ticker).all()
        memberships = {
            m.company_id: m
            for m in db.query(IndexMembership).filter(IndexMembership.is_current == True).all()
        }

        # Latest preferred metrics & valuations per company
        comp_data: Dict[int, Dict[str, Any]] = {}
        for comp in companies:
            latest_yr_row = (
                db.query(FundamentalMetric.fiscal_year, FundamentalMetric.basis)
                .filter(FundamentalMetric.company_id == comp.id)
                .order_by(FundamentalMetric.fiscal_year.desc())
                .first()
            )
            m_map: Dict[str, Optional[float]] = {}
            latest_yr = None
            if latest_yr_row:
                latest_yr, basis = latest_yr_row[0], latest_yr_row[1]
                rows = (
                    db.query(FundamentalMetric)
                    .filter(
                        FundamentalMetric.company_id == comp.id,
                        FundamentalMetric.fiscal_year.in_([latest_yr, latest_yr - 1]),
                        FundamentalMetric.basis == basis,
                    )
                    .order_by(FundamentalMetric.fiscal_year.desc())
                    .all()
                )
                for r in rows:
                    if r.is_applicable and r.value is not None and m_map.get(r.metric_code) is None:
                        m_map[r.metric_code] = r.value

            val_base = (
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
            fscore = (
                db.query(FactorScore)
                .filter(FactorScore.company_id == comp.id)
                .order_by(FactorScore.as_of_date.desc())
                .first()
            )

            mcap = comp.market_cap_pkr
            # Compute trailing P/E and P/B dynamically from market cap & fundamental inputs if available
            pat = None
            te = None
            ebitda = None
            eps_val = None
            if latest_yr:
                rows_all = (
                    db.query(FundamentalMetric)
                    .filter(
                        FundamentalMetric.company_id == comp.id,
                        FundamentalMetric.fiscal_year == latest_yr,
                        FundamentalMetric.metric_code.in_(["roe", "net_profit_margin", "operating_margin", "debt_to_equity", "current_ratio", "dividend_yield"]),
                    )
                    .all()
                )
                for r in rows_all:
                    if r.metric_code not in m_map and r.is_applicable:
                        m_map[r.metric_code] = r.value

            # Pull P/E from PSX or valuation params
            pe_val = comp.psx_pe_ttm
            pb_val = None
            if val_base and val_base.parameters_json:
                try:
                    pj = json.loads(val_base.parameters_json)
                    cm = pj.get("component_models") or {}
                    rm = cm.get("RELATIVE_MULTIPLES") or {}
                except Exception:
                    pass

            mem = memberships.get(comp.id)
            comp_data[comp.id] = {
                "company_id": comp.id,
                "ticker": comp.ticker,
                "name": comp.name,
                "sector_id": comp.sector_id,
                "price_pkr": comp.latest_price_pkr,
                "market_cap_pkr": mcap,
                "index_weight_pct": mem.index_weight_pct if mem else None,
                "latest_fiscal_year": latest_yr,
                "pe_ttm": pe_val,
                "roe": m_map.get("roe"),
                "roa": m_map.get("roa"),
                "net_margin": m_map.get("net_margin") if m_map.get("net_margin") is not None else m_map.get("net_profit_margin"),
                "gross_margin": m_map.get("gross_margin") if m_map.get("gross_margin") is not None else m_map.get("gross_profit_margin"),
                "debt_to_equity": m_map.get("debt_to_equity"),
                "current_ratio": m_map.get("current_ratio"),
                "dividend_yield": m_map.get("dividend_yield"),
                "revenue_growth_yoy": m_map.get("revenue_growth_yoy"),
                "piotroski_f_score": m_map.get("piotroski_f_score"),
                "intrinsic_base_pkr": val_base.intrinsic_value_pkr if val_base else None,
                "margin_of_safety": val_base.margin_of_safety if val_base else None,
                "classification": val_base.classification if val_base else "Insufficient Data",
                "shariah_compliant": sh.is_compliant if sh else None,
                "composite_score": fscore.composite_score if fscore else None,
                "kmi30_rank": fscore.kmi30_rank if fscore else None,
            }

        sectors_out: List[Dict[str, Any]] = []
        for sec in sectors:
            peers = [v for v in comp_data.values() if v["sector_id"] == sec.id]
            if not peers:
                continue
            tot_mcap = sum((p["market_cap_pkr"] or 0.0) for p in peers)
            tot_wt = sum((p["index_weight_pct"] or 0.0) for p in peers)
            profile = SECTOR_DOMAIN_PROFILES.get(
                sec.code,
                {
                    "key_drivers": ["Revenue volume growth", "Input cost & gross margin defense", "Working capital & financing costs"],
                    "macro_sensitivities": {"fx_pkr_usd": "Moderate", "sbp_policy_rate": "Moderate", "circular_debt": "Low"},
                    "preferred_multiples": ["DCF_FCFF", "P/E", "EV/EBITDA"],
                },
            )
            sectors_out.append({
                "sector_code": sec.code,
                "sector_name": sec.name,
                "valuation_model_preference": SECTOR_VALUATION_MODEL_PREF.get(sec.code, "DCF_FCFF"),
                "circular_debt_exposed": sec.code in CIRCULAR_DEBT_SECTORS,
                "constituent_count": len(peers),
                "total_market_cap_pkr": round(tot_mcap, 2),
                "total_index_weight_pct": round(tot_wt, 2),
                "medians": {
                    "pe_ttm": _median_or_none([p["pe_ttm"] for p in peers if p["pe_ttm"] and 0 < p["pe_ttm"] < 80]),
                    "roe": _median_or_none([p["roe"] for p in peers]),
                    "roa": _median_or_none([p["roa"] for p in peers]),
                    "net_margin": _median_or_none([p["net_margin"] for p in peers]),
                    "gross_margin": _median_or_none([p["gross_margin"] for p in peers]),
                    "debt_to_equity": _median_or_none([p["debt_to_equity"] for p in peers]),
                    "current_ratio": _median_or_none([p["current_ratio"] for p in peers]),
                    "dividend_yield": _median_or_none([p["dividend_yield"] for p in peers]),
                },
                "domain_profile": profile,
                "peers": sorted(peers, key=lambda x: -(x["market_cap_pkr"] or 0.0)),
            })

        sectors_out.sort(key=lambda s: -s["total_market_cap_pkr"])
        payload = {
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "sectors_count": len(sectors_out),
            "sectors": sectors_out,
        }
        SECTOR_INTEL_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload
    finally:
        if own_db:
            db.close()

# ===========================================================================
# COMPANY EQUITY RESEARCH SYNTHESIZER (merged from research_synthesizer.py)
# ===========================================================================
"""
Phase 6B: Institutional Equity Research Memo & Investment Thesis Synthesizer.

Generates data-grounded company equity research memos synthesizing validated financial
statements, margins, balance sheet health, forensic scores, Shariah compliance,
peer positioning, multi-model valuation, bear/base/bull catalysts, and explicit limitations.
"""






def _fmt_pct(v: Optional[float]) -> str:
    return f"{v * 100:.1f}%" if v is not None else "Not available"


def _fmt_num(v: Optional[float], dec: int = 2) -> str:
    return f"{v:,.{dec}f}" if v is not None else "Not available"


def synthesize_company_research(db: Session, ticker: str) -> Dict[str, Any]:
    t = ticker.upper().strip()
    comp = db.query(Company).filter(Company.ticker == t).first()
    if not comp:
        raise ValueError(f"Unknown ticker: {t}")
    sec = db.query(Sector).filter(Sector.id == comp.sector_id).first()
    mem = db.query(IndexMembership).filter(IndexMembership.company_id == comp.id, IndexMembership.is_current == True).first()

    stmts = (
        db.query(FinancialStatement)
        .filter(FinancialStatement.company_id == comp.id)
        .order_by(FinancialStatement.fiscal_year.asc())
        .all()
    )
    years_cov = sorted({s.fiscal_year for s in stmts})
    latest_yr = years_cov[-1] if years_cov else None

    # Latest metrics map
    m_rows = (
        db.query(FundamentalMetric)
        .filter(FundamentalMetric.company_id == comp.id)
        .order_by(FundamentalMetric.fiscal_year.desc())
        .all()
    )
    latest_metrics: Dict[str, FundamentalMetric] = {}
    for r in m_rows:
        if r.fiscal_year == latest_yr and r.metric_code not in latest_metrics:
            latest_metrics[r.metric_code] = r

    val_runs = (
        db.query(ValuationRun)
        .filter(ValuationRun.company_id == comp.id)
        .all()
    )
    val_by_key = {(v.model_type, v.scenario): v for v in val_runs}
    base_val = val_by_key.get(("COMPOSITE", "BASE"))
    bear_val = val_by_key.get(("COMPOSITE", "BEAR"))
    bull_val = val_by_key.get(("COMPOSITE", "BULL"))
    contract = extract_composite_contract(db, comp.id, base_val, latest_price_pkr=comp.latest_price_pkr)

    shariah = (
        db.query(ShariahScreening)
        .filter(ShariahScreening.company_id == comp.id)
        .order_by(ShariahScreening.fiscal_year.desc())
        .first()
    )
    factor = (
        db.query(FactorScore)
        .filter(FactorScore.company_id == comp.id)
        .order_by(FactorScore.as_of_date.desc())
        .first()
    )

    sec_code = sec.code if sec else "UNKNOWN"
    profile = SECTOR_DOMAIN_PROFILES.get(sec_code, {})

    def _m(code: str) -> Optional[float]:
        rec = latest_metrics.get(code)
        return rec.value if (rec and rec.is_applicable) else None

    roe = _m("roe")
    roa = _m("roa")
    gpm = _m("gross_profit_margin")
    npm = _m("net_profit_margin")
    de = _m("debt_to_equity")
    cr = _m("current_ratio")
    rev_g = _m("revenue_growth_yoy")
    cfo_ni = _m("cfo_to_net_income")
    div_y = _m("dividend_yield")
    f_score = _m("piotroski_f_score")
    m_score = _m("beneish_m_score")
    z_score = _m("altman_z_prime")

    limitations: List[str] = []
    if not years_cov:
        limitations.append("No financial statement years extracted; analysis unavailable.")
    elif len(years_cov) < 4:
        limitations.append(f"Only {len(years_cov)} fiscal years extracted ({years_cov}); long-horizon CAGR limited.")
    if any(s.validation_status not in ("VERIFIED", "PASSED") for s in stmts):
        limitations.append("One or more extracted statements carry an invariant warning requiring PDF note audit.")
    if any(s.extraction_method == "TESSERACT_OCR_V5" for s in stmts):
        limitations.append("Historical year(s) extracted via Tesseract OCR fallback from scanned annual report(s).")
    if not div_y:
        limitations.append("Trailing cash dividend yield unavailable or zero.")

    strengths: List[str] = []
    if roe and roe > 0.18:
        strengths.append(f"Strong return on equity of {_fmt_pct(roe)} in FY{latest_yr}.")
    if f_score is not None and f_score >= 6:
        strengths.append(f"High Piotroski F-Score ({int(f_score)}/9) signaling solid financial momentum and balance-sheet quality.")
    if cfo_ni and cfo_ni >= 0.90:
        strengths.append(f"Healthy cash conversion (CFO / Net Income = {_fmt_num(cfo_ni)}x).")
    if de is not None and de < 0.35:
        strengths.append(f"Conservative capital structure (Debt / Equity = {_fmt_num(de)}x).")
    if shariah and shariah.is_compliant:
        strengths.append(f"Passes KMI-30 6-point Shariah screening (debt/assets {_fmt_pct(shariah.debt_to_assets)} < 37%).")

    risks: List[str] = []
    if sec_code in {"E_AND_P", "POWER", "OMC", "GAS_UTILITIES"}:
        risks.append("Exposed to Pakistan energy-chain circular debt receivables delays (explicitly haircut 10%–30% in DCF equity bridge).")
    if m_score is not None and m_score > -1.78:
        risks.append(f"Beneish M-Score ({m_score:.2f} > -1.78) indicates elevated accrual/receivable divergence warranting manual note inspection.")
    if cr is not None and cr < 1.0:
        risks.append(f"Tight short-term liquidity with Current Ratio of {cr:.2f}x (< 1.0x).")
    if base_val and base_val.is_applicable and base_val.margin_of_safety is not None and base_val.margin_of_safety < 0 and contract["fair_value"] is not None:
        risks.append(f"Current market price (PKR {_fmt_num(comp.latest_price_pkr)}) trades at a premium to base-case intrinsic value (PKR {_fmt_num(contract['fair_value'])}).")
    if not contract["available"]:
        risks.append("Intrinsic fair value is withheld because underlying financial statements did not pass Phase 2-5 accounting validation.")
    if not risks:
        risks.append("Macro sensitivity to SBP policy rate, PKR/USD exchange movements, and domestic demand cycle.")

    thesis_summary = (
        f"{comp.name} ({comp.ticker}) operates in Pakistan's {sec.name if sec else sec_code} sector "
        f"(KMI-30 constituent weight: {mem.index_weight_pct:.2f}%)." if (mem and mem.index_weight_pct) else
        f"{comp.name} ({comp.ticker}) operates in Pakistan's {sec.name if sec else sec_code} sector."
    )
    if latest_yr:
        thesis_summary += (
            f" Based on audited FY{latest_yr} financial statements ({', '.join(str(y) for y in years_cov)} coverage), "
            f"net margin stands at {_fmt_pct(npm)} with ROE of {_fmt_pct(roe)} and YoY revenue growth of {_fmt_pct(rev_g)}."
        )
    if contract["available"]:
        thesis_summary += (
            f" Multi-model intrinsic valuation estimates Bear / Base / Bull fair values of PKR {_fmt_num(bear_val.intrinsic_value_pkr if (bear_val and bear_val.is_applicable) else None)} / "
            f"{_fmt_num(contract['fair_value'])} / {_fmt_num(bull_val.intrinsic_value_pkr if (bull_val and bull_val.is_applicable) else None)} "
            f"versus current price PKR {_fmt_num(contract['current_price'])} — classified as '{contract['classification']}' "
            f"(Margin of Safety: {_fmt_pct(contract['margin_of_safety'])})."
        )
    else:
        thesis_summary += " Intrinsic valuation is withheld pending accounting verification of primary financial statements."

    return {
        "ticker": comp.ticker,
        "name": comp.name,
        "sector_code": sec_code,
        "sector_name": sec.name if sec else sec_code,
        "latest_fiscal_year": latest_yr,
        "years_covered": years_cov,
        "thesis_summary": thesis_summary,
        "valuation_classification": contract["classification"],
        "statement_validation_status": contract["statement_validation_status"],
        "valuation_status": contract["valuation_status"],
        "fiscal_year_used": contract["fiscal_year_used"],
        "valuation_data_warning": contract["valuation_data_warning"],
        "valuation_divergence_warning": contract["valuation_divergence_warning"],
        "circular_debt_haircut_per_share": contract["circular_debt_haircut_per_share"],
        "scenarios": {
            "bear_pkr": round(float(bear_val.intrinsic_value_pkr), 2) if (contract["available"] and bear_val and bear_val.is_applicable and bear_val.intrinsic_value_pkr) else None,
            "base_pkr": contract["fair_value"],
            "bull_pkr": round(float(bull_val.intrinsic_value_pkr), 2) if (contract["available"] and bull_val and bull_val.is_applicable and bull_val.intrinsic_value_pkr) else None,
            "current_price_pkr": contract["current_price"],
            "margin_of_safety": contract["margin_of_safety"],
            "implied_upside": contract["upside_pct"],
        },
        "forensic_snapshot": {
            "piotroski_f_score": int(f_score) if f_score is not None else None,
            "beneish_m_score": round(m_score, 3) if m_score is not None else None,
            "altman_z_prime": round(z_score, 3) if z_score is not None else None,
            "sloan_accrual_ratio": round(_m("sloan_accrual_ratio"), 4) if _m("sloan_accrual_ratio") is not None else None,
        },
        "quant_rank": {
            "composite_score": factor.composite_score if factor else None,
            "kmi30_rank": factor.kmi30_rank if factor else None,
            "sector_rank": factor.sector_rank if factor else None,
        },
        "shariah_status": {
            "is_compliant": shariah.is_compliant if shariah else None,
            "debt_to_assets": shariah.debt_to_assets if shariah else None,
            "purification_factor": shariah.purification_factor if shariah else None,
        },
        "sector_drivers": profile.get("key_drivers", []),
        "macro_sensitivities": profile.get("macro_sensitivities", {}),
        "key_strengths": strengths,
        "key_risks_and_invalidation": risks,
        "data_limitations": limitations,
    }

if __name__ == "__main__":
    res = build_sector_intelligence()
    print(f"SECTOR INTELLIGENCE BUILT: {res['sectors_count']} active KMI-30 sectors.")
