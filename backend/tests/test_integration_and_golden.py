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
    for ticker in ("FFC", "SAZEW"):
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
        assert abs(sum(m.normalized_weight for m in model.models if m.status == "VALID") - 1.0) <= 1e-5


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
                    # Positive taxation when PBT > 0 is ONLY allowed for genuine IAS 12 deferred tax credits (PAT = PBT + tax > PBT)
                    assert pat is not None and pat > eff_pbt, (
                        f"{ticker} FY{st.fiscal_year} {st.basis} positive income_tax={tax} when PBT={eff_pbt}, PAT={pat}"
                    )
                    assert abs((eff_pbt + tax) - pat) / max(1.0, abs(eff_pbt)) <= 0.005, (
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
            if {"BS", "PL", "CF"}.issubset(scales.keys()):
                unique_scales = {scales["BS"], scales["PL"], scales["CF"]}
                assert len(unique_scales) == 1, (
                    f"{ticker} {ptype} FY{fy} {basis} intra-filing scale clash: {scales}"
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
