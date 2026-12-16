"""Consolidated API Integration & Golden Dataset Regression Test Suite."""

from __future__ import annotations



# ===========================================================================# Section: test_api_integration.py
# ===========================================================================

"""Tests for Phase 9/6 FastAPI REST endpoints, Pydantic v2 ValuationResponse contracts, and downloadable reports."""

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.core import ValuationResponse

client = TestClient(app)


def test_health_check_endpoint():
    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    data = r_health.json()
    assert data["status"] == "online"
    assert data["database"] == "healthy"
    assert isinstance(data.get("db_sha256"), str) and len(data["db_sha256"]) == 64
    assert (data.get("statements_verified") or 0) >= 2000
    assert data.get("newest_price_date") is not None


def test_stage5_provenance_registry_shariah_and_trade_readiness_contracts():
    r_rat = client.get("/api/v1/ratios/LUCK?basis=CONSOLIDATED")
    assert r_rat.status_code == 200
    rat = r_rat.json()
    assert "metric_registry" in rat and "shariah_methodology" in rat
    assert rat["shariah_methodology"]["methodology_id"] == "KMI30_PSX_MEEZAN_V2024"
    assert "CONSOLIDATED" in rat["available_bases"]
    prof_rows = rat["categories"]["PROFITABILITY"]
    sample_cell = next(iter(prof_rows[0]["values"].values()))
    assert isinstance(sample_cell.get("provenance"), dict) and "sources" in sample_cell["provenance"]

    r_val = client.get("/api/v1/valuation/LUCK")
    assert r_val.status_code == 200
    val = ValuationResponse.model_validate(r_val.json())
    assert val.trade_readiness is not None
    assert val.trade_readiness["status"] in ("TRADE_READY", "RESEARCH_ONLY", "INSUFFICIENT_VERIFIED_DATA")
    assert val.epv_model is not None and val.monte_carlo is not None

    r_ml = client.get("/api/v1/ml/experiments")
    assert r_ml.status_code == 200
    ml = r_ml.json()
    assert ml.get("ml_promotion_status") in ("VALIDATED", "EXPLORATORY", "DISABLED")
    assert ml.get("survivorship_caveat")
    assert ml.get("risk_analytics") is not None


def test_system_status_endpoint():
    r_sys = client.get("/api/v1/system/status")
    assert r_sys.status_code == 200
    data = r_sys.json()
    assert "sectors_registered" in data
    assert data["sectors_registered"] >= 15


def test_system_and_universe_endpoints():
    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "online"

    r_univ = client.get("/api/v1/universe")
    assert r_univ.status_code == 200
    assert r_univ.json()["count"] == 30

    r_dash = client.get("/api/v1/universe/dashboard")
    assert r_dash.status_code == 200
    assert r_dash.json()["constituents_count"] == 30


def test_company_endpoints_and_validation_constraints():
    assert client.get("/api/v1/companies/INVALID_TICKER").status_code == 404

    for path in (
        "/api/v1/companies/LUCK",
        "/api/v1/companies/LUCK/provenance",
        "/api/v1/financials/LUCK",
        "/api/v1/ratios/LUCK",
        "/api/v1/shariah",
        "/api/v1/valuation/LUCK",
        "/api/v1/sectors",
        "/api/v1/compare?tickers=LUCK,OGDC",
        "/api/v1/screener",
        "/api/v1/market/macro",
        "/api/v1/market/LUCK",
        "/api/v1/ml/experiments",
        "/api/v1/quality",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"GET {path} failed with {resp.status_code}: {resp.text}"

    # Terminal growth hard cap (> 0.035 must be rejected by Pydantic validation with 422)
    bad_sim = client.post("/api/v1/valuation/LUCK/simulate", json={"terminal_growth": 0.09})
    assert bad_sim.status_code == 422


def test_phase6_valuation_contract_verified_and_divergent():
    for ticker in ("FFC", "HUBC"):
        resp = client.get(f"/api/v1/valuation/{ticker}")
        assert resp.status_code == 200
        model = ValuationResponse.model_validate(resp.json())
        assert model.available is True
        assert model.valuation_status == "VERIFIED"
        assert model.statement_validation_status == "VERIFIED"
        assert model.fair_value is not None and model.fair_value > 0
        assert model.upside_pct is not None
        assert model.valuation_divergence_warning is True
        assert model.divergence_details is not None
        assert model.divergence_details.spread_ratio > 0.50
        assert model.divergence_details.category is not None
        assert model.divergence_details.explanation is not None
        assert abs(sum(m.normalized_weight for m in model.models if m.status == "VALID") - 1.0) <= 1e-5

    # Stage 10 CFA DDM suitability gate: SAZEW (15.6% payout) excludes unsuitable 8%-capped DDM
    # and honestly drops to single-model RESEARCH_ONLY (High Uncertainty) instead of false divergence.
    r_sazew = client.get("/api/v1/valuation/SAZEW")
    assert r_sazew.status_code == 200
    sazew = ValuationResponse.model_validate(r_sazew.json())
    assert sazew.available is True
    assert sazew.valuation_status == "VERIFIED"
    assert sazew.classification == "High Uncertainty"
    assert sazew.valuation_confidence == "LOW"
    sazew_models = {m.model_name: m for m in sazew.models}
    assert sazew_models["DDM_TWO_STAGE"].exclusion_reason == "UNSUITABLE_LOW_PAYOUT_REINVESTOR"
    assert sazew.trade_readiness is not None and sazew.trade_readiness["status"] == "RESEARCH_ONLY"
    assert abs(sum(m.normalized_weight for m in sazew.models if m.status == "VALID") - 1.0) <= 1e-5


def test_phase6_valuation_contract_bank_and_dividend_exclusions():
    r_mebl = client.get("/api/v1/valuation/MEBL")
    assert r_mebl.status_code == 200
    mebl = ValuationResponse.model_validate(r_mebl.json())
    assert mebl.valuation_status == "VERIFIED"
    assert mebl.wacc is None
    by_name = {m.model_name: m for m in mebl.models}
    assert by_name["DCF_FCFF"].status == "DISABLED_FOR_SECTOR"
    assert by_name["EV_EBITDA"].status == "DISABLED_FOR_SECTOR"
    assert by_name["RESIDUAL_INCOME"].status == "VALID"
    assert by_name["JUSTIFIED_PB"].status == "VALID"

    r_mlcf = client.get("/api/v1/valuation/MLCF")
    assert r_mlcf.status_code == 200
    mlcf = ValuationResponse.model_validate(r_mlcf.json())
    mlcf_models = {m.model_name: m for m in mlcf.models}
    assert mlcf_models["DDM_TWO_STAGE"].status == "NON_MEANINGFUL_DIVIDEND"
    assert mlcf_models["DDM_TWO_STAGE"].adjusted_value is None
    assert abs(sum(m.normalized_weight for m in mlcf.models if m.status == "VALID") - 1.0) <= 1e-5


def test_phase6_valuation_contract_circular_debt_and_stale_fallback():
    r_ssgc = client.get("/api/v1/valuation/SSGC")
    assert r_ssgc.status_code == 200
    ssgc = ValuationResponse.model_validate(r_ssgc.json())
    assert ssgc.valuation_status == "VERIFIED"
    assert ssgc.circular_debt_haircut_per_share is not None and ssgc.circular_debt_haircut_per_share > 0
    assert ssgc.circular_debt_detail is not None
    assert ssgc.circular_debt_detail.dso_days is not None and ssgc.circular_debt_detail.dso_days > 60.0
    assert ssgc.circular_debt_detail.applied_to_composite is False

    r_pso = client.get("/api/v1/valuation/PSO")
    assert r_pso.status_code == 200
    pso = ValuationResponse.model_validate(r_pso.json())
    assert pso.circular_debt_detail is not None and pso.circular_debt_haircut_per_share is not None

    for enriched_ticker in ("ENGROH", "FCCL", "LUCK", "MARI", "NRL", "PRL"):
        r_en = client.get(f"/api/v1/valuation/{enriched_ticker}")
        assert r_en.status_code == 200
        en = ValuationResponse.model_validate(r_en.json())
        assert en.valuation_status in ("VERIFIED", "STALE_PERIOD_FALLBACK")
        assert en.fair_value is not None and en.fair_value > 0
        if en.valuation_status == "STALE_PERIOD_FALLBACK":
            assert en.valuation_data_warning == "STALE_PERIOD_FALLBACK"
            assert en.fiscal_year_used is not None
            assert en.latest_filing_fiscal_year is not None and en.fiscal_year_used < en.latest_filing_fiscal_year
        else:
            assert en.valuation_data_warning is None
            assert en.fiscal_year_used is not None
            assert en.latest_filing_fiscal_year is not None and en.fiscal_year_used >= en.latest_filing_fiscal_year


def test_phase6_blocked_tickers_and_screener_null_last_sorting():
    screener_resp = client.get("/api/v1/screener?sort_by=implied_upside&sort_dir=desc").json()
    screener_items = screener_resp["results"]
    blocked_tickers = tuple(
        item["ticker"]
        for item in screener_items
        if item.get("valuation_status") == "INSUFFICIENT_VERIFIED_DATA"
    )
    if blocked_tickers:
        assert screener_items[-1]["valuation_status"] == "INSUFFICIENT_VERIFIED_DATA"
        assert screener_items[-1]["implied_upside"] is None
    for t in blocked_tickers:
        r = client.get(f"/api/v1/valuation/{t}")
        assert r.status_code == 200
        vr = ValuationResponse.model_validate(r.json())
        assert vr.available is False
        assert vr.valuation_status == "INSUFFICIENT_VERIFIED_DATA"
        assert vr.fair_value is None
        assert vr.upside_pct is None
        assert vr.margin_of_safety is None

        rc = client.get(f"/api/v1/companies/{t}").json()
        assert rc["scenarios"]["base_pkr"] is None
        assert rc["scenarios"]["implied_upside"] is None
        assert rc["valuation_status"] == "INSUFFICIENT_VERIFIED_DATA"

    # Verify all 30 KMI-30 tickers pass strict ValuationResponse schema and never coerce blocked FV to 0.0
    univ = client.get("/api/v1/universe").json()
    valued_count = 0
    for c in univ["constituents"]:
        vr = ValuationResponse.model_validate(client.get(f"/api/v1/valuation/{c['ticker']}").json())
        if vr.valuation_status == "INSUFFICIENT_VERIFIED_DATA":
            assert vr.fair_value is None and vr.upside_pct is None
        else:
            assert vr.fair_value is not None and vr.fair_value > 0
            valued_count += 1
    assert valued_count == 30 - len(blocked_tickers)

    # Screener null-last sorting in both asc and desc
    for sort_key in ("fair_value", "upside_pct"):
        for sort_dir in ("desc", "asc"):
            scr = client.get(f"/api/v1/screener?sort_by={sort_key}&sort_dir={sort_dir}").json()
            rows = scr["results"]
            assert len(rows) == 30
            if blocked_tickers:
                tail = [r["ticker"] for r in rows[-len(blocked_tickers):]]
                assert set(tail) == set(blocked_tickers), f"{sort_key} {sort_dir}: {tail}"
            else:
                vals = [r[sort_key] for r in rows]
                assert all(v is not None and v > -1e9 for v in vals)
                expected = sorted(vals, reverse=(sort_dir == "desc"))
                assert vals == expected


def test_report_downloads():
    for path, ctype in (
        ("/api/v1/reports/LUCK/download?format=html", "text/html"),
        ("/api/v1/reports/LUCK/download?format=md", "text/markdown"),
        ("/api/v1/reports/LUCK/download?format=csv", "text/csv"),
        ("/api/v1/reports/kmi30-summary/download?format=csv", "text/csv"),
        ("/api/v1/reports/kmi30-summary/download?format=md", "text/markdown"),
    ):
        resp = client.get(path)
        assert resp.status_code == 200
        assert ctype in resp.headers.get("content-type", "")

# Section: test_golden_dataset.py
# ===========================================================================

"""Phase 5 Golden-Dataset Regression Suite & 30-Company System-Wide Invariants."""

from collections import defaultdict
import datetime as dt
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core import Base, SessionLocal
from backend.app.core import Company, Sector
from backend.app.core import FinancialLineItem, FinancialStatement
from backend.app.core import ValuationRun
from backend.app.services.valuation import get_verified_company_history_with_meta


FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "psx_golden_dataset.json"
GOLDEN_DATA: Dict[str, Any] = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
TOLERANCES: Dict[str, float] = GOLDEN_DATA["tolerances"]
GOLDEN_COMPANIES: List[Dict[str, Any]] = GOLDEN_DATA["companies"]
GOLDEN_TICKER_MAP: Dict[str, Dict[str, Any]] = {c["ticker"]: c for c in GOLDEN_COMPANIES}


def _all_tickers_from_db() -> List[str]:
    db = SessionLocal()
    try:
        return [r[0] for r in db.query(Company.ticker).order_by(Company.ticker).all()]
    finally:
        db.close()


ALL_DB_TICKERS = _all_tickers_from_db()


def _load_statement_and_items(
    db, ticker: str, fiscal_year: int, basis: str, statement_type: str
) -> Tuple[FinancialStatement, Dict[str, FinancialLineItem]]:
    stmt = (
        db.query(FinancialStatement)
        .join(Company, Company.id == FinancialStatement.company_id)
        .filter(
            Company.ticker == ticker,
            FinancialStatement.fiscal_year == fiscal_year,
            FinancialStatement.basis == basis,
            FinancialStatement.statement_type == statement_type,
            FinancialStatement.period_type.in_(("FY", "ANNUAL")),
        )
        .first()
    )
    assert stmt is not None, f"Missing statement {ticker} FY{fiscal_year} {basis} {statement_type}"
    items = (
        db.query(FinancialLineItem)
        .filter(FinancialLineItem.statement_id == stmt.id)
        .all()
    )
    item_map: Dict[str, FinancialLineItem] = {it.concept_code: it for it in items}
    return stmt, item_map


def _assert_monetary_close(
    ticker: str,
    concept: str,
    actual: float,
    expected: float,
    scale: float,
    is_ocr: bool,
) -> None:
    if concept in ("eps_basic", "eps_diluted", "dps", "dps_ordinary"):
        diff = abs(actual - expected)
        assert diff <= TOLERANCES["per_share_abs_tol"], (
            f"{ticker}.{concept}: actual={actual} vs expected={expected} diff={diff:.4f} > 0.02"
        )
        return

    rel_err = abs(actual - expected) / max(1.0, abs(expected))
    if is_ocr:
        assert rel_err <= TOLERANCES["ocr_rtol"], (
            f"{ticker}.{concept} (OCR): actual={actual:,.0f} vs expected={expected:,.0f} rel_err={rel_err:.6f}"
        )
    else:
        abs_tol = (
            TOLERANCES["native_abs_tol_thousands"]
            if scale >= 1000.0
            else TOLERANCES["native_abs_tol_units"]
        )
        assert (rel_err <= TOLERANCES["native_rtol"]) or (abs(actual - expected) <= abs_tol), (
            f"{ticker}.{concept} (native): actual={actual:,.0f} vs expected={expected:,.0f} rel_err={rel_err:.6f}"
        )


def _assert_statement_identities(
    ticker: str,
    stmt: FinancialStatement,
    items: Dict[str, FinancialLineItem],
) -> None:
    if stmt.statement_type == "BS":
        ta = items.get("total_assets")
        te = items.get("total_equity")
        tl = items.get("total_liabilities")
        if ta and te and tl:
            a = float(ta.normalized_value_pkr)
            l_val = float(tl.normalized_value_pkr)
            e_val = float(te.normalized_value_pkr)
            diff_pct = abs(a - (l_val + e_val)) / max(1.0, abs(a))
            assert diff_pct <= TOLERANCES["bs_identity_rtol"], (
                f"{ticker} FY{stmt.fiscal_year} {stmt.basis} BS identity gap={diff_pct:.6f}"
            )
    elif stmt.statement_type == "CF":
        cb = items.get("cash_beginning")
        nc = items.get("net_change_in_cash")
        ce = items.get("cash_ending")
        if cb and nc and ce:
            b = float(cb.normalized_value_pkr)
            d = float(nc.normalized_value_pkr)
            e = float(ce.normalized_value_pkr)
            rel_gap = abs((b + d) - e) / max(1.0, abs(e))
            assert rel_gap <= TOLERANCES["cf_continuity_rtol"], (
                f"{ticker} FY{stmt.fiscal_year} {stmt.basis} CF continuity gap={rel_gap:.6f}"
            )


# ---------------------------------------------------------------------------
# 1. Golden-Dataset Matrix Tests (9 Spotlight Companies)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("company_spec", GOLDEN_COMPANIES, ids=[c["ticker"] for c in GOLDEN_COMPANIES])
def test_golden_company_figures_and_identities(company_spec: Dict[str, Any]):
    """Verify extracted line items, scales, statuses, and identities for all 9 golden companies."""
    ticker = company_spec["ticker"]
    db = SessionLocal()
    try:
        for st_spec in company_spec["statements"]:
            stmt, item_map = _load_statement_and_items(
                db,
                ticker=ticker,
                fiscal_year=st_spec["fiscal_year"],
                basis=st_spec["basis"],
                statement_type=st_spec["statement_type"],
            )
            assert stmt.validation_status == st_spec["validation_status"], (
                f"{ticker} FY{st_spec['fiscal_year']} {st_spec['statement_type']} status={stmt.validation_status}"
            )
            assert stmt.reporting_scale == st_spec["reporting_scale"], (
                f"{ticker} FY{st_spec['fiscal_year']} {st_spec['statement_type']} scale={stmt.reporting_scale}"
            )
            assert stmt.basis == st_spec["basis"]
            if "extraction_method" in st_spec:
                assert stmt.extraction_method == st_spec["extraction_method"]

            _assert_statement_identities(ticker, stmt, item_map)

            for concept, expected_val in st_spec["items"].items():
                assert concept in item_map, (
                    f"Missing concept {concept} in {ticker} FY{st_spec['fiscal_year']} {st_spec['statement_type']}"
                )
                actual_val = float(item_map[concept].normalized_value_pkr)
                _assert_monetary_close(
                    ticker=ticker,
                    concept=concept,
                    actual=actual_val,
                    expected=float(expected_val),
                    scale=float(st_spec["reporting_scale"]),
                    is_ocr=bool(st_spec.get("is_ocr", False)),
                )

            for concept, raw_expected in st_spec.get("raw_text_guards", {}).items():
                assert item_map[concept].raw_value_text == raw_expected
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 2. Mandatory Regression Guards (All 9 Spotlight Companies)
# ---------------------------------------------------------------------------

def test_sazew_regression_guards():
    db = SessionLocal()
    try:
        _, bs = _load_statement_and_items(db, "SAZEW", 2026, "UNCONSOLIDATED", "BS")
        assert bs["total_assets"].raw_value_text == "81,654.298,337"
        assert bs["total_assets"].proposed_value == 81_654_298_337.0

        _, pl = _load_statement_and_items(db, "SAZEW", 2026, "UNCONSOLIDATED", "PL")
        tax = pl["income_tax"].normalized_value_pkr
        pbt = pl["profit_before_tax"].normalized_value_pkr
        assert tax < 0
        assert abs(tax - pbt) > 1e9
    finally:
        db.close()


def test_cphl_regression_guards():
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.ticker == "CPHL").first()
        _, bs = _load_statement_and_items(db, "CPHL", 2026, "CONSOLIDATED", "BS")
        assert bs["total_liabilities"].normalized_value_pkr != bs["total_assets"].normalized_value_pkr

        cf_stmt, cf = _load_statement_and_items(db, "CPHL", 2026, "CONSOLIDATED", "CF")
        assert cf_stmt.reporting_scale == 1.0
        assert cf["depreciation_amortisation"].normalized_value_pkr < 1e9  # 206M, not 206B

        rel_run = (
            db.query(ValuationRun)
            .filter(ValuationRun.company_id == comp.id, ValuationRun.model_type == "RELATIVE_MULTIPLES", ValuationRun.scenario == "BASE")
            .first()
        )
        assert rel_run is not None
        rel_params = json.loads(rel_run.parameters_json)
        assert rel_params.get("da_scale_anomaly") is False
        assert "EV/EBITDA" in (rel_params.get("multiples_used") or [])
    finally:
        db.close()


def test_ssgc_regression_guards():
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.ticker == "SSGC").first()
        bs_stmt, _ = _load_statement_and_items(db, "SSGC", 2025, "CONSOLIDATED", "BS")
        assert bs_stmt.reporting_scale == 1000.0
        assert bs_stmt.extraction_method == "TESSERACT_OCR_V5"

        comp_run = (
            db.query(ValuationRun)
            .filter(ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE")
            .first()
        )
        assert comp_run is not None
        params = json.loads(comp_run.parameters_json)
        cd_detail = params.get("circular_debt_detail") or {}
        assert (cd_detail.get("haircut_per_share") or 0.0) > 0.0
        assert (params.get("dcf_circular_debt_haircut_per_share") or 0.0) > 0.0
    finally:
        db.close()


def test_mlcf_regression_guards():
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.ticker == "MLCF").first()
        bs_stmt, bs = _load_statement_and_items(db, "MLCF", 2026, "CONSOLIDATED", "BS")
        assert bs_stmt.validation_status == "VERIFIED"
        assert bs["total_equity"].normalized_value_pkr != 15_000_000_000.0
        assert "revaluation_reserve" in bs
        if "ppe" in bs:
            assert abs(bs["ppe"].normalized_value_pkr - bs["revaluation_reserve"].normalized_value_pkr) > 1e9

        comp_run = (
            db.query(ValuationRun)
            .filter(ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE")
            .first()
        )
        ddm_run = (
            db.query(ValuationRun)
            .filter(ValuationRun.company_id == comp.id, ValuationRun.model_type == "DDM_TWO_STAGE", ValuationRun.scenario == "BASE")
            .first()
        )
        assert ddm_run is not None and ddm_run.is_applicable is False
        assert json.loads(ddm_run.parameters_json)["intrinsic_value_pkr"] is None
        weights = json.loads(comp_run.parameters_json)["normalized_weights"]
        assert abs(sum(weights.values()) - 1.0) <= 1e-6
    finally:
        db.close()


def test_ffc_regression_guards():
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.ticker == "FFC").first()
        _, bs = _load_statement_and_items(db, "FFC", 2025, "CONSOLIDATED", "BS")
        _, pl = _load_statement_and_items(db, "FFC", 2025, "CONSOLIDATED", "PL")
        assert abs(bs["total_equity"].normalized_value_pkr - 193_080_000_000.0) > 1e10
        assert "current_portion_lt_debt" in bs
        assert "operating_profit_ebit" in pl

        comp_run = (
            db.query(ValuationRun)
            .filter(ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE")
            .first()
        )
        params = json.loads(comp_run.parameters_json)
        assert params.get("tax_rate_source") == "VERIFIED_ICAP_EFFECTIVE"
        tax_meta = params.get("tax_meta") or {}
        assert (tax_meta.get("levy_final_tax_pkr") or 0.0) < 0 and (tax_meta.get("income_tax_pkr") or 0.0) < 0
    finally:
        db.close()


def test_pso_regression_guards():
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.ticker == "PSO").first()
        pl_years = (
            db.query(FinancialStatement.fiscal_year)
            .filter(
                FinancialStatement.company_id == comp.id,
                FinancialStatement.statement_type == "PL",
                FinancialStatement.basis == "CONSOLIDATED",
                FinancialStatement.validation_status == "VERIFIED",
            )
            .all()
        )
        yrs = {r[0] for r in pl_years}
        assert {2021, 2022, 2023, 2024, 2025, 2026}.issubset(yrs), f"PSO missing PL years: {yrs}"

        _, bs = _load_statement_and_items(db, "PSO", 2026, "CONSOLIDATED", "BS")
        assert bs["total_equity"].normalized_value_pkr > 0

        comp_run = (
            db.query(ValuationRun)
            .filter(ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE")
            .first()
        )
        params = json.loads(comp_run.parameters_json)
        assert "circular_debt_haircut_per_share" in params
        assert "circular_debt_detail" in params
        assert params["circular_debt_detail"]["dso_norm"] == 60.0
    finally:
        db.close()


def test_ppl_regression_guards():
    db = SessionLocal()
    try:
        for st_type in ("BS", "PL", "CF"):
            st, _ = _load_statement_and_items(db, "PPL", 2026, "CONSOLIDATED", st_type)
            assert st.validation_status == "VERIFIED"
        _, pl = _load_statement_and_items(db, "PPL", 2026, "CONSOLIDATED", "PL")
        assert "operating_expenses" in pl
        assert abs(pl["operating_expenses"].normalized_value_pkr) > 0
    finally:
        db.close()


def test_hcar_regression_guards():
    db = SessionLocal()
    try:
        for st_type in ("BS", "PL", "CF"):
            st, _ = _load_statement_and_items(db, "HCAR", 2026, "UNCONSOLIDATED", st_type)
            assert st.validation_status == "VERIFIED"
            assert st.source_file_name == "HCAR_AnnualReport_FY2026.pdf"
    finally:
        db.close()


def test_mebl_regression_guards():
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.ticker == "MEBL").first()
        u_pl = (
            db.query(FinancialStatement)
            .filter(
                FinancialStatement.company_id == comp.id,
                FinancialStatement.basis == "UNCONSOLIDATED",
                FinancialStatement.statement_type == "PL",
                FinancialStatement.fiscal_year.in_([2020, 2021, 2022, 2023]),
            )
            .all()
        )
        assert {s.fiscal_year for s in u_pl} == {2020, 2021, 2022, 2023}
        for s in u_pl:
            assert s.reporting_scale == 1000.0
            assert s.validation_status == "VERIFIED"

        comp_run = (
            db.query(ValuationRun)
            .filter(ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE")
            .first()
        )
        assert comp_run.wacc is None
        params = json.loads(comp_run.parameters_json)
        assert set(params["disabled_models"]) == {"DCF_FCFF", "EV_EBITDA"}
        assert set(params["normalized_weights"].keys()) == {"RESIDUAL_INCOME", "JUSTIFIED_PB", "DDM_TWO_STAGE"}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 3. Four System-Wide Invariant Tests Across All 30 KMI-30 Companies
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ticker", ALL_DB_TICKERS)
def test_system_wide_invariant_1_zero_silent_corruptions(ticker: str):
    """Invariant 1: Zero VERIFIED BS identity/TL==TA corruptions & zero unreconciled/pre-tax taxation on PL."""
    db = SessionLocal()
    try:
        stmts = (
            db.query(FinancialStatement)
            .join(Company, Company.id == FinancialStatement.company_id)
            .filter(Company.ticker == ticker, FinancialStatement.validation_status == "VERIFIED")
            .all()
        )
        for st in stmts:
            items = {
                li.concept_code: li
                for li in db.query(FinancialLineItem).filter(FinancialLineItem.statement_id == st.id).all()
            }
            if st.statement_type == "BS":
                ta = items.get("total_assets")
                te = items.get("total_equity")
                tl = items.get("total_liabilities")
                if ta and te and tl:
                    a = float(ta.normalized_value_pkr)
                    l_val = float(tl.normalized_value_pkr)
                    e_val = float(te.normalized_value_pkr)
                    assert abs(a - (l_val + e_val)) / max(1.0, abs(a)) <= 0.001, (
                        f"{ticker} FY{st.fiscal_year} {st.basis} VERIFIED BS identity violation"
                    )
                    if abs(e_val) > max(1.0, 0.01 * abs(a)):
                        assert abs(l_val - a) / max(1.0, abs(a)) > 0.001, (
                            f"{ticker} FY{st.fiscal_year} {st.basis} TL == TA corruption"
                        )
            elif st.statement_type == "PL":
                pbt_it = items.get("profit_before_tax")
                tax_it = items.get("income_tax")
                pat_it = items.get("profit_after_tax")
                if pbt_it and tax_it and pbt_it.normalized_value_pkr > 0 and tax_it.normalized_value_pkr > 0:
                    pbt = float(pbt_it.normalized_value_pkr)
                    tax = float(tax_it.normalized_value_pkr)
                    pat = float(pat_it.normalized_value_pkr) if pat_it else None
                    eff_pbt = pbt
                    levy_it = items.get("levy_final_tax")
                    if (
                        "profit_before_levy_and_tax" not in items
                        and levy_it is not None
                        and levy_it.normalized_value_pkr < 0
                    ):
                        eff_pbt = pbt + float(levy_it.normalized_value_pkr)
                    # Positive taxation when PBT > 0 is ONLY allowed for genuine IAS 12 deferred tax credits (PAT = PBT + tax [+ disc/non-ref] > PBT)
                    extra_post_tax = 0.0
                    for extra_cc in ("profit_discontinued_operations", "post_tax_non_refinery_income"):
                        if extra_cc in items and items[extra_cc].normalized_value_pkr is not None:
                            extra_post_tax += float(items[extra_cc].normalized_value_pkr)
                    assert pat is not None and (pat - extra_post_tax) > eff_pbt, (
                        f"{ticker} FY{st.fiscal_year} {st.basis} positive income_tax={tax} when PBT={eff_pbt}, PAT={pat}"
                    )
                    assert abs((eff_pbt + tax + extra_post_tax) - pat) / max(1.0, abs(eff_pbt)) <= 0.005, (
                        f"{ticker} FY{st.fiscal_year} {st.basis} unreconciled positive tax credit"
                    )
    finally:
        db.close()


@pytest.mark.parametrize("ticker", ALL_DB_TICKERS)
def test_system_wide_invariant_2_zero_intra_filing_scale_clashes(ticker: str):
    """Invariant 2: Where BS, PL, and CF are all VERIFIED for (ticker, fy, basis), all share exact reporting_scale (or legacy 1.0x rows are quarantined)."""
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.ticker == ticker).first()
        assert comp is not None
        _, _, gate_meta = get_verified_company_history_with_meta(
            db, comp.id, market_cap_pkr=comp.market_cap_pkr
        )
        quarantined_reasons = {
            (b["fiscal_year"], b["basis"], b["statement_type"]): b.get("reason")
            for b in gate_meta.get("scale_anomaly_blocked", [])
        }
        stmts = (
            db.query(FinancialStatement)
            .join(Company, Company.id == FinancialStatement.company_id)
            .filter(Company.ticker == ticker, FinancialStatement.validation_status == "VERIFIED")
            .all()
        )
        grouped: Dict[Tuple[int, str, str], Dict[str, float]] = defaultdict(dict)
        for st in stmts:
            ptype = st.period_type or "FY"
            key = (st.fiscal_year, st.basis, st.statement_type)
            if ptype in ("FY", "ANNUAL") and key in quarantined_reasons:
                assert quarantined_reasons[key] in ("STATEMENT_SCALE_ANOMALY", "CF_SCALE_ANOMALY"), (
                    f"{ticker} FY{st.fiscal_year} quarantined statement had unexpected reason {quarantined_reasons[key]}"
                )
                continue
            grouped[(st.fiscal_year, ptype, st.basis)][st.statement_type] = float(st.reporting_scale)

        for (fy, ptype, basis), scales in grouped.items():
            if len(scales) >= 2:
                unique_scales = set(scales.values())
                assert len(unique_scales) == 1, (
                    f"{ticker} {ptype} FY{fy} {basis} pairwise intra-filing scale clash: {scales}"
                )
    finally:
        db.close()


def test_system_wide_invariant_3_hard_valuation_gate():
    """Invariant 3: Valuation gate blocks REVIEW_REQUIRED/REJECTED and cleanly flags STALE_PERIOD_FALLBACK."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        sec = Sector(code="CEMENT", name="Cement", description="Cement")
        db.add(sec)
        db.flush()

        # Case A: only REVIEW_REQUIRED / REJECTED -> INSUFFICIENT_VERIFIED_DATA
        comp_a = Company(ticker="UNVERA", name="Unverified A", sector_id=sec.id, sector_name="Cement", market_cap_pkr=50e9)
        db.add(comp_a)
        db.flush()
        for st_t, status, code, val in [("BS", "REJECTED", "total_assets", 40e9), ("PL", "REVIEW_REQUIRED", "turnover_net", 25e9)]:
            fs = FinancialStatement(
                company_id=comp_a.id, fiscal_year=2025, period_type="FY",
                period_end_date=dt.date(2025, 6, 30), filing_date=dt.date(2025, 10, 1),
                statement_type=st_t, basis="CONSOLIDATED", currency="PKR", reporting_scale=1000.0,
                source_doc_sha256="1" * 64, source_file_name="mock_a.pdf", extraction_method="PYMUPDF_COORDS",
                validation_status=status,
            )
            db.add(fs)
            db.flush()
            db.add(FinancialLineItem(statement_id=fs.id, concept_code=code, raw_label=code, reported_value=val / 1000.0, normalized_value_pkr=val, page_number=1))

        # Case B: VERIFIED FY2024 + REVIEW_REQUIRED FY2025 -> STALE_PERIOD_FALLBACK on FY2024
        comp_b = Company(ticker="STALEB", name="Stale B", sector_id=sec.id, sector_name="Cement", market_cap_pkr=50e9)
        db.add(comp_b)
        db.flush()
        for fy, status in [(2024, "VERIFIED"), (2025, "REVIEW_REQUIRED")]:
            for st_t, code, val in [("BS", "total_assets", 40e9), ("PL", "turnover_net", 25e9)]:
                fs = FinancialStatement(
                    company_id=comp_b.id, fiscal_year=fy, period_type="FY",
                    period_end_date=dt.date(fy, 6, 30), filing_date=dt.date(fy, 10, 1),
                    statement_type=st_t, basis="CONSOLIDATED", currency="PKR", reporting_scale=1000.0,
                    source_doc_sha256="2" * 64, source_file_name=f"mock_b_{fy}.pdf", extraction_method="PYMUPDF_COORDS",
                    validation_status=status,
                )
                db.add(fs)
                db.flush()
                db.add(FinancialLineItem(statement_id=fs.id, concept_code=code, raw_label=code, reported_value=val / 1000.0, normalized_value_pkr=val, page_number=1))
        db.commit()

        _, hist_a, meta_a = get_verified_company_history_with_meta(db, comp_a.id, market_cap_pkr=50e9)
        assert hist_a == {} and meta_a["status"] == "INSUFFICIENT_VERIFIED_DATA"

        _, hist_b, meta_b = get_verified_company_history_with_meta(db, comp_b.id, market_cap_pkr=50e9)
        assert meta_b["status"] == "OK"
        assert meta_b["latest_verified_fy"] == 2024
        assert meta_b["valuation_data_warning"] == "STALE_PERIOD_FALLBACK"
        assert 2025 not in hist_b
    finally:
        db.close()

    # Also verify live DB blocks all insufficient-data companies cleanly (no silent fair values)
    live = SessionLocal()
    try:
        blocked = (
            live.query(Company.ticker, ValuationRun)
            .join(ValuationRun, ValuationRun.company_id == Company.id)
            .filter(ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE", ValuationRun.classification == "Insufficient Verified Data")
            .all()
        )
        expected_blocked = []
        for comp in live.query(Company).all():
            ann = (
                live.query(FinancialStatement)
                .filter(
                    FinancialStatement.company_id == comp.id,
                    FinancialStatement.period_type.in_(("FY", "ANNUAL")),
                    FinancialStatement.validation_status == "VERIFIED",
                )
                .all()
            )
            by_yr: Dict[Tuple[int, str], set] = defaultdict(set)
            for s in ann:
                by_yr[(s.fiscal_year, s.basis)].add(s.statement_type)
            if not any({"BS", "PL"}.issubset(st_types) for st_types in by_yr.values()):
                expected_blocked.append(comp.ticker)

        assert {t for t, _ in blocked} == set(expected_blocked)
        for t, vr in blocked:
            params = json.loads(vr.parameters_json)
            assert vr.is_applicable is False, f"{t} should not be applicable"
            assert params.get("fair_value") is None, f"{t} must have fair_value=None"
    finally:
        live.close()


@pytest.mark.parametrize("ticker", ALL_DB_TICKERS)
def test_system_wide_invariant_4_weight_integrity(ticker: str):
    """Invariant 4: For every valued COMPOSITE run, sum(normalized_weights)=1.0+-1e-6 and invalid models have weight 0."""
    db = SessionLocal()
    try:
        runs = (
            db.query(ValuationRun)
            .join(Company, Company.id == ValuationRun.company_id)
            .filter(Company.ticker == ticker, ValuationRun.model_type == "COMPOSITE")
            .all()
        )
        assert len(runs) >= 1, f"{ticker}: expected at least 1 COMPOSITE run, got 0"
        if any(vr.is_applicable for vr in runs):
            assert len(runs) == 3, f"{ticker}: expected BEAR/BASE/BULL COMPOSITE runs, got {len(runs)}"
        for vr in runs:
            params = json.loads(vr.parameters_json)
            if not vr.is_applicable:
                assert params.get("fair_value") is None
                continue
            weights = params.get("normalized_weights") or {}
            assert abs(sum(weights.values()) - 1.0) <= 1e-6, (
                f"{ticker} {vr.scenario}: weights do not sum to 1.0: {weights}"
            )
            disabled = set(params.get("disabled_models") or [])
            excluded = set((params.get("excluded_models") or {}).keys())
            for m_name, w in weights.items():
                assert w > 0.0
                assert m_name not in disabled
                assert m_name not in excluded

            if vr.scenario == "BASE":
                comp_models = params.get("component_models") or {}
                for m_name, m_out in comp_models.items():
                    iv = m_out.get("intrinsic_value_pkr")
                    st = m_out.get("status")
                    w = m_out.get("weight", 0.0)
                    if st != "VALID" or iv is None or iv <= 0:
                        assert w == 0.0, f"{ticker} BASE {m_name} invalid/non-positive (iv={iv}) has weight={w}"
    finally:
        db.close()


def test_system_wide_invariant_5_value_origin_and_provenance_integrity():
    """Invariant 5: Strict value_origin separation, full VERIFIED provenance, zero Q4/duplicates/corrupted D&A/date anomalies."""
    from sqlalchemy import func

    db = SessionLocal()
    try:
        # 1. Zero bogus Q4 statements
        assert db.query(FinancialStatement).filter(FinancialStatement.period_type == "Q4").count() == 0

        # 2. Zero duplicate statements or duplicate (statement_id, concept_code)
        dup_stmts = (
            db.query(FinancialStatement.company_id, FinancialStatement.fiscal_year, FinancialStatement.period_type, FinancialStatement.basis, FinancialStatement.statement_type)
            .group_by(FinancialStatement.company_id, FinancialStatement.fiscal_year, FinancialStatement.period_type, FinancialStatement.basis, FinancialStatement.statement_type)
            .having(func.count(FinancialStatement.id) > 1)
            .count()
        )
        assert dup_stmts == 0
        dup_items = (
            db.query(FinancialLineItem.statement_id, FinancialLineItem.concept_code)
            .group_by(FinancialLineItem.statement_id, FinancialLineItem.concept_code)
            .having(func.count(FinancialLineItem.id) > 1)
            .count()
        )
        assert dup_items == 0

        # 3. Strict value_origin & provenance completeness on all VERIFIED line items
        ver_items = (
            db.query(FinancialLineItem, FinancialStatement)
            .join(FinancialStatement, FinancialLineItem.statement_id == FinancialStatement.id)
            .filter(FinancialStatement.validation_status == "VERIFIED")
            .all()
        )
        assert len(ver_items) > 30000
        forbidden_da = (
            "deferred grant", "grant-in-aid", "grant in aid", "government grant",
            "transaction cost", "gain on sale", "ebitda", "deferred employee",
            "long term deposit", "accumulated depreciation", "accumulated amortisation",
            "accumulated amortization", "accumulated depletion",
        )
        for li, st in ver_items:
            assert li.value_origin in ("REPORTED", "DERIVED", "REPAIRED"), f"Unexpected VERIFIED origin {li.value_origin} on item {li.id}"
            assert li.raw_value_text is not None and len(li.raw_value_text.strip()) > 0, f"Missing raw_value_text on VERIFIED item {li.id}"
            assert li.bbox_json is not None, f"Missing bbox_json on VERIFIED item {li.id}"
            assert li.page_number is not None and li.page_number >= 1, f"Invalid page_number on VERIFIED item {li.id}"
            assert not (li.reported_value == 0.0 and li.raw_value_text.strip() in ("000", "'000")), f"Zero unit-header artifact on item {li.id}"
            if li.value_origin == "DERIVED":
                ev = json.loads(li.verification_evidence or "{}")
                assert ev.get("formula") and isinstance(ev.get("components"), list) and len(ev["components"]) >= 1, (
                    f"DERIVED item {li.id} ({li.concept_code}) missing machine-auditable JSON evidence"
                )
            if li.concept_code == "depreciation_amortisation":
                lbl_l = (li.raw_label or "").lower()
                assert not any(bad in lbl_l for bad in forbidden_da), f"Non-D&A item leaked into VERIFIED D&A: {li.raw_label!r}"

        # 4. All non-VERIFIED items must carry value_origin == 'UNVERIFIED'
        bad_unver = (
            db.query(FinancialLineItem)
            .join(FinancialStatement, FinancialLineItem.statement_id == FinancialStatement.id)
            .filter(FinancialStatement.validation_status != "VERIFIED", FinancialLineItem.value_origin != "UNVERIFIED")
            .count()
        )
        assert bad_unver == 0

        # 5. All VERIFIED period_end_dates must lie in [2015, 2027] and annuals must match company FYE month-end
        companies_fye = {c.id: (c.fiscal_year_end_month or 6) for c in db.query(Company).all()}
        for st in db.query(FinancialStatement).filter(FinancialStatement.validation_status == "VERIFIED").all():
            ped = st.period_end_date
            assert ped is not None and 2015 <= ped.year <= 2027, f"Invalid period_end_date {ped} on stmt {st.id}"
            fye = companies_fye.get(st.company_id, 6)
            if (st.period_type or "FY").upper() in ("FY", "ANNUAL"):
                assert ped.month == fye and ped.day >= 28, f"Annual date {ped} disagrees with FYE month {fye} on stmt {st.id}"
    finally:
        db.close()


def test_system_wide_invariant_6_coverage_and_summary_consistency():
    """Invariant 6: Strict PREFERRED-BASIS-ONLY 30-company latest-4-FY coverage (no CONSOLIDATED/UNCONSOLIDATED union inflation) & summary parity."""
    from sqlalchemy import case, func

    db = SessionLocal()
    try:
        ind_concepts = [
            ("BS", "total_assets"), ("BS", "total_equity"), ("BS", "total_liabilities"),
            ("PL", "turnover_net"), ("PL", "gross_profit"), ("PL", "profit_before_tax"), ("PL", "profit_after_tax"),
            ("CF", "net_cash_cfo"), ("CF", "capex"), ("CF", "depreciation_amortisation"),
        ]
        bank_concepts = [
            ("BS", "total_assets"), ("BS", "total_equity"), ("BS", "total_liabilities"),
            ("PL", "total_bank_income"), ("PL", "profit_before_tax"), ("PL", "profit_after_tax"),
            ("CF", "net_cash_cfo"),
        ]
        hits, total = 0, 0
        cap_h, cap_t, da_h, da_t = 0, 0, 0, 0
        for comp, sec in db.query(Company, Sector).join(Sector, Company.sector_id == Sector.id).all():
            concepts = bank_concepts if sec.code == "COMMERCIAL_BANKS" else ind_concepts
            # Determine strict preferred reporting basis per company (CONSOLIDATED if >=1 verified annual BS+PL in CONSOLIDATED, else UNCONSOLIDATED)
            cons_complete = (
                db.query(FinancialStatement.fiscal_year)
                .filter(
                    FinancialStatement.company_id == comp.id,
                    FinancialStatement.period_type.in_(("FY", "ANNUAL")),
                    FinancialStatement.validation_status == "VERIFIED",
                    FinancialStatement.basis == "CONSOLIDATED",
                )
                .group_by(FinancialStatement.fiscal_year)
                .having(
                    func.sum(case((FinancialStatement.statement_type == "BS", 1), else_=0)) > 0,
                    func.sum(case((FinancialStatement.statement_type == "PL", 1), else_=0)) > 0,
                )
                .count()
            )
            pref_basis = "CONSOLIDATED" if cons_complete > 0 else "UNCONSOLIDATED"

            fys = [
                r[0]
                for r in db.query(FinancialStatement.fiscal_year)
                .filter(
                    FinancialStatement.company_id == comp.id,
                    FinancialStatement.period_type.in_(("FY", "ANNUAL")),
                    FinancialStatement.validation_status == "VERIFIED",
                    FinancialStatement.basis == pref_basis,
                )
                .distinct()
                .order_by(FinancialStatement.fiscal_year.desc())
                .limit(4)
                .all()
            ]
            for fy in fys:
                rows = (
                    db.query(FinancialStatement.statement_type, FinancialLineItem.concept_code)
                    .join(FinancialLineItem, FinancialLineItem.statement_id == FinancialStatement.id)
                    .filter(
                        FinancialStatement.company_id == comp.id,
                        FinancialStatement.fiscal_year == fy,
                        FinancialStatement.period_type.in_(("FY", "ANNUAL")),
                        FinancialStatement.validation_status == "VERIFIED",
                        FinancialStatement.basis == pref_basis,
                    )
                    .all()
                )
                present = {(st_t, code) for st_t, code in rows}
                for st_t, code in concepts:
                    total += 1
                    ok = (st_t, code) in present or (code == "turnover_net" and ("PL", "total_bank_income") in present)
                    if ok:
                        hits += 1
                    if code == "capex":
                        cap_t += 1
                        cap_h += int(ok)
                    elif code == "depreciation_amortisation":
                        da_t += 1
                        da_h += int(ok)

        # Honest strict preferred-basis-only floors (no basis-union inflation!) — Stage 8 Closure >=95% overall, >90% D&A
        assert hits / total >= 0.95, f"Strict preferred-basis coverage {hits}/{total} ({hits/total*100:.2f}%) < 95%"
        assert cap_h / cap_t >= 0.95, f"Strict preferred-basis CapEx coverage {cap_h}/{cap_t} ({cap_h/cap_t*100:.1f}%) < 95%"
        assert da_h / da_t >= 0.90, f"Strict preferred-basis D&A coverage {da_h}/{da_t} ({da_h/da_t*100:.1f}%) < 90%"

        # Authoritative single-source-of-truth check: ingestion_summary.json == live DB
        from backend.app.core import ROOT_DIR as _ROOT_DIR
        ing_path = _ROOT_DIR / "data" / "processed" / "ingestion_summary.json"
        ing = json.loads(ing_path.read_text(encoding="utf-8"))
        assert ing["statements_persisted"] == db.query(FinancialStatement).count()
        assert ing["line_items_persisted"] == db.query(FinancialLineItem).count()
        assert ing["verified"] == db.query(FinancialStatement).filter(FinancialStatement.validation_status == "VERIFIED").count()
    finally:
        db.close()


def test_system_wide_invariant_7_frozen_independent_blind_benchmark():
    """Invariant 7: Locked SHA-256 independent PDF ground-truth blind benchmark (Native-Text and OCR evaluated separately)."""
    import hashlib
    from backend.app.core import ROOT_DIR as _ROOT_DIR

    bench_path = _ROOT_DIR / "data" / "golden_set" / "independent_frozen_blind_benchmark.json"
    raw = bench_path.read_bytes()
    actual_sha = hashlib.sha256(raw).hexdigest()
    assert actual_sha == "0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e", (
        f"Frozen independent blind benchmark SHA-256 drifted: {actual_sha}"
    )
    bench = json.loads(raw.decode("utf-8"))
    obs_list = bench["observations"]
    assert len(obs_list) == 165

    db = SessionLocal()
    try:
        stats = {k: {"total": 0, "ver_found": 0, "ver_exact": 0, "any_exact": 0} for k in ("NATIVE", "OCR")}
        for obs in obs_list:
            b = stats[obs["pdf_type"]]
            b["total"] += 1
            stmts = (
                db.query(FinancialStatement)
                .join(Company, Company.id == FinancialStatement.company_id)
                .filter(
                    Company.ticker == obs["ticker"],
                    FinancialStatement.fiscal_year == obs["fiscal_year"],
                    FinancialStatement.period_type == obs["period_type"],
                    FinancialStatement.basis == obs["basis"],
                    FinancialStatement.statement_type == obs["statement_type"],
                )
                .all()
            )
            stmts.sort(key=lambda s: (0 if s.validation_status == "VERIFIED" else (1 if s.validation_status == "REVIEW_REQUIRED" else 2), -s.id))
            li_hit = None
            v_stat = None
            for st in stmts:
                li = (
                    db.query(FinancialLineItem)
                    .filter(FinancialLineItem.statement_id == st.id, FinancialLineItem.concept_code == obs["concept_code"])
                    .first()
                )
                if li is not None:
                    li_hit = li
                    v_stat = st.validation_status
                    break
            if li_hit is None:
                continue
            exp = float(obs["expected_normalized_pkr"])
            rel_err = abs(float(li_hit.normalized_value_pkr) - exp) / max(abs(exp), 1.0)
            ok = rel_err <= float(bench.get("tolerance_rel", 0.005))
            if ok:
                b["any_exact"] += 1
            if v_stat == "VERIFIED":
                b["ver_found"] += 1
                if ok:
                    b["ver_exact"] += 1

        # Separate reporting & strict thresholds for Native-Text vs Pure Scanned OCR
        nat = stats["NATIVE"]
        ocr = stats["OCR"]
        assert nat["ver_found"] == nat["total"] == 138
        assert nat["ver_exact"] / nat["ver_found"] >= 0.995
        assert ocr["ver_found"] == ocr["total"] == 27
        assert ocr["ver_exact"] / ocr["ver_found"] >= 0.995
        assert ocr["any_exact"] / ocr["total"] >= 0.995
    finally:
        db.close()


def test_system_wide_invariant_8_basis_scale_and_audit_log_integrity():
    """Invariant 8: Zero CONS==UNCO same-page collisions, zero OCR PAT>>Rev garble, and active StatementAuditLog + restatement tracking."""
    from backend.app.core import StatementAuditLog

    db = SessionLocal()
    try:
        # 1. Zero CONSOLIDATED statements duplicating an UNCONSOLIDATED statement's (source_doc_sha256, min_page)
        all_stmts = db.query(FinancialStatement).all()
        min_pg: Dict[int, int] = {}
        for sid, pgn in db.query(FinancialLineItem.statement_id, FinancialLineItem.page_number).filter(FinancialLineItem.page_number.isnot(None)).all():
            if sid not in min_pg or pgn < min_pg[sid]:
                min_pg[sid] = pgn
        unco_sigs = {
            (s.company_id, s.fiscal_year, s.period_type, s.statement_type, s.source_doc_sha256, min_pg[s.id])
            for s in all_stmts
            if s.basis == "UNCONSOLIDATED" and s.id in min_pg
        }
        cons_dups = [
            s.id for s in all_stmts
            if s.basis == "CONSOLIDATED" and s.id in min_pg
            and (s.company_id, s.fiscal_year, s.period_type, s.statement_type, s.source_doc_sha256, min_pg[s.id]) in unco_sigs
        ]
        assert cons_dups == [], f"Found CONSOLIDATED statements duplicating UNCONSOLIDATED pages: {cons_dups}"

        # 2. Zero VERIFIED PL statements with internal OCR garble (|PAT| > 20x |Rev|)
        ver_pls = [s.id for s in all_stmts if s.validation_status == "VERIFIED" and s.statement_type == "PL"]
        pl_vals: Dict[int, Dict[str, float]] = defaultdict(dict)
        for sid, cc, val in db.query(FinancialLineItem.statement_id, FinancialLineItem.concept_code, FinancialLineItem.normalized_value_pkr).filter(
            FinancialLineItem.statement_id.in_(ver_pls),
            FinancialLineItem.concept_code.in_(("turnover_net", "total_bank_income", "profit_after_tax")),
        ).all():
            pl_vals[sid][cc] = float(val)
        garbled = [
            sid for sid, vm in pl_vals.items()
            if (vm.get("turnover_net") or vm.get("total_bank_income"))
            and vm.get("profit_after_tax") is not None
            and abs(vm["profit_after_tax"]) > abs(vm.get("turnover_net") or vm.get("total_bank_income")) * 20.0
        ]
        assert garbled == [], f"Found VERIFIED PL statements with internal magnitude garble: {garbled}"

        # 3. StatementAuditLog and is_restated tracking are active and populated
        assert db.query(StatementAuditLog).count() >= 100
        assert db.query(FinancialStatement).filter(FinancialStatement.is_restated == True).count() >= 1
    finally:
        db.close()


def test_system_wide_invariant_9_extended_ocr_benchmark_and_stage8_closure_records():
    """Invariant 9: Locked SHA-256 140-obs Extended OCR Benchmark (5 scanned Annuals + 6 scanned Interims) & Stage 8 Closure DB integrity."""
    import hashlib
    from backend.app.core import ROOT_DIR as _ROOT_DIR

    # 1. Extended OCR benchmark file SHA-256 locked & zero company overlap with original 3 OCR companies
    ext_path = _ROOT_DIR / "data" / "golden_set" / "independent_frozen_ocr_extended_benchmark.json"
    raw = ext_path.read_bytes()
    actual_sha = hashlib.sha256(raw).hexdigest()
    assert actual_sha == "a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107", (
        f"Extended frozen OCR benchmark SHA-256 drifted: {actual_sha}"
    )
    ext_bench = json.loads(raw.decode("utf-8"))
    ext_obs = ext_bench["observations"]
    assert len(ext_obs) == 140
    ext_tickers = {o["ticker"] for o in ext_obs}
    assert len(ext_tickers) == 11
    assert ext_tickers.isdisjoint({"EFERT", "SSGC", "PAEL"})
    assert sum(1 for o in ext_obs if o["document_kind"] == "ANNUAL") == 68
    assert sum(1 for o in ext_obs if o["document_kind"] == "INTERIM") == 72

    db = SessionLocal()
    try:
        # 2. Zero date anomalies (<2015 or >2027) across ALL statements in DB (verified or not)
        bad_dates = (
            db.query(FinancialStatement)
            .filter(
                (FinancialStatement.period_end_date < dt.date(2015, 1, 1))
                | (FinancialStatement.period_end_date > dt.date(2027, 6, 30))
            )
            .count()
        )
        assert bad_dates == 0, f"Found {bad_dates} statements with out-of-range period_end_date"

        # 3. PRL H1 FY2023 verified replacement (130.35B cumulative H1, not 24.26B Q2 FY2022 standalone)
        prl_pl = (
            db.query(FinancialStatement)
            .join(Company, Company.id == FinancialStatement.company_id)
            .filter(
                Company.ticker == "PRL",
                FinancialStatement.fiscal_year == 2023,
                FinancialStatement.period_type == "H1",
                FinancialStatement.basis == "UNCONSOLIDATED",
                FinancialStatement.statement_type == "PL",
                FinancialStatement.validation_status == "VERIFIED",
            )
            .first()
        )
        assert prl_pl is not None
        assert prl_pl.period_end_date == dt.date(2022, 12, 31)
        assert prl_pl.source_file_name == "PRL_Quarterly_Period_Ended_2022-12-31_HalfYearly_d86065.pdf"
        prl_items = {
            li.concept_code: float(li.normalized_value_pkr)
            for li in db.query(FinancialLineItem).filter(FinancialLineItem.statement_id == prl_pl.id).all()
        }
        assert abs(prl_items["turnover_net"] - 130_349_300_000.0) <= 1_000_000.0
        assert abs(prl_items["profit_after_tax"] - 759_095_000.0) <= 1_000_000.0

        # 4. HUBC Q1 FY2027 Consolidated PL corrected (22.11B revenue, not 8.00B Gross Profit)
        hubc_pl = (
            db.query(FinancialStatement)
            .join(Company, Company.id == FinancialStatement.company_id)
            .filter(
                Company.ticker == "HUBC",
                FinancialStatement.fiscal_year == 2027,
                FinancialStatement.period_type == "Q1",
                FinancialStatement.basis == "CONSOLIDATED",
                FinancialStatement.statement_type == "PL",
                FinancialStatement.validation_status == "VERIFIED",
            )
            .first()
        )
        assert hubc_pl is not None
        hubc_rev = (
            db.query(FinancialLineItem.normalized_value_pkr)
            .filter(FinancialLineItem.statement_id == hubc_pl.id, FinancialLineItem.concept_code == "turnover_net")
            .scalar()
        )
        assert abs(float(hubc_rev) - 22_108_608_000.0) <= 1_000_000.0

        # 5. Stage 8 Closure newly verified key BS & D&A/CapEx anchors
        spot_anchors = [
            ("TREET", 2026, "CONSOLIDATED", "BS", "total_liabilities", 16_464_176_000.0),
            ("FFC", 2023, "CONSOLIDATED", "BS", "total_equity", 150_083_453_000.0),
            ("MARI", 2024, "CONSOLIDATED", "CF", "depreciation_amortisation", 9_882_388_000.0),
            ("PPL", 2026, "CONSOLIDATED", "CF", "depreciation_amortisation", 19_512_335_000.0),
            ("EFERT", 2025, "CONSOLIDATED", "CF", "depreciation_amortisation", 5_255_012_000.0),
            ("FCCL", 2023, "UNCONSOLIDATED", "CF", "capex", -33_903_442_000.0),
        ]
        for tk, fy, bas, st_t, cc, exp_v in spot_anchors:
            st_obj, imap = _load_statement_and_items(db, tk, fy, bas, st_t)
            assert st_obj.validation_status == "VERIFIED"
            assert cc in imap, f"Missing {cc} on {tk} FY{fy} {bas} {st_t}"
            assert abs(float(imap[cc].normalized_value_pkr) - exp_v) / max(abs(exp_v), 1.0) <= 0.005
    finally:
        db.close()


def test_provenance_api_exposes_value_origin_and_evidence():
    """Provenance and Financials API endpoints expose value_origin, raw_value_text, and verification_evidence."""
    resp = client.get("/api/v1/companies/LUCK/provenance")
    assert resp.status_code == 200
    payload = resp.json()
    cells = payload.get("records") or []
    assert len(cells) > 0
    origins = {c.get("value_origin") for c in cells}
    assert origins.issubset({"REPORTED", "DERIVED", "REPAIRED", "UNVERIFIED"})
    assert "REPORTED" in origins
    assert all("raw_value_text" in c and "verification_evidence" in c for c in cells[:20])

    r_fin = client.get("/api/v1/financials/LUCK")
    assert r_fin.status_code == 200
    stmts = r_fin.json().get("statements") or {}
    pl_rows = stmts.get("PL") or []
    assert len(pl_rows) > 0
    first_cell = next(iter(pl_rows[0]["values"].values()))
    assert "value_origin" in first_cell and "verification_status" in first_cell


def test_stage9_cross_endpoint_consistency_basis_and_trade_readiness():
    """Stage 9: All 30 stocks are 100% consistent across /universe, /screener, /valuation, /companies, /ratios, /financials."""
    univ = {c["ticker"]: c for c in client.get("/api/v1/universe").json()["constituents"]}
    scr = {c["ticker"]: c for c in client.get("/api/v1/screener").json()["results"]}
    assert len(univ) == 30 and len(scr) == 30

    for ticker in sorted(univ.keys()):
        rv = client.get(f"/api/v1/valuation/{ticker}").json()
        rc = client.get(f"/api/v1/companies/{ticker}").json()
        rr = client.get(f"/api/v1/ratios/{ticker}").json()
        rf = client.get(f"/api/v1/financials/{ticker}").json()

        assert univ[ticker]["trade_readiness_status"] == scr[ticker]["trade_readiness_status"] == rv["trade_readiness"]["status"] == rc["trade_readiness"]["status"]
        assert univ[ticker]["fair_value"] == scr[ticker]["fair_value"] == rv["fair_value"]
        assert rv["basis"] == rr["selected_basis"] == rf["selected_basis"]
        assert all(y <= 2026 for y in univ[ticker]["years_covered"]), f"{ticker} leaked interim year into annual years_covered"

    # Single-model fallbacks & SSGC incomplete CF MUST be RESEARCH_ONLY
    for demoted in ("PAEL", "SSGC", "TREET"):
        assert univ[demoted]["trade_readiness_status"] == "RESEARCH_ONLY"

    # FFL must honestly classify as Potentially Overvalued (never hidden as High Uncertainty)
    assert univ["FFL"]["classification"] == "Potentially Overvalued"
    assert "OVERVALUED_VS_BASE_FV" in univ["FFL"]["risk_flags"]


def test_stage9_compare_margins_security_headers_and_ml_disabled_gate():
    """Stage 9: /compare margins populated, HTTP security headers present, and ML strictly DISABLED."""
    r_h = client.get("/api/v1/health")
    assert r_h.headers.get("x-content-type-options") == "nosniff"
    assert r_h.headers.get("x-frame-options") == "DENY"
    assert r_h.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert r_h.headers.get("permissions-policy") is not None
    assert r_h.headers.get("strict-transport-security") is not None
    assert r_h.headers.get("cache-control") == "no-store"

    r_cmp = client.get("/api/v1/compare?tickers=LUCK,DGKC,MEBL")
    assert r_cmp.status_code == 200
    assert r_cmp.headers.get("cache-control") == "public, max-age=60"
    by_t = {c["ticker"]: c for c in r_cmp.json()["companies"]}
    assert by_t["LUCK"]["metrics"]["gross_profit_margin"] is not None
    assert by_t["LUCK"]["metrics"]["net_profit_margin"] is not None
    assert by_t["MEBL"]["metrics"]["net_profit_margin"] is not None

    r_ml = client.get("/api/v1/ml/experiments").json()
    assert r_ml["ml_promotion_status"] == "DISABLED"
    assert r_ml["any_model_beats_baseline"] is False


def test_stage9_frozen_stage8_benchmarks_unchanged():
    """Stage 9 Protection Gate: Both frozen Stage 8 benchmarks retain exact untouched SHA-256 hashes."""
    import hashlib
    from backend.app.core import ROOT_DIR

    b1 = hashlib.sha256((ROOT_DIR / "data/golden_set/independent_frozen_blind_benchmark.json").read_bytes()).hexdigest()
    b2 = hashlib.sha256((ROOT_DIR / "data/golden_set/independent_frozen_ocr_extended_benchmark.json").read_bytes()).hexdigest()
    assert b1 == "0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e"
    assert b2 == "a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107"


def test_stage10_security_cors_rate_limiting_shariah_and_live_monitor_health():
    """Stage 10: Scoped CORS (blocks rogue *.vercel.app), 429 sliding-window rate limit, CSP, Shariah provenance, and live monitor health."""
    from backend.app.main import reset_rate_limiter

    reset_rate_limiter()
    try:
        # 1. Scoped CORS: allows psx-kmi30.vercel.app (without credentials), blocks rogue *.vercel.app
        r_ok = client.get("/api/v1/market/macro", headers={"Origin": "https://psx-kmi30.vercel.app"})
        assert r_ok.status_code == 200
        assert r_ok.headers.get("access-control-allow-origin") == "https://psx-kmi30.vercel.app"
        assert r_ok.headers.get("access-control-allow-credentials") is None
        assert "default-src 'none'" in (r_ok.headers.get("content-security-policy") or "")
        assert r_ok.headers.get("x-ratelimit-limit") is not None

        r_bad = client.get("/api/v1/market/macro", headers={"Origin": "https://evil-attacker.vercel.app"})
        assert r_bad.headers.get("access-control-allow-origin") is None

        # 2. Sliding-window rate limiter enforces 30 POST/min per real IP -> 31st returns 429 + Retry-After
        test_ip_hdr = {"X-Forwarded-For": "203.0.113.77"}
        for i in range(30):
            rp = client.post("/api/v1/valuation/LUCK/simulate", json={"risk_free_rate": 0.1285}, headers=test_ip_hdr)
            assert rp.status_code == 200, f"Unexpected status on req {i+1}: {rp.status_code}"
        rp_429 = client.post("/api/v1/valuation/LUCK/simulate", json={"risk_free_rate": 0.1285}, headers=test_ip_hdr)
        assert rp_429.status_code == 429
        assert rp_429.headers.get("retry-after") is not None
        assert rp_429.headers.get("x-ratelimit-remaining") == "0"

        # 3. Shariah API distinguishes verified Islamic bank, audited Fourth Schedule notes, conservative passes, proxy flags, and verified fails
        r_sh = client.get("/api/v1/shariah").json()
        summary = r_sh.get("classification_summary") or {}
        assert summary.get("VERIFIED_ISLAMIC_BANK") == 1
        assert summary.get("VERIFIED_NOTE_PASS") == 2
        assert summary.get("FAIL_VERIFIED_SCREEN") == 2
        assert summary.get("PROXY_FLAGGED_FOOTNOTE_REQUIRED") == 4
        assert summary.get("PASS_CONSERVATIVE_PROXY") == 21
        assert sum(summary.values()) == 30

        # 4. Health & System Status surface live PSX monitor checkpoint & rate-limiting telemetry
        r_h = client.get("/api/v1/health").json()
        assert r_h["live_monitor"]["run_status"] == "SUCCESS"
        assert r_h["live_monitor"]["tickers_succeeded"] == 30
        r_sys = client.get("/api/v1/system/status").json()
        assert r_sys["rate_limiting"]["enabled"] is True
        lm = r_sys["live_monitor"]
        assert lm["tickers_targeted"] == 30
        assert lm["tickers_succeeded"] == 30
        assert lm["tickers_failed"] == 0
        # Every synced ticker must be either a clean fresh-day insert or an idempotent verified duplicate
        assert (lm["new_prices_inserted"] + lm["duplicates_prevented"]) == 30
        # All same-day compared quotes must agree within 2% (0 genuine discrepancies)
        assert lm["dual_source_matches_within_2pct"] == lm["duplicates_prevented"]
        assert not any(
            a.get("code") == "DUAL_SOURCE_PRICE_DISCREPANCY"
            for a in (r_sys.get("live_monitor_alerts") or [])
        )

        # 5. Readiness vs Valuation Stance vs Investment Recommendation strictly separated
        r_ffl = client.get("/api/v1/valuation/FFL").json()
        assert r_ffl["trade_readiness"]["status"] == "TRADE_READY"
        assert r_ffl["trade_readiness"]["valuation_stance"] == "Potentially Overvalued"
        assert r_ffl["trade_readiness"]["investment_recommendation"] == "NONE_DECISION_SUPPORT_ONLY"
        assert r_ffl["macro_provenance"]["observation_date"] == "2026-11-04"
    finally:
        reset_rate_limiter()


def test_stage11_operational_closure_filings_ttm_csp_and_scheduler():
    """Stage 11 Integration: AIRLINK & FCCL Q1 FY2027 TTM, SSGC FY2026 CF VERIFIED, 0 pending PUCARS filings, SPA CSP & GHA workflow."""
    import json
    from pathlib import Path
    from backend.app.core import ROOT_DIR

    # 1. AIRLINK & FCCL unlocked to TTM (Q1 FY2027) -> 29/30 TTM coverage; SSGC FY2026 CF verified
    r_air = client.get("/api/v1/valuation/AIRLINK").json()
    assert r_air["base_period"] == "TTM (Q1 FY2027)"
    r_fccl = client.get("/api/v1/valuation/FCCL").json()
    assert r_fccl["base_period"] == "TTM (Q1 FY2027)"
    r_ssgc = client.get("/api/v1/valuation/SSGC").json()
    assert "INCOMPLETE_VERIFIED_STATEMENTS" not in (r_ssgc["trade_readiness"]["risk_flags"] or [])

    scr = client.get("/api/v1/screener").json()["results"]
    ttm_count = sum(1 for row in scr if (row.get("base_period") or "").startswith("TTM"))
    assert ttm_count >= 29

    # 2. Live monitor checkpoint reflects 30/30 synced and 0 pending PUCARS filings after ingestion
    cp = json.loads((ROOT_DIR / "data" / "processed" / "live_monitor_checkpoint.json").read_text(encoding="utf-8"))
    assert cp["run_status"] == "SUCCESS"
    assert cp["summary"]["tickers_succeeded"] == 30
    assert cp["summary"]["tickers_failed"] == 0
    assert cp["summary"]["new_filings_pending_count"] == 0

    # 3. Frontend vercel.json includes strict CSP & security headers; GitHub Actions scheduler present & valid
    fe_vj = json.loads((ROOT_DIR / "frontend" / "vercel.json").read_text(encoding="utf-8"))
    hdr_map = {h["key"]: h["value"] for h in fe_vj["headers"][0]["headers"]}
    assert "Content-Security-Policy" in hdr_map
    assert "https://psx-kmi30-api.vercel.app" in hdr_map["Content-Security-Policy"]
    assert hdr_map["X-Frame-Options"] == "DENY"

    gha = (ROOT_DIR / ".github" / "workflows" / "daily_psx_sync.yml").read_text(encoding="utf-8")
    assert "cron: '37 11 * * 1-5'" in gha
    assert "--mode cloud-sync" in gha
    assert "pyproject.toml" in gha


def test_stage11_2_postgres_url_pooling_masking_and_fallback_guard(monkeypatch):
    """Stage 11.2: Verify Neon/Supabase URL normalization, TLS enforcement, credential masking, NullPool, and zero silent SQLite fallback in production."""
    from backend.app.core import (
        is_pooled_postgres_url,
        is_postgres_url,
        mask_database_url,
        normalize_database_url,
        resolve_runtime_database_config,
    )

    # 1. Standard Neon / Supabase URL normalization + TLS enforcement
    raw_neon = "postgres://neondb_owner:SuperSecretPw123@ep-cool-pooler.ap-southeast-1.aws.neon.tech/neondb"
    norm = normalize_database_url(raw_neon)
    assert norm.startswith("postgresql+psycopg://")
    assert "sslmode=require" in norm
    assert is_postgres_url(norm) is True
    assert is_pooled_postgres_url(norm) is True

    # 2. Credential & hostname masking never leaks password, username, host, or connection params
    masked = mask_database_url(norm)
    assert "SuperSecretPw123" not in masked
    assert "neondb_owner" not in masked
    assert "ep-cool-pooler" not in masked
    assert "neon.tech" not in masked
    assert "sslmode" not in masked
    assert masked == "postgresql+psycopg://***@<redacted>"

    # 3. Localhost PG does not force sslmode=require
    local_norm = normalize_database_url("postgresql://user:pw@127.0.0.1:55432/testdb")
    assert local_norm == "postgresql+psycopg://user:pw@127.0.0.1:55432/testdb"

    # 4. Production VERCEL=1 with no PostgreSQL URL refuses silent SQLite fallback
    for k in ("DATABASE_URL", "DATABASE_URL_POOLED", "POSTGRES_URL", "ALLOW_LEGACY_SQLITE_PRODUCTION"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("VERCEL", "1")
    _, backend_kind, pool_mode, misconfig = resolve_runtime_database_config()
    assert backend_kind == "unconfigured"
    assert pool_mode == "disabled"
    assert misconfig is not None and "silent fallback" in misconfig.lower()

    # 5. Production VERCEL=1 with PostgreSQL pooled URL uses NullPool serverless mode
    monkeypatch.setenv("DATABASE_URL_POOLED", raw_neon)
    url_p, bk_p, pm_p, mis_p = resolve_runtime_database_config()
    assert bk_p == "postgresql"
    assert pm_p == "nullpool_serverless"
    assert mis_p is None
    assert "sslmode=require" in url_p


def test_stage11_2_cloud_worker_locking_recovery_and_db_artifacts():
    """Stage 11.2: Verify DB-backed pipeline_artifacts, distributed lease locking, crash recovery, and API freshness telemetry."""
    import datetime as dt
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from backend.app.core import (
        Base,
        PipelineLock,
        PipelineRun,
        invalidate_artifact_cache,
        load_pipeline_artifact,
        upsert_pipeline_artifact,
    )
    from backend.app.services.cloud_worker import (
        acquire_pipeline_lock,
        recover_interrupted_runs,
        release_pipeline_lock,
    )

    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng)
    Sess = sessionmaker(bind=eng)
    db = Sess()
    try:
        # 1. DB artifact upsert + retrieval + cache invalidation
        upsert_pipeline_artifact(db, "risk_analytics", {"stocks": {"PSO": {"adv_60d_pkr": 999_000_000}}}, source_run_id="r1")
        loaded = load_pipeline_artifact(db, "risk_analytics", allow_file_fallback=False)
        assert loaded is not None and loaded["stocks"]["PSO"]["adv_60d_pkr"] == 999_000_000

        # 2. Active lock blocks concurrent acquisition until released
        ok1, owner1, err1 = acquire_pipeline_lock(db, "test_lock", ttl_minutes=5)
        assert ok1 is True and err1 is None
        ok2, _, err2 = acquire_pipeline_lock(db, "test_lock", ttl_minutes=5)
        assert ok2 is False and err2 is not None and owner1 in err2
        release_pipeline_lock(db, "test_lock", owner1)

        # 3. Expired lock & orphaned RUNNING row recover cleanly
        past = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(minutes=30)
        db.add(PipelineLock(lock_name="test_lock", owner_id="dead_host:1", acquired_at=past, heartbeat_at=past, expires_at=past))
        db.add(PipelineRun(run_id="orphan_1", job_name="test_job", trigger_source="cron", status="RUNNING", started_at=past))
        db.commit()

        ok3, owner3, err3 = acquire_pipeline_lock(db, "test_lock", ttl_minutes=5)
        assert ok3 is True and err3 is None
        rec = recover_interrupted_runs(db, job_name="test_job")
        assert rec == 1
        row = db.query(PipelineRun).filter(PipelineRun.run_id == "orphan_1").first()
        assert row is not None and row.status == "INTERRUPTED"
        release_pipeline_lock(db, "test_lock", owner3)

        # 4. Health endpoint exposes dialect & data_freshness without regressing local SQLite mode
        h = client.get("/api/v1/health").json()
        assert h["db_backend"] == "sqlite"
        assert "data_freshness" in h
        assert h["data_freshness"]["last_run_status"] == "SUCCESS"
        assert h["data_freshness"]["last_run_failed"] is False
    finally:
        invalidate_artifact_cache()
        db.close()
        eng.dispose()


def test_stage12_1_b2_system_status_redaction_and_explicit_cors(monkeypatch):
    """Stage 12.1 B2: Verify /api/v1/system/status leaks zero DB URL/host/user/params and CORS enforces strict explicit allowlist."""
    import json
    from backend.app.core import ROOT_DIR, get_allowed_cors_origins, mask_database_url
    from backend.app.main import reset_rate_limiter

    reset_rate_limiter()
    try:
        # 1. /api/v1/system/status preserves operational telemetry and NEVER reveals URL/host/username/password/params
        r_sys = client.get("/api/v1/system/status")
        assert r_sys.status_code == 200
        body = r_sys.json()
        assert "database_url" not in body
        assert body["service_health"] == "online"
        assert body["database_status"] == "healthy"
        assert body["db_backend"] in ("sqlite", "postgresql")
        assert body["db_server_version"] is not None
        raw_txt = r_sys.text.lower()
        for forbidden in ("neon.tech", "neondb_owner", "postgresql://", "postgresql+psycopg://", "sslmode=", "password="):
            assert forbidden not in raw_txt

        # Verify mask_database_url redacts host, username, password, port, and params
        sample_url = "postgresql+psycopg://app_user:TopSecret99@ep-sample-pooler.ap-southeast-1.aws.neon.tech:5432/neondb?sslmode=require&options=x"
        masked = mask_database_url(sample_url)
        for forbidden in ("app_user", "TopSecret99", "ep-sample-pooler", "neon.tech", "5432", "sslmode", "options"):
            assert forbidden not in masked
        assert masked == "postgresql+psycopg://***@<redacted>"

        # 2. Explicit allowed origins (canonical prod, deliberate legacy prod alias, configured staging preview, localhost)
        allowed_origins = [
            "https://psx-kmi30.vercel.app",
            "https://undervalued-stock-prediction.vercel.app",
            "https://psx-kmi30-1esit4xyv-ranaayaanazam2005-1245.vercel.app",
            "http://localhost:5173",
        ]
        for origin in allowed_origins:
            r = client.get("/api/v1/market/macro", headers={"Origin": origin})
            assert r.status_code == 200
            assert r.headers.get("access-control-allow-origin") == origin
            assert r.headers.get("access-control-allow-credentials") is None

            # Preflight OPTIONS check
            pre = client.options(
                "/api/v1/valuation/LUCK/simulate",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "Content-Type",
                },
            )
            assert pre.status_code == 200
            assert pre.headers.get("access-control-allow-origin") == origin
            assert "POST" in (pre.headers.get("access-control-allow-methods") or "")
            assert pre.headers.get("access-control-allow-credentials") is None

        # 3. Unapproved third-party Vercel origins (including psx-kmi30-* spoofs!) are strictly rejected
        rejected_origins = [
            "https://evil-attacker.vercel.app",
            "https://psx-kmi30-evil.vercel.app",
            "https://psx-kmi30-attacker-999.vercel.app",
            "https://undervalued-stock-prediction-evil.vercel.app",
            "https://psx-kmi30.vercel.app.evil.com",
        ]
        for origin in rejected_origins:
            r = client.get("/api/v1/market/macro", headers={"Origin": origin})
            assert r.status_code == 200
            assert r.headers.get("access-control-allow-origin") is None

            pre = client.options(
                "/api/v1/market/macro",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                },
            )
            assert pre.headers.get("access-control-allow-origin") is None

        # 4. CORS_ALLOWED_ORIGINS env helper merges explicit HTTPS origins and rejects wildcards / insecure non-local HTTP
        monkeypatch.setenv(
            "CORS_ALLOWED_ORIGINS",
            "https://psx-kmi30-preview2.vercel.app, *, https://*.vercel.app, http://evil.example.com, https://psx-kmi30.vercel.app/",
        )
        merged = get_allowed_cors_origins()
        assert "https://psx-kmi30-preview2.vercel.app" in merged
        assert not any("*" in o for o in merged)
        assert "http://evil.example.com" not in merged
        assert merged.count("https://psx-kmi30.vercel.app") == 1

        # 5. frontend/vercel.json applies strict Production CSP to both canonical and legacy Production aliases
        fe_vj = json.loads((ROOT_DIR / "frontend" / "vercel.json").read_text(encoding="utf-8"))
        prod_hosts = {
            cond["value"]
            for rule in fe_vj["headers"]
            for cond in rule.get("has", [])
            if cond.get("type") == "host"
        }
        assert "psx-kmi30.vercel.app" in prod_hosts
        assert "undervalued-stock-prediction.vercel.app" in prod_hosts
    finally:
        reset_rate_limiter()


def test_stage12_1_b5_pg_advisory_lock_direct_pgbouncer_recovery_and_cleanup(monkeypatch, caplog):
    """Stage 12.1 B5: Verify dedicated direct PG advisory locking, PgBouncer-safe fallback, contention, connection loss recovery, and cleanup on exception/cancellation."""
    import datetime as dt
    import logging
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from backend.app.core import Base, PipelineLock, PipelineRun
    import backend.app.services.cloud_worker as cw

    caplog.set_level(logging.INFO)

    # Shared lock state simulating PostgreSQL server-side advisory lock registry across direct connections
    pg_lock_state = {"held_by": None, "connections": [], "sql_log": [], "xact_locks": 0}

    class FakeScalar:
        def __init__(self, val):
            self._val = val

        def scalar(self):
            return self._val

    class FakeDirectConn:
        def __init__(self, cid: int, *, fail_ping: bool = False):
            self.cid = cid
            self.closed = False
            self.fail_ping = fail_ping
            self.isolation_level = None
            self.unlock_called = False

        def execution_options(self, **kwargs):
            self.isolation_level = kwargs.get("isolation_level")
            return self

        def execute(self, stmt, params=None):
            sql = str(stmt)
            pg_lock_state["sql_log"].append((self.cid, sql))
            if self.closed:
                raise RuntimeError("connection already closed")
            if "SELECT 1" in sql:
                if self.fail_ping:
                    raise ConnectionResetError("Simulated TCP connection drop")
                return FakeScalar(1)
            if "pg_try_advisory_lock" in sql:
                if pg_lock_state["held_by"] is None:
                    pg_lock_state["held_by"] = self.cid
                    return FakeScalar(True)
                return FakeScalar(False)
            if "pg_advisory_unlock" in sql:
                self.unlock_called = True
                if pg_lock_state["held_by"] == self.cid:
                    pg_lock_state["held_by"] = None
                    return FakeScalar(True)
                return FakeScalar(False)
            return FakeScalar(None)

        def close(self):
            self.closed = True
            if pg_lock_state["held_by"] == self.cid:
                pg_lock_state["held_by"] = None

    class FakeDirectEngine:
        def __init__(self, url: str):
            self.url = url
            self.disposed = False

        def connect(self):
            cid = len(pg_lock_state["connections"]) + 1
            conn = FakeDirectConn(cid)
            pg_lock_state["connections"].append((self, conn))
            return conn

        def dispose(self):
            self.disposed = True

    class PgDialectSessionProxy:
        """Wraps a real in-memory SQLite Session while presenting PostgreSQL dialect & intercepting xact advisory locks."""

        def __init__(self, real_db, url_str: str):
            self._real = real_db
            self._url_str = url_str

        def get_bind(self):
            class _FakeUrl:
                def __init__(self, s):
                    self._s = s

                def render_as_string(self, hide_password=False):
                    return self._s

            class _FakeBind:
                class dialect:
                    name = "postgresql"

                def __init__(self, s):
                    self.url = _FakeUrl(s)

            return _FakeBind(self._url_str)

        def execute(self, stmt, params=None):
            sql = str(stmt)
            if "pg_try_advisory_xact_lock" in sql:
                pg_lock_state["xact_locks"] += 1
                pg_lock_state["sql_log"].append((0, sql))
                return FakeScalar(True)
            if "pg_try_advisory_lock" in sql:
                raise AssertionError("Session-level pg_try_advisory_lock MUST NEVER run on pooled session!")
            return self._real.execute(stmt, params or {})

        def query(self, *args, **kwargs):
            q = self._real.query(*args, **kwargs)
            # SQLite ignores FOR UPDATE; keep compatibility transparently
            orig_wfu = q.with_for_update
            q.with_for_update = lambda *a, **kw: q
            return q

        def __getattr__(self, name):
            return getattr(self._real, name)

    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng)
    Sess = sessionmaker(bind=eng)
    real_db = Sess()

    pooled_url = "postgresql+psycopg://neondb_owner:VerySecretPass123@ep-test-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    direct_url = "postgresql+psycopg://neondb_owner:VerySecretPass123@ep-test.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"

    monkeypatch.setattr(cw, "_create_direct_advisory_engine", lambda u: FakeDirectEngine(u))
    monkeypatch.setenv("DATABASE_URL", pooled_url)
    monkeypatch.setenv("DATABASE_URL_DIRECT", direct_url)

    try:
        db_pg = PgDialectSessionProxy(real_db, pooled_url)

        # 1. Direct lock acquisition uses non-pooled direct URL in AUTOCOMMIT mode even when worker session is pooled
        ok1, owner1, err1 = cw.acquire_pipeline_lock(db_pg, "stage12_lock", ttl_minutes=10)
        assert ok1 is True and err1 is None
        h1 = cw.get_active_advisory_handle("stage12_lock", owner1)
        assert h1 is not None
        assert h1.mode == "direct_session_lock"
        assert h1.engine is not None and "-pooler." not in h1.engine.url
        assert h1.connection is not None and h1.connection.isolation_level == "AUTOCOMMIT"
        assert pg_lock_state["held_by"] == 1

        # 2. Concurrent worker is rejected immediately and its dedicated direct connection/engine are closed & disposed
        ok2, _, err2 = cw.acquire_pipeline_lock(db_pg, "stage12_lock", ttl_minutes=10)
        assert ok2 is False and "advisory lock" in (err2 or "").lower()
        eng2, conn2 = pg_lock_state["connections"][1]
        assert conn2.closed is True and eng2.disposed is True

        # 3. Mid-run direct connection drop is detected by heartbeat_pipeline_lock and cleanly recovered
        eng1, conn1 = pg_lock_state["connections"][0]
        conn1.fail_ping = True
        assert cw.heartbeat_pipeline_lock(db_pg, "stage12_lock", owner1, ttl_minutes=10) is True
        assert conn1.closed is True and eng1.disposed is True
        h_rec = cw.get_active_advisory_handle("stage12_lock", owner1)
        assert h_rec is not None and h_rec.connection is not None and h_rec.connection.cid == 3
        assert pg_lock_state["held_by"] == 3

        # 4. If connection drops AND another worker grabs advisory lock, heartbeat returns False (safe abort)
        h_rec.connection.fail_ping = True
        pg_lock_state["held_by"] = 999  # foreign worker holds lock
        assert cw.heartbeat_pipeline_lock(db_pg, "stage12_lock", owner1, ttl_minutes=10) is False
        assert cw.get_active_advisory_handle("stage12_lock", owner1) is None
        pg_lock_state["held_by"] = None

        # 5. Release after completion cleans DB lease AND unlocks/closes/disposes direct connection
        cw.release_pipeline_lock(db_pg, "stage12_lock", owner1)
        assert real_db.query(PipelineLock).filter_by(lock_name="stage12_lock").first() is None

        # Re-acquire & verify clean normal unlock + dispose
        ok_n, owner_n, _ = cw.acquire_pipeline_lock(db_pg, "stage12_lock", ttl_minutes=10)
        assert ok_n is True
        h_n = cw.get_active_advisory_handle("stage12_lock", owner_n)
        eng_n, conn_n = h_n.engine, h_n.connection
        cw.release_pipeline_lock(db_pg, "stage12_lock", owner_n)
        assert conn_n.unlock_called is True and conn_n.closed is True and eng_n.disposed is True
        assert pg_lock_state["held_by"] is None

        # 6. Expired lease recovery works seamlessly with direct advisory locking
        past = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(minutes=45)
        real_db.add(PipelineLock(lock_name="stage12_lock", owner_id="crashed:1", acquired_at=past, heartbeat_at=past, expires_at=past))
        real_db.add(PipelineRun(run_id="crashed_run_1", job_name="stage12_lock", trigger_source="cron", status="RUNNING", started_at=past))
        real_db.commit()
        ok_exp, owner_exp, err_exp = cw.acquire_pipeline_lock(db_pg, "stage12_lock", ttl_minutes=10)
        assert ok_exp is True and err_exp is None
        assert cw.recover_interrupted_runs(db_pg, job_name="stage12_lock") == 1
        assert real_db.query(PipelineRun).filter_by(run_id="crashed_run_1").first().status == "INTERRUPTED"
        cw.release_pipeline_lock(db_pg, "stage12_lock", owner_exp)

        # 7. PgBouncer-only fallback (no direct URL): NEVER runs session pg_try_advisory_lock; uses pg_try_advisory_xact_lock
        monkeypatch.delenv("DATABASE_URL_DIRECT", raising=False)
        monkeypatch.delenv("DATABASE_URL_UNPOOLED", raising=False)
        monkeypatch.delenv("POSTGRES_URL_NON_POOLING", raising=False)
        monkeypatch.delenv("POSTGRES_URL", raising=False)
        ok_pb, owner_pb, err_pb = cw.acquire_pipeline_lock(db_pg, "stage12_pgb", ttl_minutes=10)
        assert ok_pb is True and err_pb is None
        assert pg_lock_state["xact_locks"] >= 1
        h_pb = cw.get_active_advisory_handle("stage12_pgb", owner_pb)
        assert h_pb is not None and h_pb.mode == "pgbouncer_xact_lock_plus_lease"
        cw.release_pipeline_lock(db_pg, "stage12_pgb", owner_pb)

        # 8. Lock release & cleanup on runtime exception AND cancellation (KeyboardInterrupt) in run_cloud_sync_pipeline
        import backend.app.services.market_data as md

        monkeypatch.setenv("DATABASE_URL_DIRECT", direct_url)
        monkeypatch.setattr(cw, "ensure_phase7_schema", lambda *a, **kw: None)

        def _boom(*a, **kw):
            raise RuntimeError("Simulated sync crash")

        monkeypatch.setattr(md, "sync_psx_daily_and_pucars", _boom)
        res_err = cw.run_cloud_sync_pipeline(
            trigger_source="test_exception",
            session_factory=lambda: PgDialectSessionProxy(Sess(), pooled_url),
        )
        assert res_err["run_status"] == "FAILED"
        assert pg_lock_state["held_by"] is None
        assert len(cw._ACTIVE_ADVISORY_HANDLES) == 0
        assert real_db.query(PipelineLock).filter_by(lock_name=cw.DEFAULT_LOCK_NAME).first() is None

        def _cancel(*a, **kw):
            raise KeyboardInterrupt("Simulated SIGTERM/SIGINT cancellation")

        monkeypatch.setattr(md, "sync_psx_daily_and_pucars", _cancel)
        with pytest.raises(KeyboardInterrupt):
            cw.run_cloud_sync_pipeline(
                trigger_source="test_cancel",
                session_factory=lambda: PgDialectSessionProxy(Sess(), pooled_url),
            )
        assert pg_lock_state["held_by"] is None
        assert len(cw._ACTIVE_ADVISORY_HANDLES) == 0
        assert real_db.query(PipelineLock).filter_by(lock_name=cw.DEFAULT_LOCK_NAME).first() is None
        cancel_run = real_db.query(PipelineRun).filter_by(trigger_source="test_cancel").first()
        assert cancel_run is not None and cancel_run.status == "INTERRUPTED"

        # 9. Zero credentials, passwords, or Neon hostnames ever appear in worker logs
        all_logs = "\n".join(rec.getMessage() for rec in caplog.records)
        for secret_frag in ("VerySecretPass123", "neondb_owner", "ep-test", "neon.tech"):
            assert secret_frag not in all_logs
    finally:
        cw._ACTIVE_ADVISORY_HANDLES.clear()
        real_db.close()
        eng.dispose()


def test_stage12_1_dual_source_quote_validation_semantics(monkeypatch):
    """Stage 12.1: Verify fresh-day inserts, deterministic 30/30 same-day agreement, and genuine >2% mismatch detection."""
    import datetime as dt
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from backend.app.core import Base, Company, MarketObservation, Sector
    import backend.app.services.market_data as md

    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng)
    Sess = sessionmaker(bind=eng)
    db = Sess()

    try:
        sec = Sector(code="CEMENT", name="Cement")
        db.add(sec)
        db.flush()
        tickers = [f"T{i:02d}" for i in range(1, 31)]
        for i, t in enumerate(tickers, 1):
            c = Company(
                ticker=t,
                name=f"Company {t}",
                sector_id=sec.id,
                sector_name="Cement",
                shares_outstanding=100_000_000.0,
                latest_price_pkr=100.0 + i,
                latest_price_date=dt.date(2026, 12, 14),
                is_active_kmi30=True,
            )
            db.add(c)
            db.flush()
            db.add(
                MarketObservation(
                    company_id=c.id,
                    observation_date=dt.date(2026, 12, 14),
                    close_price_pkr=100.0 + i,
                    adjusted_close_pkr=100.0 + i,
                    shares_outstanding=100_000_000.0,
                    market_cap_pkr=(100.0 + i) * 100_000_000.0,
                    source="PSX Data Portal",
                )
            )
        db.commit()

        class _FakeResp:
            status_code = 200
            text = "x" * 1500

        import requests
        quote_map = {t: 101.0 + i for i, t in enumerate(tickers, 1)}
        monkeypatch.setattr(requests, "get", lambda *a, **kw: _FakeResp())
        monkeypatch.setattr(
            md,
            "parse_psx_company_page",
            lambda html, ticker: {
                "close_price_pkr": quote_map[ticker],
                "quote_date": "2026-12-15",
                "open_price_pkr": quote_map[ticker],
                "high_price_pkr": quote_map[ticker],
                "low_price_pkr": quote_map[ticker],
                "volume": 50000,
                "announcements": [],
            },
        )

        # Scenario 1: Fresh trading day — all 30 inserted cleanly, 0 duplicates, 0 dual-source mismatches
        cp1 = md.sync_psx_daily_and_pucars(tickers=tickers, polite_delay_sec=0, db_session=db)
        s1 = cp1["summary"]
        assert cp1["run_status"] == "SUCCESS"
        assert s1["tickers_succeeded"] == 30
        assert s1["new_prices_inserted"] == 30
        assert s1["duplicates_prevented"] == 0
        assert s1["dual_source_checked"] == 0
        assert s1["dual_source_matches_within_2pct"] == 0
        assert s1["dual_source_mismatches"] == 0
        assert not any(a["code"] == "DUAL_SOURCE_PRICE_DISCREPANCY" for a in cp1["alerts"])

        # Scenario 2: Same-day re-sync with prices within 2% -> exact 30/30 dual-source agreement
        quote_map["T01"] = quote_map["T01"] * 1.005  # +0.5% within 2% tolerance
        cp2 = md.sync_psx_daily_and_pucars(tickers=tickers, polite_delay_sec=0, db_session=db)
        s2 = cp2["summary"]
        assert s2["new_prices_inserted"] == 0
        assert s2["duplicates_prevented"] == 30
        assert s2["dual_source_checked"] == 30
        assert s2["dual_source_matches_within_2pct"] == 30
        assert s2["dual_source_mismatches"] == 0
        assert not any(a["code"] == "DUAL_SOURCE_PRICE_DISCREPANCY" for a in cp2["alerts"])

        # Scenario 3: Genuine >2% quote discrepancy on T01 MUST fail dual-source agreement & emit alert
        quote_map["T01"] = (101.0 + 1) * 1.15  # +15% mismatch > 2% tolerance
        cp3 = md.sync_psx_daily_and_pucars(tickers=tickers, polite_delay_sec=0, db_session=db)
        s3 = cp3["summary"]
        assert s3["duplicates_prevented"] == 30
        assert s3["dual_source_checked"] == 30
        assert s3["dual_source_matches_within_2pct"] == 29
        assert s3["dual_source_mismatches"] == 1
        disc_alerts = [a for a in cp3["alerts"] if a["code"] == "DUAL_SOURCE_PRICE_DISCREPANCY"]
        assert len(disc_alerts) == 1 and disc_alerts[0]["ticker"] == "T01"
    finally:
        from backend.app.core import invalidate_artifact_cache
        invalidate_artifact_cache()
        db.close()
        eng.dispose()


def test_stage12_2_encrypted_backup_retention_and_tamper_guards(tmp_path, monkeypatch):
    """Stage 12.2: Verify AES-256-GCM encryption/decryption, tamper & wrong-key rejection, >=30d retention pruning, and honest S3 config guard."""
    import base64
    import datetime as dt
    import json
    import secrets
    import scripts.pg_backup_ops as bk

    key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    wrong_key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")

    src = tmp_path / "sample.dump"
    src.write_bytes(b"PGDMP_SYNTHETIC_CUSTOM_ARCHIVE_" * 500)
    enc = tmp_path / "sample.dump.enc"
    dec = tmp_path / "restored.dump"

    meta = bk.encrypt_file_aes256_gcm(src, enc, key)
    assert meta["encryption_algorithm"] == "AES-256-GCM"
    assert meta["ciphertext_bytes"] > meta["plaintext_bytes"]
    assert src.read_bytes() != enc.read_bytes()

    dec_meta = bk.decrypt_file_aes256_gcm(
        enc,
        dec,
        key,
        expected_ciphertext_sha256=meta["ciphertext_sha256"],
        expected_plaintext_sha256=meta["plaintext_sha256"],
    )
    assert dec.read_bytes() == src.read_bytes()
    assert dec_meta["plaintext_sha256"] == meta["plaintext_sha256"]

    # Tampered ciphertext & wrong key MUST fail
    tampered = tmp_path / "tampered.dump.enc"
    b = bytearray(enc.read_bytes())
    b[-1] ^= 0xFF
    tampered.write_bytes(bytes(b))
    with pytest.raises(Exception):
        bk.decrypt_file_aes256_gcm(tampered, tmp_path / "bad1.dump", key)
    with pytest.raises(Exception):
        bk.decrypt_file_aes256_gcm(enc, tmp_path / "bad2.dump", wrong_key)

    # Vault storage & >=30-day minimum retention pruning
    vault = bk.LocalEncryptedVaultStorage(tmp_path / "vault")
    now = dt.datetime.now(dt.timezone.utc)
    man_fresh = tmp_path / "fresh.manifest.json"
    man_fresh.write_text(json.dumps({"backup_id": "bak_fresh", "created_at_utc": now.isoformat()}), encoding="utf-8")
    vault.put_backup("bak_fresh", enc, man_fresh)

    man_old = tmp_path / "old.manifest.json"
    man_old.write_text(json.dumps({"backup_id": "bak_old", "created_at_utc": (now - dt.timedelta(days=35)).isoformat()}), encoding="utf-8")
    vault.put_backup("bak_old", enc, man_old)

    man_20d = tmp_path / "d20.manifest.json"
    man_20d.write_text(json.dumps({"backup_id": "bak_20d", "created_at_utc": (now - dt.timedelta(days=20)).isoformat()}), encoding="utf-8")
    vault.put_backup("bak_20d", enc, man_20d)

    # Even if caller passes 7 days, MIN_RETENTION_DAYS (30) protects 20-day-old backup while pruning 35-day-old
    pruned = vault.prune_older_than(7)
    assert pruned == ["bak_old"]
    remaining_ids = {m["backup_id"] for m in vault.list_backups()}
    assert remaining_ids == {"bak_fresh", "bak_20d"}

    # Unconfigured S3 returns None cleanly (never fakes remote upload)
    for k in ("BACKUP_S3_BUCKET", "BACKUP_S3_ENDPOINT_URL", "BACKUP_S3_ACCESS_KEY_ID", "BACKUP_S3_SECRET_ACCESS_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert bk.S3CompatiblePrivateStorage.from_env() is None


def test_stage12_2_health_heartbeat_calendar_holidays_and_failure_modes(monkeypatch):
    """Stage 12.2: Verify dead-man's-switch state classification, weekend/holiday suppression, and honest notification reporting."""
    import datetime as dt
    import scripts.health_heartbeat as hh

    # 1. Healthy trading day post-close (Tue 2026-12-15 19:00 PKT = 14:00 UTC)
    tue_post = dt.datetime(2026, 12, 15, 14, 0, tzinfo=dt.timezone.utc)
    ok_snap = {
        "database": "healthy",
        "db_integrity": "ok",
        "newest_price_date": "2026-12-15",
        "data_freshness": {"latest_price_date": "2026-12-15", "last_run_status": "SUCCESS", "consecutive_failures": 0},
        "live_monitor": {"run_status": "SUCCESS", "tickers_failed": 0},
    }
    r_ok = hh.evaluate_health_snapshot(ok_snap, http_status=200, now_utc=tue_post)
    assert r_ok["state"] == "OK" and r_ok["actionable"] is False

    # 2. Weekend (Sat 2026-12-19) & Pakistan public holiday (Fri 2026-12-25 Quaid-e-Azam Day) produce ZERO false alerts
    sat_snap = {**ok_snap, "newest_price_date": "2026-12-18", "data_freshness": {"latest_price_date": "2026-12-18", "last_run_status": "SUCCESS", "consecutive_failures": 0}}
    r_sat = hh.evaluate_health_snapshot(sat_snap, http_status=200, now_utc=dt.datetime(2026, 12, 19, 14, 0, tzinfo=dt.timezone.utc))
    assert r_sat["state"] == "WEEKEND_OR_HOLIDAY_OK" and r_sat["actionable"] is False

    hol_snap = {**ok_snap, "newest_price_date": "2026-12-24", "data_freshness": {"latest_price_date": "2026-12-24", "last_run_status": "SUCCESS", "consecutive_failures": 0}}
    r_hol = hh.evaluate_health_snapshot(hol_snap, http_status=200, now_utc=dt.datetime(2026, 12, 25, 14, 0, tzinfo=dt.timezone.utc))
    assert r_hol["state"] == "WEEKEND_OR_HOLIDAY_OK" and r_hol["actionable"] is False

    # 3. Database outage (HTTP 503 / unhealthy) -> CRITICAL DATABASE_OUTAGE
    r_db = hh.evaluate_health_snapshot({"database": "unhealthy", "db_integrity": "error"}, http_status=503, now_utc=tue_post)
    assert r_db["state"] == "DATABASE_OUTAGE" and r_db["severity"] == "CRITICAL" and r_db["actionable"] is True

    # 4. Sync failure -> ERROR SYNC_FAILURE
    fail_snap = {**ok_snap, "data_freshness": {"latest_price_date": "2026-12-15", "last_run_status": "FAILED", "consecutive_failures": 1}}
    r_fail = hh.evaluate_health_snapshot(fail_snap, http_status=200, now_utc=tue_post)
    assert r_fail["state"] == "SYNC_FAILURE" and r_fail["severity"] == "ERROR" and r_fail["actionable"] is True

    # 5. Delayed/dropped scheduled run (Tue 19:00 PKT, DB healthy, but price still Mon 2026-12-14) -> SCHEDULE_DELAYED_OR_MISSED
    stale_snap = {**ok_snap, "newest_price_date": "2026-12-14", "data_freshness": {"latest_price_date": "2026-12-14", "last_run_status": "SUCCESS", "consecutive_failures": 0}}
    r_delay = hh.evaluate_health_snapshot(stale_snap, http_status=200, now_utc=tue_post)
    assert r_delay["state"] == "SCHEDULE_DELAYED_OR_MISSED" and r_delay["actionable"] is True

    # 6. Unconfigured external notifications report honestly (never fabricate delivery)
    monkeypatch.delenv("HEARTBEAT_WEBHOOK_URL", raising=False)
    monkeypatch.delenv("HEALTHCHECKS_PING_URL", raising=False)
    notif = hh.dispatch_external_notifications(r_delay)
    assert notif["external_notification_sent"] is False
    assert notif["webhook_configured"] is False and notif["healthchecks_configured"] is False


def test_stage12_2_vercelignore_hygiene_and_workflow_sha_pinning():
    """Stage 12.2: Verify .vercelignore excludes SQLite/backups/processed artifacts and all GitHub workflows pin 40-char SHAs."""
    import re
    from backend.app.core import ROOT_DIR

    vi = (ROOT_DIR / ".vercelignore").read_text(encoding="utf-8")
    for req in ("data/psx_kmi30.db", "**/*.db-wal", "**/*.db-shm", "data/backups/**", "data/extracted/**", "data/processed/**", "FINANCIAL DATASET/**"):
        assert req in vi, f"Missing .vercelignore exclusion: {req}"

    wf_dir = ROOT_DIR / ".github" / "workflows"
    wf_files = sorted(wf_dir.glob("*.yml"))
    assert {f.name for f in wf_files} >= {"daily_psx_sync.yml", "pg_encrypted_backup.yml", "health_heartbeat.yml"}
    uses_re = re.compile(r"^\s*uses:\s*([^\s#]+)", re.MULTILINE)
    sha40_re = re.compile(r"@[0-9a-f]{40}$")
    for wf in wf_files:
        txt = wf.read_text(encoding="utf-8")
        assert "permissions:\n  contents: read" in txt, f"Minimal permissions missing in {wf.name}"
        assert "upload-artifact" not in txt, f"Public artifact upload forbidden in {wf.name}"
        uses = uses_re.findall(txt)
        assert len(uses) >= 2
        for u in uses:
            assert sha40_re.search(u), f"Action not pinned to immutable 40-char commit SHA in {wf.name}: {u}"



