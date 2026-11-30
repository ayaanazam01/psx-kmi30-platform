"""Tests for Phase 3/7/8 fundamental ratios, forensics, Shariah screening, quant ranking, & walk-forward CV."""

import datetime as dt

from backend.app.services.ml.ml_pipeline import purged_walk_forward_splits
from backend.app.services.quant.quant_scorer import _percentile_ranks
from backend.app.services.ratios.fundamental_engine import (
    compute_all_forensic_scores,
    compute_cagr,
    compute_company_year_metrics,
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
