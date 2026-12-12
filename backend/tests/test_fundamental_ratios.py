"""Tests for Phase 3/7/8 fundamental ratios, forensics, Shariah screening, quant ranking, & walk-forward CV."""

import datetime as dt

from backend.app.services.ml.ml_pipeline import build_point_in_time_panel, purged_walk_forward_splits
from backend.app.services.quant.quant_scorer import _percentile_ranks
from backend.app.services.ratios.fundamental_engine import (
    compute_all_forensic_scores,
    compute_cagr,
    compute_company_ttm_snapshot,
    compute_company_year_metrics,
    compute_ttm_flow_and_ratios,
    compute_yoy_growth,
    evaluate_kmi30_compliance,
)


def test_growth_and_cagr_reject_non_positive_bases():
    g_ok, r_ok = compute_yoy_growth(120.0, 100.0)
    assert abs((g_ok or 0.0) - 0.20) < 1e-6 and r_ok is None

    g_bad, r_bad = compute_yoy_growth(50.0, -20.0)
    assert g_bad is None and r_bad is not None

    c_ok, cr_ok = compute_cagr(133.1, 100.0, 3)
    assert abs((c_ok or 0.0) - 0.10) < 1e-4 and cr_ok is None

    c_zero, cr_zero = compute_cagr(100.0, 0.0, 3)
    assert c_zero is None and cr_zero is not None


def test_bank_applicability_exclusions():
    facts_t = {
        "total_bank_income": 200e9,
        "profit_after_tax": 80e9,
        "total_equity": 300e9,
        "total_assets": 4000e9,
        "net_cash_cfo": 120e9,
    }
    facts_prev = {
        "total_bank_income": 160e9,
        "profit_after_tax": 65e9,
        "total_equity": 240e9,
        "total_assets": 3400e9,
    }
    metrics = compute_company_year_metrics(
        ticker="MEBL",
        sector_code="COMMERCIAL_BANKS",
        fiscal_year=2025,
        facts_t=facts_t,
        facts_t_minus_1=facts_prev,
    )
    by_code = {m.metric_code: m for m in metrics}
    assert by_code["current_ratio"].is_applicable is False
    assert by_code["free_cash_flow_pkr"].is_applicable is False
    assert by_code["roe"].is_applicable is True and by_code["roe"].value is not None


def test_forensic_scores_corporate_and_bank():
    facts_t = {
        "turnover_net": 150e9,
        "gross_profit": 50e9,
        "operating_profit_ebit": 40e9,
        "profit_after_tax": 28e9,
        "total_assets": 200e9,
        "current_assets": 90e9,
        "current_liabilities": 40e9,
        "total_equity": 130e9,
        "retained_earnings": 95e9,
        "total_liabilities": 70e9,
        "long_term_borrowings": 15e9,
        "share_capital": 14e9,
        "trade_debts": 8e9,
        "ppe": 85e9,
        "depreciation_amortisation": 6e9,
        "net_cash_cfo": 35e9,
    }
    facts_prev = {
        "turnover_net": 120e9,
        "gross_profit": 38e9,
        "operating_profit_ebit": 30e9,
        "profit_after_tax": 20e9,
        "total_assets": 180e9,
        "current_assets": 75e9,
        "current_liabilities": 38e9,
        "total_equity": 105e9,
        "total_liabilities": 75e9,
        "long_term_borrowings": 20e9,
        "share_capital": 14e9,
        "trade_debts": 7e9,
        "ppe": 80e9,
        "depreciation_amortisation": 5.5e9,
        "net_cash_cfo": 24e9,
    }
    res = compute_all_forensic_scores(facts_t, facts_prev, sector_code="CEMENT")
    assert res.beneish_m_score is not None
    assert res.altman_z_prime is not None and res.altman_z_prime > 2.6
    assert res.sloan_accrual_ratio is not None and res.sloan_accrual_ratio < 0
    assert res.piotroski_f_score is not None and res.piotroski_f_score >= 7

    bank_res = compute_all_forensic_scores(facts_t, facts_prev, sector_code="COMMERCIAL_BANKS")
    assert bank_res.beneish_m_score is None
    assert bank_res.altman_z_prime is None


def test_kmi30_compliant_corporate_passes_all_six_screens():
    ev = evaluate_kmi30_compliance(
        ticker="LUCK",
        sector_code="CEMENT",
        total_assets=100e9,
        total_liabilities=30e9,
        gross_revenue=80e9,
        interest_bearing_debt=10e9,
        non_compliant_investments=5e9,
        non_compliant_income=1.5e9,
        illiquid_assets=65e9,
        shares_outstanding=1.465e9,
        market_price=440.0,
    )
    assert ev.is_compliant is True
    assert ev.debt_screen_passed is True
    assert ev.investments_screen_passed is True
    assert ev.income_screen_passed is True
    assert ev.illiquid_screen_passed is True
    assert ev.price_to_nlaps_passed is True
    assert abs(ev.purification_factor - (1.5 / 80.0)) < 1e-5


def test_kmi30_fails_on_excess_debt_or_non_compliant_income():
    ev_debt = evaluate_kmi30_compliance(
        ticker="TEST_DEBT",
        sector_code="CEMENT",
        total_assets=100e9,
        total_liabilities=50e9,
        gross_revenue=50e9,
        interest_bearing_debt=42e9,
        non_compliant_investments=0.0,
        non_compliant_income=1e9,
        illiquid_assets=60e9,
    )
    assert ev_debt.debt_screen_passed is False
    assert ev_debt.is_compliant is False

    ev_inc = evaluate_kmi30_compliance(
        ticker="TEST_INC",
        sector_code="CEMENT",
        total_assets=100e9,
        total_liabilities=20e9,
        gross_revenue=50e9,
        interest_bearing_debt=5e9,
        non_compliant_investments=5e9,
        non_compliant_income=4e9,
        illiquid_assets=60e9,
    )
    assert ev_inc.income_screen_passed is False
    assert ev_inc.is_compliant is False


def test_islamic_bank_mebl_special_handling():
    ev_mebl = evaluate_kmi30_compliance(
        ticker="MEBL",
        sector_code="COMMERCIAL_BANKS",
        total_assets=4000e9,
        total_liabilities=3700e9,
        gross_revenue=250e9,
    )
    assert ev_mebl.core_business_compliant is True
    assert ev_mebl.is_compliant is True


def test_percentile_ranks_ordering_and_winsorization():
    scores_hi = _percentile_ranks({"A": 10.0, "B": 20.0, "C": 30.0, "D": None}, higher_is_better=True)
    assert scores_hi["C"] == 100.0
    assert scores_hi["B"] == 50.0
    assert scores_hi["A"] == 0.0
    assert scores_hi["D"] is None

    scores_lo = _percentile_ranks({"A": 10.0, "B": 20.0, "C": 30.0}, higher_is_better=False)
    assert scores_lo["A"] == 100.0
    assert scores_lo["C"] == 0.0


def test_purged_walk_forward_splits_enforce_embargo_gap():
    dates = [dt.date(2022, 1, 1) + dt.timedelta(days=91 * i) for i in range(14)]
    purge_days = 140
    folds = purged_walk_forward_splits(dates, min_train_periods=3, purge_days=purge_days)
    assert len(folds) >= 5
    for train_ds, test_ds in folds:
        max_train = max(train_ds)
        min_test = min(test_ds)
        gap_days = (min_test - max_train).days
        assert gap_days >= purge_days, f"Lookahead gap violation: {gap_days} < {purge_days}"


def test_phase7_ttm_exact_arithmetic_and_scope_guard():
    """Phase 7: TTM = FY(t) + YTD(t+1) - YTD(t), matching scope & point-in-time publication_date."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from backend.app.db.session import Base
    from backend.app.models.company import Company, MarketObservation, Sector
    from backend.app.models.financial_statement import FinancialLineItem, FinancialStatement

    ttm = compute_ttm_flow_and_ratios(
        fy_facts={
            "turnover_net": 100e9,
            "operating_profit_ebit": 25e9,
            "depreciation_amortisation": 4e9,
            "profit_after_tax": 16e9,
            "eps_basic": 16.0,
            "net_cash_cfo": 22e9,
            "capex": -6e9,
        },
        ytd_cur_facts={
            "turnover_net": 90e9,
            "operating_profit_ebit": 24e9,
            "depreciation_amortisation": 3.5e9,
            "profit_after_tax": 15e9,
            "eps_basic": 15.0,
            "net_cash_cfo": 20e9,
            "capex": -5e9,
        },
        ytd_pri_facts={
            "turnover_net": 70e9,
            "operating_profit_ebit": 18e9,
            "depreciation_amortisation": 3.0e9,
            "profit_after_tax": 11e9,
            "eps_basic": 11.0,
            "net_cash_cfo": 15e9,
            "capex": -4e9,
        },
        latest_bs_facts={
            "total_assets": 200e9,
            "total_equity": 100e9,
            "total_liabilities": 100e9,
            "cash_and_equivalents": 15e9,
            "long_term_borrowings": 25e9,
            "trade_debts": 24e9,
        },
        prev_bs_facts={"total_equity": 90e9},
        shares_outstanding=1e9,
        market_price_pkr=100.0,
        sector_code="CEMENT",
        base_period_label="TTM (9M FY2026)",
    )
    assert ttm["has_ttm"] is True
    assert abs(ttm["ttm_revenue_pkr"] - 120e9) < 1e-3
    assert abs(ttm["ttm_pat_pkr"] - 20e9) < 1e-3
    assert abs(ttm["ttm_eps"] - 20.0) < 1e-4
    assert abs(ttm["ttm_fcf_pkr"] - 20e9) < 1e-3
    assert abs(ttm["ttm_pe"] - 5.0) < 1e-4
    assert abs(ttm["ttm_roe"] - (20e9 / 95e9)) < 1e-5
    assert abs(ttm["latest_equity_pkr"] - 100e9) < 1e-3
    assert abs(ttm["dso_days"] - ((24e9 / 120e9) * 365.0)) < 1e-2

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        sec = Sector(code="CEMENT", name="Cement")
        db.add(sec)
        db.flush()
        comp = Company(
            ticker="TTMC",
            name="TTM Co",
            sector_id=sec.id,
            sector_name="Cement",
            shares_outstanding=1e9,
            latest_price_pkr=100.0,
            market_cap_pkr=100e9,
        )
        db.add(comp)
        db.flush()

        def _add_stmt(fy, ptype, basis, stype, ped, pub, items, cum=False):
            st = FinancialStatement(
                company_id=comp.id,
                fiscal_year=fy,
                period_type=ptype,
                is_cumulative_ytd=cum,
                period_end_date=ped,
                filing_date=pub,
                publication_date=pub,
                statement_type=stype,
                basis=basis,
                reporting_scale=1000.0,
                source_doc_sha256="a" * 64,
                source_file_name=f"{ptype}_{fy}_{basis}.pdf",
                validation_status="VERIFIED",
            )
            db.add(st)
            db.flush()
            for code, val in items.items():
                db.add(
                    FinancialLineItem(
                        statement_id=st.id,
                        concept_code=code,
                        raw_label=code,
                        reported_value=val / 1000.0,
                        normalized_value_pkr=val,
                        is_comparative=False,
                    )
                )

        # Consolidated FY2025 BS + PL
        _add_stmt(
            2025, "FY", "CONSOLIDATED", "BS",
            dt.date(2025, 6, 30), dt.date(2025, 9, 20),
            {"total_assets": 200e9, "total_equity": 100e9, "total_liabilities": 100e9},
        )
        _add_stmt(
            2025, "FY", "CONSOLIDATED", "PL",
            dt.date(2025, 6, 30), dt.date(2025, 9, 20),
            {"turnover_net": 100e9, "profit_after_tax": 16e9, "eps_basic": 16.0},
        )
        # Mismatched UNCONSOLIDATED 9M filings must NOT mix with CONSOLIDATED FY2025
        _add_stmt(
            2025, "9M", "UNCONSOLIDATED", "PL",
            dt.date(2025, 3, 31), dt.date(2025, 4, 25),
            {"turnover_net": 70e9, "profit_after_tax": 11e9}, cum=True,
        )
        _add_stmt(
            2026, "9M", "UNCONSOLIDATED", "PL",
            dt.date(2026, 3, 31), dt.date(2026, 4, 25),
            {"turnover_net": 90e9, "profit_after_tax": 15e9}, cum=True,
        )
        db.commit()

        snap_mismatch = compute_company_ttm_snapshot(db, comp, "CEMENT", preferred_basis="CONSOLIDATED")
        assert snap_mismatch["has_ttm"] is False
        assert snap_mismatch["base_period"] == "FY2025"

        # Add matching CONSOLIDATED 9M filings with publication_date=2026-04-25
        _add_stmt(
            2025, "9M", "CONSOLIDATED", "PL",
            dt.date(2025, 3, 31), dt.date(2025, 4, 25),
            {"turnover_net": 70e9, "profit_after_tax": 11e9, "eps_basic": 11.0}, cum=True,
        )
        _add_stmt(
            2026, "9M", "CONSOLIDATED", "PL",
            dt.date(2026, 3, 31), dt.date(2026, 4, 25),
            {"turnover_net": 90e9, "profit_after_tax": 15e9, "eps_basic": 15.0}, cum=True,
        )
        db.commit()

        # Before publication_date -> hidden
        snap_before = compute_company_ttm_snapshot(
            db, comp, "CEMENT", preferred_basis="CONSOLIDATED", as_of_date=dt.date(2026, 4, 15)
        )
        assert snap_before["has_ttm"] is False

        # On/after publication_date -> TTM active
        snap_after = compute_company_ttm_snapshot(
            db, comp, "CEMENT", preferred_basis="CONSOLIDATED", as_of_date=dt.date(2026, 5, 1)
        )
        assert snap_after["has_ttm"] is True
        assert snap_after["base_period"] == "TTM (9M FY2026)"
        assert abs(snap_after["ttm_revenue_pkr"] - 120e9) < 1e-3
    finally:
        db.close()


def test_phase7_ml_panel_zero_lookahead_leakage():
    """Phase 7: Verify build_point_in_time_panel never leaks filings before publication_date."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from backend.app.db.session import Base
    from backend.app.models.company import Company, MarketObservation, Sector
    from backend.app.models.financial_statement import FinancialLineItem, FinancialStatement

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        sec = Sector(code="CEMENT", name="Cement")
        db.add(sec)
        db.flush()
        c1 = Company(
            ticker="LEAKA", name="Leak Test A", sector_id=sec.id, sector_name="Cement",
            shares_outstanding=1e9, latest_price_pkr=120.0, market_cap_pkr=120e9,
        )
        c2 = Company(
            ticker="LEAKB", name="Leak Test B", sector_id=sec.id, sector_name="Cement",
            shares_outstanding=1e9, latest_price_pkr=80.0, market_cap_pkr=80e9,
        )
        db.add_all([c1, c2])
        db.flush()

        # Business-day prices from 2024-01-01 through 2026-06-30 (~650 obs > 150 + 63 fwd days)
        cur_d = dt.date(2024, 1, 1)
        end_d = dt.date(2026, 6, 30)
        obs = []
        idx = 0
        while cur_d <= end_d:
            if cur_d.weekday() < 5:
                px_a = 100.0 + idx * 0.05
                px_b = 80.0 + idx * 0.02
                obs.append(MarketObservation(
                    company_id=c1.id, observation_date=cur_d,
                    close_price_pkr=px_a, adjusted_close_pkr=px_a,
                    shares_outstanding=1e9, market_cap_pkr=px_a * 1e9,
                ))
                obs.append(MarketObservation(
                    company_id=c2.id, observation_date=cur_d,
                    close_price_pkr=px_b, adjusted_close_pkr=px_b,
                    shares_outstanding=1e9, market_cap_pkr=px_b * 1e9,
                ))
                idx += 1
            cur_d += dt.timedelta(days=1)
        db.bulk_save_objects(obs)
        db.flush()

        def _seed_stmt(comp_id, fy, ptype, stype, ped, pub, items, cum=False):
            st = FinancialStatement(
                company_id=comp_id, fiscal_year=fy, period_type=ptype, is_cumulative_ytd=cum,
                period_end_date=ped, filing_date=pub, publication_date=pub,
                statement_type=stype, basis="CONSOLIDATED", reporting_scale=1000.0,
                source_doc_sha256="b" * 64, source_file_name=f"{comp_id}_{ptype}_{fy}.pdf",
                validation_status="VERIFIED",
            )
            db.add(st)
            db.flush()
            for code, val in items.items():
                db.add(FinancialLineItem(
                    statement_id=st.id, concept_code=code, raw_label=code,
                    reported_value=val / 1000.0, normalized_value_pkr=val, is_comparative=False,
                ))

        for comp in (c1, c2):
            _seed_stmt(comp.id, 2024, "FY", "BS", dt.date(2024, 6, 30), dt.date(2024, 9, 25),
                       {"total_assets": 200e9, "total_equity": 100e9, "total_liabilities": 100e9})
            _seed_stmt(comp.id, 2024, "FY", "PL", dt.date(2024, 6, 30), dt.date(2024, 9, 25),
                       {"turnover_net": 100e9, "operating_profit_ebit": 20e9, "profit_after_tax": 12e9, "eps_basic": 12.0})
            _seed_stmt(comp.id, 2025, "FY", "BS", dt.date(2025, 6, 30), dt.date(2025, 9, 25),
                       {"total_assets": 210e9, "total_equity": 105e9, "total_liabilities": 105e9})
            _seed_stmt(comp.id, 2025, "FY", "PL", dt.date(2025, 6, 30), dt.date(2025, 9, 25),
                       {"turnover_net": 100e9, "operating_profit_ebit": 20e9, "profit_after_tax": 12e9, "eps_basic": 12.0})
            _seed_stmt(comp.id, 2025, "9M", "PL", dt.date(2025, 3, 31), dt.date(2025, 4, 25),
                       {"turnover_net": 75e9, "operating_profit_ebit": 15e9, "profit_after_tax": 9e9, "eps_basic": 9.0}, cum=True)

        # Massive Q3/9M 2026 revenue jump (75B -> 150B, +100% YoY) for LEAKA only,
        # with period_end_date=2025-09-30 and publication_date=2025-10-30
        _seed_stmt(c1.id, 2026, "9M", "PL", dt.date(2025, 9, 30), dt.date(2025, 10, 30),
                   {"turnover_net": 150e9, "operating_profit_ebit": 35e9, "profit_after_tax": 22e9, "eps_basic": 22.0}, cum=True)
        db.commit()

        panel = build_point_in_time_panel(db)
        a_rows = panel[panel["ticker"] == "LEAKA"].copy()
        assert len(a_rows) >= 3

        pre_pub = a_rows[a_rows["signal_date"] < dt.date(2025, 10, 30)]
        post_pub = a_rows[a_rows["signal_date"] >= dt.date(2025, 10, 30)]
        assert len(pre_pub) >= 1 and len(post_pub) >= 1

        # Before 2025-10-30, the +100% 9M jump must NOT appear (NaN or 0, never ~1.0)
        pre_vals = pre_pub["qtr_revenue_growth_yoy"].dropna()
        assert all(abs(v - 1.0) > 0.25 for v in pre_vals), f"Look-ahead leak before pub date: {pre_vals.tolist()}"

        # On/after 2025-10-30, the +100% 9M YoY revenue growth MUST appear
        post_vals = post_pub["qtr_revenue_growth_yoy"].dropna().tolist()
        assert any(abs(v - 1.0) < 1e-4 for v in post_vals), f"Expected +1.0 qtr_revenue_growth_yoy after pub date, got {post_vals}"
    finally:
        db.close()


def test_quant_factor_weights_psx_calibrated_and_synced():
    from backend.app.services.quant.quant_scorer import FACTOR_WEIGHTS as SCORER_WEIGHTS
    from backend.app.api.routers.market_universe import FACTOR_WEIGHTS as ROUTER_WEIGHTS

    expected = {
        "cash_flow_score": 0.20,
        "growth_score": 0.20,
        "value_score": 0.16,
        "quality_score": 0.14,
        "momentum_score": 0.10,
        "balance_sheet_score": 0.07,
        "dividend_score": 0.07,
        "low_volatility_score": 0.06,
    }
    assert SCORER_WEIGHTS == expected
    assert ROUTER_WEIGHTS == expected
    assert abs(sum(SCORER_WEIGHTS.values()) - 1.0) < 1e-9
