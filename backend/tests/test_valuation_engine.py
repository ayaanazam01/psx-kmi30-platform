"""Tests for Phase 5 valuation engine, WACC, bank RIM, terminal growth cap, and circular debt."""

import datetime as dt
import json

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import settings
from backend.app.db.session import Base, SessionLocal
from backend.app.models.company import Company, Sector
from backend.app.models.financial_statement import FinancialLineItem, FinancialStatement
from backend.app.models.valuation import ValuationRun
from backend.app.services.valuation.valuation_engine import (
    blume_adjust_beta,
    compute_kd,
    compute_ke,
    compute_wacc,
    blend_composite_models,
    check_da_sanity,
    compute_bank_residual_income,
    compute_circular_debt_haircut,
    compute_cyclical_cycle_anchors,
    compute_dcf_sensitivity_grid,
    compute_effective_tax_rate,
    compute_fcff_dcf,
    compute_justified_pb,
    compute_two_stage_ddm,
    get_sector_model_weights,
    get_verified_company_history_with_meta,
)


def test_cost_of_capital_and_bank_wacc_exclusion():
    beta_adj = blume_adjust_beta(1.2)
    assert abs(beta_adj - (0.67 * 1.2 + 0.33)) < 1e-6

    ke = compute_ke(0.155, 0.065, 1.0, 0.04)
    assert abs(ke - 0.26) < 1e-6

    kd = compute_kd(1.5e9, 10e9)
    assert abs((kd or 0.0) - 0.15) < 1e-6

    wacc_corp = compute_wacc(ke, kd, 0.7, 0.3, 0.30, sector_code="CEMENT")
    assert wacc_corp is not None and 0.18 < wacc_corp < 0.24

    assert compute_wacc(ke, kd, 0.7, 0.3, 0.30, sector_code="COMMERCIAL_BANKS") is None


def test_dcf_terminal_growth_cap_and_circular_debt_haircut():
    dcf_clean = compute_fcff_dcf(
        base_fcff=20e9,
        stage1_growth=0.08,
        terminal_growth=0.09,  # Above hard cap 0.035 -> MUST be capped!
        wacc=0.22,
        cash_pkr=10e9,
        total_debt_pkr=5e9,
        minority_interest_pkr=0.0,
        trade_debts_pkr=50e9,
        circular_debt_haircut=0.0,
        shares_outstanding=1e9,
    )
    assert dcf_clean["terminal_growth_used"] == settings.MAX_TERMINAL_GROWTH

    dcf_haircut = compute_fcff_dcf(
        base_fcff=20e9,
        stage1_growth=0.08,
        terminal_growth=0.025,
        wacc=0.22,
        cash_pkr=10e9,
        total_debt_pkr=5e9,
        minority_interest_pkr=0.0,
        trade_debts_pkr=50e9,
        circular_debt_haircut=0.20,  # 10B haircut deducted from Equity Bridge
        shares_outstanding=1e9,
    )
    dcf_no_hc = compute_fcff_dcf(
        base_fcff=20e9,
        stage1_growth=0.08,
        terminal_growth=0.025,
        wacc=0.22,
        cash_pkr=10e9,
        total_debt_pkr=5e9,
        minority_interest_pkr=0.0,
        trade_debts_pkr=50e9,
        circular_debt_haircut=0.0,
        shares_outstanding=1e9,
    )
    assert dcf_haircut["circular_debt_haircut_pkr"] == 10e9
    assert abs((dcf_no_hc["intrinsic_value_pkr"] - dcf_haircut["intrinsic_value_pkr"]) - 10.0) < 0.05


def test_sensitivity_grid_and_bank_rim_and_ddm():
    grid = compute_dcf_sensitivity_grid(
        base_fcff=20e9,
        stage1_growth=0.08,
        base_wacc=0.22,
        base_tg=0.025,
        cash_pkr=10e9,
        total_debt_pkr=5e9,
        minority_interest_pkr=0.0,
        trade_debts_pkr=0.0,
        circular_debt_haircut=0.0,
        shares_outstanding=1e9,
    )
    assert len(grid["wacc_values"]) == 5
    assert len(grid["terminal_growth_values"]) == 5
    assert len(grid["matrix_pkr"]) == 5
    # Higher WACC must lower intrinsic value for the same terminal growth
    assert grid["matrix_pkr"][0][2] > grid["matrix_pkr"][4][2]

    rim = compute_bank_residual_income(bvps=120.0, normalized_roe=0.28, ke=0.24)
    assert rim["justified_pb"] > 1.0 and rim["intrinsic_value_pkr"] > 120.0

    ddm = compute_two_stage_ddm(base_dps=20.0, stage1_growth=0.08, terminal_growth=0.025, ke=0.24)
    assert ddm["intrinsic_value_pkr"] > 0.0


def test_verified_only_gate_blocks_unverified_and_flags_stale_fallback():
    """Requirement 1: Only VERIFIED (or APPROVED + audited) pass gate; REVIEW/REJECTED & scale anomalies blocked."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        sec = Sector(code="CEMENT", name="Cement", description="Cement")
        db.add(sec)
        db.flush()
        comp = Company(ticker="TESTC", name="Test Cement", sector_id=sec.id, sector_name="Cement", market_cap_pkr=100e9)
        db.add(comp)
        db.flush()

        # FY2024: VERIFIED BS + PL (valid 1000x scale)
        for st_t, code, val in [("BS", "total_assets", 80e9), ("PL", "turnover_net", 40e9)]:
            fs = FinancialStatement(
                company_id=comp.id, fiscal_year=2024, period_type="FY",
                period_end_date=dt.date(2024, 6, 30), filing_date=dt.date(2024, 10, 10),
                statement_type=st_t, basis="UNCONSOLIDATED", currency="PKR", reporting_scale=1000.0,
                source_doc_sha256="a"*64, source_file_name="t24.pdf", extraction_method="PYMUPDF_COORDS",
                validation_status="VERIFIED",
            )
            db.add(fs)
            db.flush()
            db.add(FinancialLineItem(statement_id=fs.id, concept_code=code, raw_label=code, reported_value=val/1000.0, normalized_value_pkr=val, page_number=1))

        # FY2025: REJECTED BS & REVIEW_REQUIRED PL -> MUST be blocked
        for st_t, status, code, val in [("BS", "REJECTED", "total_assets", 90e9), ("PL", "REVIEW_REQUIRED", "turnover_net", 50e9)]:
            fs = FinancialStatement(
                company_id=comp.id, fiscal_year=2025, period_type="FY",
                period_end_date=dt.date(2025, 6, 30), filing_date=dt.date(2025, 10, 10),
                statement_type=st_t, basis="UNCONSOLIDATED", currency="PKR", reporting_scale=1000.0,
                source_doc_sha256="b"*64, source_file_name="t25.pdf", extraction_method="PYMUPDF_COORDS",
                validation_status=status,
            )
            db.add(fs)
            db.flush()
            db.add(FinancialLineItem(statement_id=fs.id, concept_code=code, raw_label=code, reported_value=val/1000.0, normalized_value_pkr=val, page_number=1))

        # FY2026: VERIFIED label but 1.0x under-scaled (80M vs 100B mcap) -> MUST be blocked by scale gate
        for st_t, code, val in [("BS", "total_assets", 80e6), ("PL", "turnover_net", 40e6)]:
            fs = FinancialStatement(
                company_id=comp.id, fiscal_year=2026, period_type="FY",
                period_end_date=dt.date(2026, 6, 30), filing_date=dt.date(2026, 10, 10),
                statement_type=st_t, basis="UNCONSOLIDATED", currency="PKR", reporting_scale=1.0,
                source_doc_sha256="c"*64, source_file_name="t26.pdf", extraction_method="PYMUPDF_COORDS",
                validation_status="VERIFIED",
            )
            db.add(fs)
            db.flush()
            db.add(FinancialLineItem(statement_id=fs.id, concept_code=code, raw_label=code, reported_value=val, normalized_value_pkr=val, page_number=1))
        db.commit()

        _, hist, meta = get_verified_company_history_with_meta(db, comp.id, market_cap_pkr=100e9)
        assert meta["status"] == "OK"
        assert meta["latest_verified_fy"] == 2024
        assert meta["valuation_data_warning"] == "STALE_PERIOD_FALLBACK"
        assert 2025 not in hist and 2026 not in hist
        assert len(meta["scale_anomaly_blocked"]) == 2

        # Company with zero verified statements -> INSUFFICIENT_VERIFIED_DATA
        comp2 = Company(ticker="EMPTYC", name="Empty Co", sector_id=sec.id, sector_name="Cement", market_cap_pkr=10e9)
        db.add(comp2)
        db.commit()
        _, hist2, meta2 = get_verified_company_history_with_meta(db, comp2.id, market_cap_pkr=10e9)
        assert hist2 == {} and meta2["status"] == "INSUFFICIENT_VERIFIED_DATA"
    finally:
        db.close()


def test_icap_levy_effective_tax_rate_ffc_and_mlcf():
    """Requirement 2: ICAP levy_final_tax + income_tax standardized across pre- and post-FY2024."""
    t_pre, src_pre, _ = compute_effective_tax_rate({"profit_before_tax": 100.0, "income_tax": -38.0})
    t_post, src_post, _ = compute_effective_tax_rate({
        "profit_before_levy_and_tax": 100.0, "levy_final_tax": -10.0, "profit_before_tax": 90.0, "income_tax": -28.0
    })
    assert abs(t_pre - 0.38) < 1e-6 and src_pre == "VERIFIED_ICAP_EFFECTIVE"
    assert abs(t_post - 0.38) < 1e-6 and src_post == "VERIFIED_ICAP_EFFECTIVE"

    t_fb, src_fb, _ = compute_effective_tax_rate({"profit_before_tax": -50.0})
    assert t_fb == 0.39 and src_fb == "STATUTORY_FALLBACK"

    # Integration check against live verified DB rows for FFC & MLCF
    db = SessionLocal()
    try:
        for ticker, y_pre, y_post in [("FFC", 2023, 2025), ("MLCF", 2024, 2026)]:
            comp = db.query(Company).filter(Company.ticker == ticker).first()
            assert comp is not None
            _, hist, _ = get_verified_company_history_with_meta(db, comp.id, market_cap_pkr=comp.market_cap_pkr)
            r_pre, s1, _ = compute_effective_tax_rate(hist[y_pre])
            r_post, s2, _ = compute_effective_tax_rate(hist[y_post])
            assert s1 == "VERIFIED_ICAP_EFFECTIVE" and s2 == "VERIFIED_ICAP_EFFECTIVE"
            assert 0.30 <= r_pre <= 0.45 and 0.30 <= r_post <= 0.45
    finally:
        db.close()


def test_mebl_bank_routing_excludes_fcff_and_ev_ebitda():
    """Requirement 3: COMMERCIAL_BANKS (MEBL) uses RIM (55%), Justified P/B (30%), DDM (15%); no FCFF/EV-EBITDA."""
    w_bank, disabled = get_sector_model_weights("COMMERCIAL_BANKS")
    assert w_bank == {"RESIDUAL_INCOME": 0.55, "JUSTIFIED_PB": 0.30, "DDM_TWO_STAGE": 0.15}
    assert "DCF_FCFF" in disabled and "EV_EBITDA" in disabled

    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.ticker == "MEBL").first()
        base_run = db.query(ValuationRun).filter(
            ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE"
        ).first()
        assert base_run is not None and base_run.wacc is None and base_run.is_applicable is True
        params = json.loads(base_run.parameters_json)
        assert params["disabled_models"] == ["DCF_FCFF", "EV_EBITDA"]
        assert set(params["normalized_weights"].keys()) == {"RESIDUAL_INCOME", "JUSTIFIED_PB", "DDM_TWO_STAGE"}
        assert abs(sum(params["normalized_weights"].values()) - 1.0) < 1e-5
    finally:
        db.close()


def test_circular_debt_haircut_ssgc_pso_hubc():
    """Requirement 4: Circular-debt DSO excess receivables haircut applies transparently."""
    # Excess over 60d OMC benchmark: 200B - 365B*(60/365) = 140B; 30% haircut = 42B
    hc = compute_circular_debt_haircut(
        trade_debts_pkr=200e9, turnover_pkr=365e9, sector_code="OMC", haircut_lambda=0.30, shares_outstanding=1e9
    )
    assert hc["applicable"] is True and abs(hc["dso"] - 200.0) < 0.01
    assert abs(hc["excess_receivables_pkr"] - 140e9) < 1e4
    assert abs(hc["haircut_per_share"] - 42.0) < 0.01

    dcf_res = compute_fcff_dcf(
        base_fcff=50e9, stage1_growth=0.06, terminal_growth=0.025, wacc=0.22,
        cash_pkr=10e9, total_debt_pkr=5e9, minority_interest_pkr=0.0,
        trade_debts_pkr=200e9, circular_debt_haircut=0.30, shares_outstanding=1e9,
        turnover_pkr=365e9, sector_code="OMC",
    )
    assert dcf_res["status"] == "VALID"
    assert abs((dcf_res["unadjusted_fair_value"] - dcf_res["circular_debt_haircut_per_share"]) - dcf_res["adjusted_fair_value"]) <= 0.02

    # Check live DB exposes circular_debt_haircut_per_share on HUBC, PSO, SSGC consistently
    db = SessionLocal()
    try:
        for t in ("HUBC", "PSO", "SSGC"):
            comp = db.query(Company).filter(Company.ticker == t).first()
            base_run = db.query(ValuationRun).filter(
                ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE"
            ).first()
            params = json.loads(base_run.parameters_json)
            assert "unadjusted_fair_value" in params
            assert "circular_debt_haircut_per_share" in params
            assert "adjusted_fair_value" in params
            assert abs((params["unadjusted_fair_value"] - params["circular_debt_haircut_per_share"]) - params["adjusted_fair_value"]) <= 0.02
            if t == "HUBC":
                assert params["circular_debt_haircut_per_share"] > 0
    finally:
        db.close()


def test_mlcf_non_meaningful_dividend_disabled_and_weights_renormalized():
    """Requirement 5: MLCF disables DDM (NON_MEANINGFUL_DIVIDEND) and re-normalizes remaining weights to 1.0."""
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.ticker == "MLCF").first()
        base_run = db.query(ValuationRun).filter(
            ValuationRun.company_id == comp.id, ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE"
        ).first()
        ddm_run = db.query(ValuationRun).filter(
            ValuationRun.company_id == comp.id, ValuationRun.model_type == "DDM_TWO_STAGE", ValuationRun.scenario == "BASE"
        ).first()
        assert ddm_run is not None and ddm_run.is_applicable is False
        ddm_params = json.loads(ddm_run.parameters_json)
        assert ddm_params["intrinsic_value_pkr"] is None
        assert ddm_params["reason"] == "NON_MEANINGFUL_DIVIDEND"

        comp_params = json.loads(base_run.parameters_json)
        assert "DDM_TWO_STAGE" not in comp_params["normalized_weights"]
        assert abs(sum(comp_params["normalized_weights"].values()) - 1.0) < 1e-5
    finally:
        db.close()


def test_zero_negative_dcf_excluded_and_divergence_warning_triggered():
    """Requirement 6: Invalid/negative DCF & D&A anomalies excluded; >50% spread triggers divergence warning."""
    # D&A sanity guard catches D&A >= 0.60 * PPE
    assert check_da_sanity({"depreciation_amortisation": 70e9, "ppe": 100e9, "turnover_net": 200e9}) == (False, "DA_SCALE_ANOMALY")

    # Negative FCFF DCF -> status INVALID, intrinsic_value_pkr is None
    bad_dcf = compute_fcff_dcf(
        base_fcff=-5e8, stage1_growth=0.05, terminal_growth=0.025, wacc=0.22,
        cash_pkr=1e9, total_debt_pkr=2e9, minority_interest_pkr=0.0,
        trade_debts_pkr=0.0, circular_debt_haircut=0.0, shares_outstanding=4e8,
    )
    assert bad_dcf["status"] == "INVALID" and bad_dcf["intrinsic_value_pkr"] is None

    # Composite blend drops INVALID DCF, re-normalizes remaining weights to 1.0, and flags >50% divergence
    blend = blend_composite_models(
        model_outputs={
            "DCF_FCFF": bad_dcf,
            "RELATIVE_MULTIPLES": {"status": "VALID", "intrinsic_value_pkr": 155.0},
            "DDM_TWO_STAGE": {"status": "VALID", "intrinsic_value_pkr": 41.0},
        },
        base_weights={"DCF_FCFF": 0.50, "RELATIVE_MULTIPLES": 0.40, "DDM_TWO_STAGE": 0.10},
    )
    assert blend["status"] == "VALID"
    assert "DCF_FCFF" in blend["excluded_models"]
    assert abs(blend["normalized_weights"]["RELATIVE_MULTIPLES"] - 0.80) < 1e-6
    assert abs(blend["normalized_weights"]["DDM_TWO_STAGE"] - 0.20) < 1e-6
    assert abs(sum(blend["normalized_weights"].values()) - 1.0) < 1e-6
    assert blend["valuation_divergence_warning"] is True
    assert blend["divergence_details"]["spread_ratio"] > 0.50


def test_phase7_through_the_cycle_margin_fade_eliminates_peak_trough_distortion():
    """Phase 7: Cyclical DCF fades Stage-1 margins/CapEx smoothly to 8Y through-the-cycle median."""
    hist = {
        yr: {
            "turnover_net": 100e9,
            "operating_profit_ebit": 20e9,  # 20% through-the-cycle median margin
            "capex": 5e9,
            "depreciation_amortisation": 4e9,
        }
        for yr in range(2018, 2026)
    }

    # Case A: Cyclical peak (36% margin -> fades down toward 20%, lowering FV vs flat peak extrapolation)
    peak_facts = {
        "turnover_net": 100e9,
        "operating_profit_ebit": 36e9,
        "capex": 5e9,
        "depreciation_amortisation": 4e9,
    }
    anchors_peak = compute_cyclical_cycle_anchors(hist, peak_facts, eff_tax=0.35)
    assert anchors_peak is not None and anchors_peak["years_count"] == 8
    assert abs(anchors_peak["median_ebit_margin"] - 0.20) < 1e-6
    assert abs(anchors_peak["current_ebit_margin"] - 0.36) < 1e-6

    base_fcff_peak = 100e9 * (0.36 * (1.0 - 0.35) + 0.04 - 0.05)
    dcf_cyc_peak = compute_fcff_dcf(
        base_fcff=base_fcff_peak,
        stage1_growth=0.06,
        terminal_growth=0.03,
        wacc=0.20,
        cash_pkr=5e9,
        total_debt_pkr=10e9,
        minority_interest_pkr=0.0,
        trade_debts_pkr=0.0,
        circular_debt_haircut=0.0,
        shares_outstanding=1e9,
        turnover_pkr=100e9,
        sector_code="CEMENT",
        cyclical_anchors=anchors_peak,
    )
    dcf_raw_peak = compute_fcff_dcf(
        base_fcff=base_fcff_peak,
        stage1_growth=0.06,
        terminal_growth=0.03,
        wacc=0.20,
        cash_pkr=5e9,
        total_debt_pkr=10e9,
        minority_interest_pkr=0.0,
        trade_debts_pkr=0.0,
        circular_debt_haircut=0.0,
        shares_outstanding=1e9,
        turnover_pkr=100e9,
        sector_code="CEMENT",
        cyclical_anchors=None,
    )
    assert dcf_cyc_peak["status"] == "VALID" and dcf_cyc_peak["cyclical_normalization"] is not None
    margins_peak = [row["ebit_margin"] for row in dcf_cyc_peak["projections"]]
    assert margins_peak == sorted(margins_peak, reverse=True)
    assert abs(margins_peak[-1] - 0.20) < 1e-4
    assert dcf_cyc_peak["intrinsic_value_pkr"] < dcf_raw_peak["intrinsic_value_pkr"]

    # Case B: Cyclical trough (9% margin, positive FCFF -> fades upward toward 20%, raising FV)
    trough_facts = {
        "turnover_net": 100e9,
        "operating_profit_ebit": 9e9,
        "capex": 5e9,
        "depreciation_amortisation": 4e9,
    }
    anchors_trough = compute_cyclical_cycle_anchors(hist, trough_facts, eff_tax=0.35)
    base_fcff_trough = 100e9 * (0.09 * (1.0 - 0.35) + 0.04 - 0.05)
    dcf_cyc_trough = compute_fcff_dcf(
        base_fcff=base_fcff_trough,
        stage1_growth=0.06,
        terminal_growth=0.03,
        wacc=0.20,
        cash_pkr=5e9,
        total_debt_pkr=10e9,
        minority_interest_pkr=0.0,
        trade_debts_pkr=0.0,
        circular_debt_haircut=0.0,
        shares_outstanding=1e9,
        turnover_pkr=100e9,
        sector_code="CEMENT",
        cyclical_anchors=anchors_trough,
    )
    dcf_raw_trough = compute_fcff_dcf(
        base_fcff=base_fcff_trough,
        stage1_growth=0.06,
        terminal_growth=0.03,
        wacc=0.20,
        cash_pkr=5e9,
        total_debt_pkr=10e9,
        minority_interest_pkr=0.0,
        trade_debts_pkr=0.0,
        circular_debt_haircut=0.0,
        shares_outstanding=1e9,
        turnover_pkr=100e9,
        sector_code="CEMENT",
        cyclical_anchors=None,
    )
    assert dcf_cyc_trough["status"] == "VALID"
    margins_trough = [row["ebit_margin"] for row in dcf_cyc_trough["projections"]]
    assert margins_trough == sorted(margins_trough)
    assert abs(margins_trough[-1] - 0.20) < 1e-4
    assert dcf_cyc_trough["intrinsic_value_pkr"] > dcf_raw_trough["intrinsic_value_pkr"]

    # Case C: Negative base_fcff still rejected cleanly even with cyclical anchors
    dcf_neg = compute_fcff_dcf(
        base_fcff=-1e8,
        stage1_growth=0.06,
        terminal_growth=0.03,
        wacc=0.20,
        cash_pkr=5e9,
        total_debt_pkr=10e9,
        minority_interest_pkr=0.0,
        trade_debts_pkr=0.0,
        circular_debt_haircut=0.0,
        shares_outstanding=1e9,
        turnover_pkr=100e9,
        sector_code="CEMENT",
        cyclical_anchors=anchors_peak,
    )
    assert dcf_neg["status"] == "INVALID" and dcf_neg["intrinsic_value_pkr"] is None
