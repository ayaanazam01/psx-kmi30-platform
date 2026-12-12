"""Tests for Phase 9/6 FastAPI REST endpoints, Pydantic v2 ValuationResponse contracts, and downloadable reports."""

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.schemas.valuation import ValuationResponse

client = TestClient(app)


def test_health_check_endpoint():
    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    data = r_health.json()
    assert data["status"] == "online"
    assert data["database"] == "healthy"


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

    for stale_ticker in ("ENGROH",):
        r_st = client.get(f"/api/v1/valuation/{stale_ticker}")
        assert r_st.status_code == 200
        st = ValuationResponse.model_validate(r_st.json())
        assert st.valuation_status == "STALE_PERIOD_FALLBACK"
        assert st.valuation_data_warning == "STALE_PERIOD_FALLBACK"
        assert st.fiscal_year_used is not None
        assert st.latest_filing_fiscal_year is not None and st.fiscal_year_used < st.latest_filing_fiscal_year

    r_mari = client.get("/api/v1/valuation/MARI")
    assert r_mari.status_code == 200
    mari = ValuationResponse.model_validate(r_mari.json())
    assert mari.valuation_status in ("VERIFIED", "STALE_PERIOD_FALLBACK")
    assert mari.fair_value is not None and mari.fair_value > 0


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
