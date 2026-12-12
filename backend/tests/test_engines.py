"""Consolidated Engine Test Suite: Accounting Invariants, Fundamentals/Forensics/Shariah/ML & Valuation."""

from __future__ import annotations



# ===========================================================================# Section: test_financial_invariants.py
# ===========================================================================

"""Tests for Phase 2 financial parsing, scale detection, typographic repair proofs, and sector-aware invariants."""

from backend.app.services.pdf_extractor import (
    ExtractedLineItem,
    ExtractedStatement,
    _map_label,
    classify_statement_validation,
    compute_fiscal_period_info,
    detect_scale,
    detect_statement_header,
    extract_statement_pages_from_rows,
    parse_number,
    parse_number_with_audit,
    validate_statement_items,
)
from backend.app.services.ingestion import _candidate_rank


def test_parse_number_accounting_formats():
    assert parse_number("1,234,567") == 1234567.0
    assert parse_number("(45,678.50)") == -45678.5
    assert parse_number("-") is None
    assert parse_number("—") is None
    assert parse_number("31.83") == 31.83


def test_detect_scale_multipliers():
    assert detect_scale("(Rupees in '000)") == 1000.0
    assert detect_scale("Rupees in million") == 1_000_000.0
    assert detect_scale("Rupees Rupees") == 1.0
    assert detect_scale("(Amount in Rupees)") == 1.0
    # Bottom-of-page scale footer should be detected even after 2000 chars of body text
    long_body = ("Total non-current assets 244,299,650\n" * 60) + "\n(Rupees in '000)\n"
    assert detect_scale(long_body) == 1000.0
    # Explicit thousands overrides narrative "million"
    assert detect_scale("Rs. in million note reference\nRupees in '000") == 1000.0


def test_detect_statement_header_rejects_summaries_and_normalizes_ligatures():
    assert detect_statement_header("Horizontal Analysis of Statement of Financial Position")[0] is None
    assert detect_statement_header("Six Years at a Glance - Income Statement")[0] is None
    assert detect_statement_header("Statement of Changes in Equity")[0] is None

    st, bas = detect_statement_header("Unconsolidated Statement of Financial Position As at 30 June 2025")
    assert st == "BS" and bas == "UNCONSOLIDATED"

    st2, bas2 = detect_statement_header("Consolidated Statement of Profit or Loss")
    assert st2 == "PL" and bas2 == "CONSOLIDATED"

    # NFKC normalization fixes 'ﬁ' ligature (\ufb01) in "Proﬁt"
    st3, bas3 = detect_statement_header("Unconsolidated Statement of Pro\ufb01t or Loss")
    assert st3 == "PL" and bas3 == "UNCONSOLIDATED"


def test_balance_sheet_identity_invariant():
    passing_items = [
        ExtractedLineItem("total_assets", "Total Assets", 1000.0, 1, "BS", 2025),
        ExtractedLineItem("total_equity", "Total Equity", 600.0, 1, "BS", 2025),
        ExtractedLineItem("total_liabilities", "Total Liabilities", 400.0, 1, "BS", 2025),
    ]
    assert validate_statement_items("BS", passing_items) == []

    failing_items = [
        ExtractedLineItem("total_assets", "Total Assets", 1000.0, 1, "BS", 2025),
        ExtractedLineItem("total_equity", "Total Equity", 600.0, 1, "BS", 2025),
        ExtractedLineItem("total_liabilities", "Total Liabilities", 250.0, 1, "BS", 2025),
    ]
    errs = validate_statement_items("BS", failing_items)
    assert len(errs) == 1
    assert "Assets" in errs[0]


def test_icap_levy_separation_and_before_guard():
    assert _map_label("Profit before levy and taxation", "PL") == "profit_before_levy_and_tax"
    assert _map_label("Profit before income taxes and final taxes", "PL") == "profit_before_levy_and_tax"
    assert _map_label("Levy / final taxation", "PL") == "levy_final_tax"
    assert _map_label("Minimum tax differential", "PL") == "levy_final_tax"
    assert _map_label("Profit before Taxation", "PL") == "profit_before_tax"
    assert _map_label("Taxation - income tax", "PL") == "income_tax"
    assert _map_label("Provision for taxation", "PL") == "income_tax"
    # Novel pre-tax wording must NEVER map to income_tax/taxation/levy_final_tax
    assert _map_label("Profit before windfall levy and super tax", "PL") not in ("income_tax", "taxation", "levy_final_tax")


def test_bs_section_guard_prevents_revaluation_and_grand_total_collisions():
    assert _map_label("Surplus on revaluation of fixed assets", "BS", bs_section="EQUITY") == "revaluation_reserve"
    assert _map_label("Total equity and liabilities", "BS", bs_section="CURRENT_LIABILITIES") == "total_equity_and_liabilities"
    assert _map_label("Current portion of long term borrowings - secured", "BS", bs_section="CURRENT_LIABILITIES") == "current_portion_lt_debt"
    assert _map_label("Net cash flow from operating activities (A)", "CF") == "net_cash_cfo"


def test_dot_for_comma_typographic_repair_and_proof_gate():
    raw_v, prop_v, reason = parse_number_with_audit("81,654.298,337")
    assert abs(raw_v - 81654.298337) < 1e-6
    assert prop_v == 81_654_298_337.0
    assert reason is not None

    raw_pat, prop_pat, _ = parse_number_with_audit("23,604,642.851")
    assert abs(raw_pat - 23604642.851) < 1e-6
    assert prop_pat == 23_604_642_851.0

    # Unproven repair must NOT become VERIFIED
    unproven_bs = [
        ExtractedLineItem("total_assets", "Total Assets", 81654.298337, 1, "BS", 2026, raw_value_text="81,654.298,337", proposed_value=81_654_298_337.0),
        ExtractedLineItem("total_equity", "Shareholders' Equity", 43_015_563_450.0, 1, "BS", 2026),
        ExtractedLineItem("total_liabilities", "Total Liabilities", 38_638_734_887.0, 1, "BS", 2026),
    ]
    st_unproven, _, _ = classify_statement_validation("BS", unproven_bs, has_unproven_repair=True)
    assert st_unproven != "VERIFIED"

    # Proven repair closes BS identity -> VERIFIED
    proven_bs = [
        ExtractedLineItem("total_assets", "Total Assets", 81_654_298_337.0, 1, "BS", 2026, raw_value_text="81,654.298,337", proposed_value=81_654_298_337.0),
        ExtractedLineItem("total_equity", "Shareholders' Equity", 43_015_563_450.0, 1, "BS", 2026),
        ExtractedLineItem("total_liabilities", "Total Liabilities", 38_638_734_887.0, 1, "BS", 2026),
    ]
    st_proven, errs_p, _ = classify_statement_validation("BS", proven_bs, has_unproven_repair=False)
    assert st_proven == "VERIFIED" and errs_p == []


def test_commercial_bank_validation_and_strict_cf_gate():
    # Bank PL without gross_profit / operating_profit_ebit should verify cleanly
    bank_pl = [
        ExtractedLineItem("turnover_net", "Profit / return earned", 431_722_282.0, 1, "PL", 2025),
        ExtractedLineItem("profit_before_tax", "Profit before taxation", 180_000_000.0, 1, "PL", 2025),
        ExtractedLineItem("income_tax", "Taxation", -90_958_750.0, 1, "PL", 2025),
        ExtractedLineItem("profit_after_tax", "Profit after taxation", 89_041_250.0, 1, "PL", 2025),
    ]
    st_b, errs_b, _ = classify_statement_validation("PL", bank_pl, sector_code="COMMERCIAL_BANKS")
    assert st_b == "VERIFIED" and errs_b == []

    # CF missing net_cash_cfo must be REJECTED
    cf_missing_cfo = [
        ExtractedLineItem("depreciation_amortisation", "Depreciation", 200.0, 1, "CF", 2026),
        ExtractedLineItem("cash_beginning", "Cash at beginning", 1000.0, 1, "CF", 2026),
        ExtractedLineItem("cash_ending", "Cash at end", 1200.0, 1, "CF", 2026),
    ]
    st_cf1, _, _ = classify_statement_validation("CF", cf_missing_cfo)
    assert st_cf1 == "REJECTED"

    # CF with scale mismatch against BS cash must be REJECTED
    cf_scale_mismatch = [
        ExtractedLineItem("net_cash_cfo", "Net cash from operating activities", 100_000.0, 1, "CF", 2026),
        ExtractedLineItem("net_change_in_cash", "Net change in cash", -50_000.0, 1, "CF", 2026),
        ExtractedLineItem("cash_beginning", "Cash at beginning", 350_000.0, 1, "CF", 2026),
        ExtractedLineItem("cash_ending", "Cash at end", 300_000.0, 1, "CF", 2026),
    ]
    st_cf2, errs_cf2, _ = classify_statement_validation("CF", cf_scale_mismatch, bs_cash_pkr=300_000.0, reporting_scale=1000.0)
    assert st_cf2 == "REJECTED" and any("scale mismatch" in e for e in errs_cf2)


def test_mlcf_spaced_hyphen_and_labelless_total_assets():
    # Two-page BS rows with spaced hyphen headers and label-less subtotals (MLCF pattern)
    pg1_rows = [
        [(380.0, 20.0, 410.0, 30.0, "2026"), (470.0, 20.0, 500.0, 30.0, "2025")],
        [(50.0, 40.0, 180.0, 50.0, "EQUITY"), (185.0, 40.0, 210.0, 50.0, "AND"), (215.0, 40.0, 280.0, 50.0, "LIABILITIES")],
        [(50.0, 60.0, 140.0, 70.0, "Share"), (145.0, 60.0, 190.0, 70.0, "capital"), (370.0, 60.0, 420.0, 70.0, "10,000"), (460.0, 60.0, 510.0, 70.0, "10,000")],
        [(50.0, 80.0, 130.0, 90.0, "Total"), (135.0, 80.0, 180.0, 90.0, "equity"), (370.0, 80.0, 420.0, 90.0, "94,000"), (460.0, 80.0, 510.0, 90.0, "70,000")],
        [(50.0, 100.0, 75.0, 110.0, "NON"), (78.0, 100.0, 83.0, 110.0, "-"), (86.0, 100.0, 140.0, 110.0, "CURRENT"), (145.0, 100.0, 220.0, 110.0, "LIABILITIES")],
        [(50.0, 120.0, 160.0, 130.0, "Long-term"), (165.0, 120.0, 220.0, 130.0, "loans"), (370.0, 120.0, 420.0, 130.0, "108,000"), (460.0, 120.0, 510.0, 130.0, "24,000")],
        [(370.0, 140.0, 420.0, 150.0, "108,000"), (460.0, 140.0, 510.0, 150.0, "24,000")],
        [(50.0, 160.0, 110.0, 170.0, "CURRENT"), (115.0, 160.0, 190.0, 170.0, "LIABILITIES")],
        [(50.0, 180.0, 160.0, 190.0, "Trade"), (165.0, 180.0, 220.0, 190.0, "payables"), (370.0, 180.0, 420.0, 190.0, "40,000"), (460.0, 180.0, 510.0, 190.0, "26,000")],
        [(370.0, 200.0, 420.0, 210.0, "40,000"), (460.0, 200.0, 510.0, 210.0, "26,000")],
    ]
    pg2_rows = [
        [(380.0, 20.0, 410.0, 30.0, "2026"), (470.0, 20.0, 500.0, 30.0, "2025")],
        [(50.0, 40.0, 100.0, 50.0, "ASSETS")],
        [(50.0, 60.0, 75.0, 70.0, "NON"), (78.0, 60.0, 83.0, 70.0, "-"), (86.0, 60.0, 140.0, 70.0, "CURRENT"), (145.0, 60.0, 200.0, 70.0, "ASSETS")],
        [(50.0, 80.0, 180.0, 90.0, "Property,"), (185.0, 80.0, 230.0, 90.0, "plant"), (235.0, 80.0, 290.0, 90.0, "equipment"), (370.0, 80.0, 420.0, 90.0, "193,000"), (460.0, 80.0, 510.0, 90.0, "82,000")],
        [(370.0, 100.0, 420.0, 110.0, "193,000"), (460.0, 100.0, 510.0, 110.0, "82,000")],
        [(50.0, 120.0, 110.0, 130.0, "CURRENT"), (115.0, 120.0, 175.0, 130.0, "ASSETS")],
        [(50.0, 140.0, 160.0, 150.0, "Cash"), (165.0, 140.0, 210.0, 150.0, "balances"), (370.0, 140.0, 420.0, 150.0, "49,000"), (460.0, 140.0, 510.0, 150.0, "38,000")],
        [(370.0, 160.0, 420.0, 170.0, "49,000"), (460.0, 160.0, 510.0, 170.0, "38,000")],
        [(370.0, 180.0, 420.0, 190.0, "242,000"), (460.0, 180.0, 510.0, 190.0, "120,000")],
    ]
    stmts = extract_statement_pages_from_rows([(1, pg1_rows), (2, pg2_rows)], "BS", "CONSOLIDATED", 2026, "2026-06-30", 1000.0, "test.pdf", "0"*64, "MLCF", "PYMUPDF_COORDS")
    assert len(stmts) == 2
    for s in stmts:
        assert s.validation_status == "VERIFIED", f"{s.fiscal_year}: {s.validation_errors}"
        m = {li.concept_code: li.reported_value for li in s.line_items}
        assert "total_assets" in m and "total_liabilities" in m and "total_equity" in m


def test_pso_pure_equity_header_captures_total_equity():
    rows = [
        [(380.0, 20.0, 410.0, 30.0, "2026"), (470.0, 20.0, 500.0, 30.0, "2025")],
        [(50.0, 40.0, 100.0, 50.0, "Current"), (105.0, 40.0, 160.0, 50.0, "Assets")],
        [(50.0, 60.0, 120.0, 70.0, "Total"), (125.0, 60.0, 180.0, 70.0, "Assets"), (370.0, 60.0, 420.0, 70.0, "1,000"), (460.0, 60.0, 510.0, 70.0, "900")],
        [(50.0, 80.0, 95.0, 90.0, "Equity")],
        [(50.0, 100.0, 110.0, 110.0, "Share"), (115.0, 100.0, 165.0, 110.0, "capital"), (370.0, 100.0, 420.0, 110.0, "100"), (460.0, 100.0, 510.0, 110.0, "100")],
        [(370.0, 120.0, 420.0, 130.0, "300"), (460.0, 120.0, 510.0, 130.0, "250")],
        [(50.0, 140.0, 100.0, 150.0, "Total"), (105.0, 140.0, 170.0, 150.0, "Liabilities"), (370.0, 140.0, 420.0, 150.0, "700"), (460.0, 140.0, 510.0, 150.0, "650")],
    ]
    stmts = extract_statement_pages_from_rows([(1, rows)], "BS", "UNCONSOLIDATED", 2026, "2026-06-30", 1000.0, "pso.pdf", "0"*64, "PSO", "PYMUPDF_COORDS")
    assert stmts[0].validation_status == "VERIFIED"
    m = {li.concept_code: li.reported_value for li in stmts[0].line_items}
    assert m["total_equity"] == 300.0


def test_ep_sector_gross_profit_includes_pre_gp_operating_expenses():
    ep_pl = [
        ExtractedLineItem("turnover_net", "Revenue from contracts with customers", 266_305_532.0, 1, "PL", 2026),
        ExtractedLineItem("operating_expenses", "Operating expenses", -62_317_573.0, 1, "PL", 2026),
        ExtractedLineItem("cost_of_sales", "Royalties and other levies", -43_831_274.0, 1, "PL", 2026),
        ExtractedLineItem("gross_profit", "Gross profit", 160_156_685.0, 1, "PL", 2026),
        ExtractedLineItem("profit_before_tax", "Profit before taxation", 135_889_600.0, 1, "PL", 2026),
        ExtractedLineItem("income_tax", "Taxation", -38_208_509.0, 1, "PL", 2026),
        ExtractedLineItem("profit_after_tax", "Profit after taxation", 97_681_091.0, 1, "PL", 2026),
    ]
    st_ep, errs_ep, _ = classify_statement_validation("PL", ep_pl, sector_code="E_AND_P")
    assert st_ep == "VERIFIED" and errs_ep == []
    # Outside E&P, missing GP reconciliation should still flag REVIEW_REQUIRED
    st_non_ep, errs_non, _ = classify_statement_validation("PL", ep_pl, sector_code="CEMENT")
    assert st_non_ep == "REVIEW_REQUIRED" and any("Gross profit" in e for e in errs_non)


def test_mebl_wrapped_revenue_label_and_intra_filing_scale_coherence():
    rows = [
        [(380.0, 20.0, 410.0, 30.0, "2023"), (470.0, 20.0, 500.0, 30.0, "2022")],
        [(50.0, 40.0, 250.0, 50.0, "Profit / return earned on Islamic financing and related assets,")],
        [(55.0, 52.0, 190.0, 62.0, "investments and placements"), (260.0, 52.0, 275.0, 62.0, "25"), (370.0, 52.0, 430.0, 62.0, "431,722,282"), (460.0, 52.0, 520.0, 62.0, "232,121,232")],
        [(50.0, 70.0, 200.0, 80.0, "Profit before taxation"), (370.0, 70.0, 430.0, 80.0, "169,407,916"), (460.0, 70.0, 520.0, 80.0, "88,384,828")],
        [(50.0, 90.0, 140.0, 100.0, "Taxation"), (260.0, 90.0, 275.0, 100.0, "33"), (370.0, 90.0, 430.0, 100.0, "84,932,274"), (460.0, 90.0, 520.0, 100.0, "43,378,218")],
        [(50.0, 110.0, 170.0, 120.0, "Profit after taxation"), (370.0, 110.0, 430.0, 120.0, "84,475,642"), (460.0, 110.0, 520.0, 120.0, "45,006,610")],
    ]
    stmts = extract_statement_pages_from_rows([(165, rows)], "PL", "UNCONSOLIDATED", 2023, "2023-12-31", 1000.0, "mebl.pdf", "0"*64, "MEBL", "PYMUPDF_COORDS", sector_code="COMMERCIAL_BANKS")
    assert stmts[0].validation_status == "VERIFIED"
    m = {li.concept_code: li.reported_value for li in stmts[0].line_items}
    assert m["turnover_net"] == 431_722_282.0

    # Summary-box candidate in millions must lose to scale-coherent audited P&L in thousands
    summary_pl = ExtractedStatement("MEBL", 2023, "2023-12-31", basis="UNCONSOLIDATED", statement_type="PL", reporting_scale=1_000_000.0, source_file="mebl.pdf", validation_status="VERIFIED", line_items=[
        ExtractedLineItem("turnover_net", "Markup earned", 431_722.0, 34, "PL", 2023),
        ExtractedLineItem("profit_after_tax", "PAT", 84_476.0, 34, "PL", 2023),
    ])
    assert _candidate_rank(stmts[0], dominant_scale=1000.0) > _candidate_rank(summary_pl, dominant_scale=1000.0)


def test_phase7_quarterly_ytd_vs_standalone_column_disambiguation():
    """Phase 7: Verify fiscal period classification and 4-col YTD vs standalone 3M column selection."""
    assert compute_fiscal_period_info("2025-03-31", fye_month_hint=6, is_interim=True) == (2025, "9M", True)
    assert compute_fiscal_period_info("2025-09-30", fye_month_hint=12, is_interim=True) == (2025, "9M", True)
    assert compute_fiscal_period_info("2025-12-31", fye_month_hint=6, is_interim=True) == (2026, "H1", True)

    def _run_layout(ytd_first: bool):
        # 4 numeric columns: two Nine Months YTD (900k / 750k) and two Three Months 3M (310k / 260k)
        c1, c2, c3, c4 = (
            (310.0, 390.0, 470.0, 550.0)
            if ytd_first
            else (470.0, 550.0, 310.0, 390.0)
        )
        h_left = "Nine months ended" if ytd_first else "Quarter ended"
        h_right = "Three months ended" if ytd_first else "Nine months ended"
        rows = [
            [(50.0, 10.0, 300.0, 20.0, "Condensed Interim Statement of Profit or Loss (Un-audited)")],
            [(305.0, 24.0, 440.0, 34.0, h_left), (465.0, 24.0, 600.0, 34.0, h_right)],
            [(310.0, 38.0, 345.0, 48.0, "2026"), (390.0, 38.0, 425.0, 48.0, "2025"), (470.0, 38.0, 505.0, 48.0, "2026"), (550.0, 38.0, 585.0, 48.0, "2025")],
            [(50.0, 60.0, 170.0, 70.0, "Turnover - net"), (c1, 60.0, c1 + 45, 70.0, "900,000"), (c2, 60.0, c2 + 45, 70.0, "750,000"), (c3, 60.0, c3 + 45, 70.0, "310,000"), (c4, 60.0, c4 + 45, 70.0, "260,000")],
            [(50.0, 78.0, 170.0, 88.0, "Cost of sales"), (c1, 78.0, c1 + 45, 88.0, "(600,000)"), (c2, 78.0, c2 + 45, 88.0, "(510,000)"), (c3, 78.0, c3 + 45, 88.0, "(210,000)"), (c4, 78.0, c4 + 45, 88.0, "(180,000)")],
            [(50.0, 96.0, 170.0, 106.0, "Gross profit"), (c1, 96.0, c1 + 45, 106.0, "300,000"), (c2, 96.0, c2 + 45, 106.0, "240,000"), (c3, 96.0, c3 + 45, 106.0, "100,000"), (c4, 96.0, c4 + 45, 106.0, "80,000")],
            [(50.0, 114.0, 170.0, 124.0, "Profit before taxation"), (c1, 114.0, c1 + 45, 124.0, "200,000"), (c2, 114.0, c2 + 45, 124.0, "150,000"), (c3, 114.0, c3 + 45, 124.0, "70,000"), (c4, 114.0, c4 + 45, 124.0, "50,000")],
            [(50.0, 132.0, 170.0, 142.0, "Taxation"), (c1, 132.0, c1 + 45, 142.0, "(70,000)"), (c2, 132.0, c2 + 45, 142.0, "(50,000)"), (c3, 132.0, c3 + 45, 142.0, "(25,000)"), (c4, 132.0, c4 + 45, 142.0, "(18,000)")],
            [(50.0, 150.0, 170.0, 160.0, "Profit after taxation"), (c1, 150.0, c1 + 45, 160.0, "130,000"), (c2, 150.0, c2 + 45, 160.0, "100,000"), (c3, 150.0, c3 + 45, 160.0, "45,000"), (c4, 150.0, c4 + 45, 160.0, "32,000")],
        ]
        return extract_statement_pages_from_rows(
            pages_rows=[(3, rows)],
            stmt_type="PL",
            basis="CONSOLIDATED",
            default_current_yr=2026,
            period_end_date="2026-09-30",
            reporting_scale=1000.0,
            source_file="q.pdf",
            source_sha256="a" * 64,
            ticker="FFC",
            extraction_method="PYMUPDF_COORDS",
            sector_code="FERTILIZER",
            source_fiscal_year=2026,
            is_interim=True,
            fye_month_hint=12,
        )

    for layout in (True, False):
        stmts = _run_layout(layout)
        assert len(stmts) >= 2
        cur_st = next(s for s in stmts if s.fiscal_year == 2026)
        pri_st = next(s for s in stmts if s.fiscal_year == 2025)
        assert cur_st.period_type == "9M"
        assert cur_st.is_cumulative_ytd is True
        cur_map = {li.concept_code: li.reported_value for li in cur_st.line_items}
        pri_map = {li.concept_code: li.reported_value for li in pri_st.line_items}
        assert cur_map["turnover_net"] == 900_000.0
        assert pri_map["turnover_net"] == 750_000.0

# Section: test_fundamental_ratios.py
# ===========================================================================

"""Tests for Phase 3/7/8 fundamental ratios, forensics, Shariah screening, quant ranking, & walk-forward CV."""

import datetime as dt

from backend.app.services.ml_pipeline import build_point_in_time_panel, purged_walk_forward_splits
from backend.app.services.quant_research import _percentile_ranks
from backend.app.services.fundamentals import (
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

    from backend.app.core import Base
    from backend.app.core import Company, MarketObservation, Sector
    from backend.app.core import FinancialLineItem, FinancialStatement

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

    from backend.app.core import Base
    from backend.app.core import Company, MarketObservation, Sector
    from backend.app.core import FinancialLineItem, FinancialStatement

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
    from backend.app.services.quant_research import FACTOR_WEIGHTS as SCORER_WEIGHTS
    from backend.app.api.market_and_research import FACTOR_WEIGHTS as ROUTER_WEIGHTS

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

# Section: test_valuation_engine.py
# ===========================================================================

"""Tests for Phase 5 valuation engine, WACC, bank RIM, terminal growth cap, and circular debt."""

import datetime as dt
import json

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core import settings
from backend.app.core import Base, SessionLocal
from backend.app.core import Company, Sector
from backend.app.core import FinancialLineItem, FinancialStatement
from backend.app.core import ValuationRun
from backend.app.services.valuation import (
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
