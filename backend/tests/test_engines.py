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


# ===========================================================================
# Section: Stage 3-6 Trade-Readiness, Registry, Valuation & ML Rigor Tests
# ===========================================================================


def test_stage3_core_ebit_excludes_other_income_and_associates_and_luck_audit():
    """Stage 3: Core EBIT excludes Other Income & Associates (Core OM <= GM); LUCK FY17-FY26 clean."""
    from backend.app.services.fundamentals import (
        _derive_ebit,
        _derive_pbit_incl_other,
        compute_company_year_metrics,
        get_metric_registry,
    )
    from backend.app.core import FundamentalMetric

    facts = {
        "turnover_net": 400e9,
        "cost_of_sales": -280e9,
        "gross_profit": 120e9,            # 30.0% Gross Margin
        "distribution_cost": -10e9,
        "admin_expenses": -8e9,
        "other_operating_expenses": -6e9,
        "other_operating_income": 20e9,   # Non-core
        "share_of_profit_associates": 18e9,  # Non-core
        "finance_cost": -2e9,
        "profit_before_tax": 132e9,
        "income_tax": -42e9,
        "profit_after_tax": 90e9,
        "depreciation_amortisation": 16e9,
    }
    core_ebit = _derive_ebit(facts)
    pbit_incl = _derive_pbit_incl_other(facts)
    assert core_ebit is not None and abs(core_ebit - 96e9) < 1e-3  # 120 - 24 = 96B (24% <= 30% GM)
    assert pbit_incl is not None and abs(pbit_incl - 134e9) < 1e-3  # 132 + 2 = 134B (incl Other + Assoc)

    ratios = {m.metric_code: m for m in compute_company_year_metrics("TEST", "CEMENT", 2026, facts)}
    assert abs(ratios["gross_margin"].value - 0.30) < 1e-6
    assert abs(ratios["operating_margin"].value - 0.24) < 1e-6
    assert ratios["operating_margin"].value <= ratios["gross_margin"].value
    assert abs(ratios["operating_profit_incl_other_margin"].value - (134e9 / 400e9)) < 1e-6
    assert abs(ratios["ebitda"].value - 112e9) < 1e-3

    reg = get_metric_registry()
    assert "operating_margin" in reg and "operating_profit_incl_other_margin" in reg

    # Live DB regression guard on LUCK (fixes 0.4b, 0.4c, 0.4e)
    db = SessionLocal()
    try:
        comp = db.query(Company).filter(Company.ticker == "LUCK").first()
        assert comp is not None
        rows = (
            db.query(FundamentalMetric)
            .filter(
                FundamentalMetric.company_id == comp.id,
                FundamentalMetric.basis == "CONSOLIDATED",
                FundamentalMetric.metric_code.in_(("gross_margin", "operating_margin", "ebitda")),
            )
            .all()
        )
        by_yr: dict[int, dict[str, float]] = {}
        for r in rows:
            if r.value is not None:
                by_yr.setdefault(r.fiscal_year, {})[r.metric_code] = float(r.value)
        for yr, m in by_yr.items():
            if "gross_margin" in m and "operating_margin" in m:
                assert m["operating_margin"] <= m["gross_margin"] + 1e-4, (
                    f"LUCK FY{yr} Core OM {m['operating_margin']:.4f} > GM {m['gross_margin']:.4f}"
                )
        for yr in range(2019, 2027):
            assert by_yr.get(yr, {}).get("ebitda", 0.0) > 0.0, f"LUCK FY{yr} EBITDA missing or non-positive"
    finally:
        db.close()


def test_stage3_versioned_shariah_boundaries_and_purification():
    """Stage 3: Versioned KMI-30 Shariah methodology exact boundaries, INSUFFICIENT_DATA, and purification."""
    from backend.app.services.fundamentals import evaluate_kmi30_compliance, load_shariah_methodology

    meth = load_shariah_methodology()
    assert meth["methodology_id"] == "KMI30_PSX_MEEZAN_V2024"
    assert meth["effective_date"]
    assert meth["thresholds"]["max_interest_bearing_debt_to_assets"] == 0.37

    # Exact pass boundary: 36.99% debt, 32.99% inv, 4.99% nc income, 25.00% illiquid, price >= NLAPS
    ev_pass = evaluate_kmi30_compliance(
        ticker="BOUND", sector_code="CEMENT",
        total_assets=1000.0, total_liabilities=400.0, gross_revenue=1000.0,
        interest_bearing_debt=369.9, non_compliant_investments=329.9,
        non_compliant_income=49.9, illiquid_assets=250.0,
        shares_outstanding=10.0, market_price=50.0,  # NLAPS=(1000-250-400)/10=35.0 <= 50.0
    )
    assert ev_pass.is_compliant is True
    assert ev_pass.methodology_id == "KMI30_PSX_MEEZAN_V2024"
    assert abs(ev_pass.purification_factor - 0.0499) < 1e-6
    assert all(v == "PASS" for v in ev_pass.screen_statuses.values())

    # Exact fail boundary: 37.00% debt, 33.00% inv, 5.00% nc income, 24.99% illiquid, missing market_price -> INSUFFICIENT_DATA
    ev_fail = evaluate_kmi30_compliance(
        ticker="BOUND", sector_code="CEMENT",
        total_assets=1000.0, total_liabilities=400.0, gross_revenue=1000.0,
        interest_bearing_debt=370.0, non_compliant_investments=330.0,
        non_compliant_income=50.0, illiquid_assets=249.9,
        shares_outstanding=10.0, market_price=None,
    )
    assert ev_fail.is_compliant is False
    assert ev_fail.debt_screen_passed is False
    assert ev_fail.investments_screen_passed is False
    assert ev_fail.income_screen_passed is False
    assert ev_fail.illiquid_screen_passed is False
    assert ev_fail.screen_statuses["price_vs_nlaps"] == "INSUFFICIENT_DATA"


def test_stage3_ratio_scale_invariance_and_edge_cases():
    """Stage 3: Dimensionless ratios are scale-invariant across 1x/1000x/1e6x and reject negative equity / zero rev."""
    from backend.app.services.fundamentals import compute_company_year_metrics

    base_curr = {
        "turnover_net": 500.0, "gross_profit": 150.0, "operating_profit_ebit": 100.0,
        "profit_after_tax": 60.0, "total_assets": 1000.0, "total_equity": 400.0,
        "current_assets": 300.0, "current_liabilities": 150.0, "net_cash_cfo": 80.0,
    }
    base_prev = {"total_assets": 900.0, "total_equity": 360.0, "turnover_net": 400.0}

    r_1 = {m.metric_code: m.value for m in compute_company_year_metrics("SC1", "CEMENT", 2026, base_curr, base_prev)}
    r_1k = {
        m.metric_code: m.value
        for m in compute_company_year_metrics(
            "SC1K", "CEMENT", 2026,
            {k: v * 1000.0 for k, v in base_curr.items()},
            {k: v * 1000.0 for k, v in base_prev.items()},
        )
    }
    for code in ("gross_margin", "operating_margin", "net_margin", "roa", "roe", "current_ratio", "ocf_margin"):
        assert r_1[code] is not None and abs(r_1[code] - r_1k[code]) < 1e-9

    # Negative equity -> ROE must be None; zero revenue -> margins must be None
    edge = dict(base_curr, turnover_net=0.0, total_equity=-100.0)
    r_edge = {m.metric_code: m.value for m in compute_company_year_metrics("EDGE", "CEMENT", 2026, edge, {"total_equity": -50.0})}
    assert r_edge["gross_margin"] is None
    assert r_edge["roe"] is None


def test_stage4_epv_reverse_dcf_monte_carlo_and_bottom_up_beta():
    """Stage 4: Hand-calculated EPV, Hamada bottom-up beta, Reverse DCF round-trip, and deterministic Monte Carlo."""
    from backend.app.services.valuation import (
        compute_bottom_up_beta,
        compute_epv,
        compute_monte_carlo_dcf,
        compute_reverse_dcf_implied_growth,
    )

    # Hamada: 0.85 * (1 + (1 - 0.30) * 0.50) = 1.1475
    assert abs(compute_bottom_up_beta(0.85, 0.50, 0.30) - 1.1475) < 1e-6

    # Greenwald EPV: NOPAT=100*(1-0.30)=70B; EV=70/0.20=350B; Eq=350+20-50=320B; /1B shares = 320.00
    epv = compute_epv(
        ebit_pkr=100e9, tax_rate=0.30, wacc=0.20,
        cash_pkr=20e9, total_debt_pkr=50e9, minority_interest_pkr=0.0, shares_outstanding=1e9,
    )
    assert epv["status"] == "VALID" and abs(epv["intrinsic_value_pkr"] - 320.0) < 0.01

    # Reverse DCF exact round-trip against hand-calculated constant 10% 5Y FCF CAGR
    cf = 20e9
    pv = 0.0
    for yr in range(1, 6):
        cf *= 1.10
        pv += cf / (1.20 ** yr)
    tv = (cf * 1.03) / (0.20 - 0.03)
    target_px = (pv + tv / (1.20 ** 5) + 10e9 - 5e9) / 1e9
    implied_g = compute_reverse_dcf_implied_growth(
        market_price_pkr=target_px, base_fcff=20e9,
        wacc=0.20, terminal_growth=0.03, cash_pkr=10e9, total_debt_pkr=5e9,
        minority_interest_pkr=0.0, shares_outstanding=1e9,
    )
    assert implied_g is not None and abs(implied_g - 0.10) < 0.0005

    # Monte Carlo determinism & percentile ordering
    mc1 = compute_monte_carlo_dcf(20e9, 0.08, 0.20, 0.03, 10e9, 5e9, 0.0, 1e9, n_draws=500, seed=42)
    mc2 = compute_monte_carlo_dcf(20e9, 0.08, 0.20, 0.03, 10e9, 5e9, 0.0, 1e9, n_draws=500, seed=42)
    assert mc1 is not None and mc1 == mc2
    assert mc1["p10"] <= mc1["p25"] <= mc1["p50"] <= mc1["p75"] <= mc1["p90"]
    assert mc1["conservative_entry_range_pkr"] == [mc1["p10"], mc1["p25"]]


def test_stage5_trade_readiness_explicit_rule_gates():
    """Stage 5: Rule-computed TRADE_READY vs RESEARCH_ONLY vs INSUFFICIENT_VERIFIED_DATA."""
    from backend.app.core import evaluate_trade_readiness

    today = dt.date(2026, 12, 11)
    clean_contract = {
        "available": True,
        "valuation_status": "VERIFIED",
        "valuation_data_warning": None,
        "valuation_divergence_warning": False,
        "circular_debt_haircut_per_share": 0.0,
        "params": {"valuation_confidence": "HIGH", "scale_anomalies_blocked": 0},
    }
    # Liquid ticker (LUCK has ADV60 >> 25M in risk_analytics.json) -> TRADE_READY
    tr_ok = evaluate_trade_readiness("LUCK", clean_contract, True, today, 30.0, today)
    assert tr_ok["status"] == "TRADE_READY" and tr_ok["reasons"] == []

    # Model divergence > 50% -> RESEARCH_ONLY with MODEL_DIVERGENCE flag
    div_contract = dict(clean_contract, valuation_divergence_warning=True, params={"valuation_confidence": "LOW"})
    tr_div = evaluate_trade_readiness("LUCK", div_contract, True, today, 30.0, today)
    assert tr_div["status"] == "RESEARCH_ONLY"
    assert "MODEL_DIVERGENCE" in tr_div["risk_flags"]

    # Stale price (> 5 days) + missing Shariah -> RESEARCH_ONLY with itemized reasons
    tr_stale = evaluate_trade_readiness("LUCK", clean_contract, False, dt.date(2026, 11, 1), 30.0, today)
    assert tr_stale["status"] == "RESEARCH_ONLY"
    assert "STALE_PRICE" in tr_stale["risk_flags"]
    assert "SHARIAH_INDETERMINATE" in tr_stale["risk_flags"]

    # Blocked valuation -> INSUFFICIENT_VERIFIED_DATA
    blk = dict(clean_contract, available=False, valuation_status="INSUFFICIENT_VERIFIED_DATA")
    tr_blk = evaluate_trade_readiness("LUCK", blk, True, today, 30.0, today)
    assert tr_blk["status"] == "INSUFFICIENT_VERIFIED_DATA"


def test_stage6_ml_hac_tstat_dsr_and_safe_publication_lag():
    """Stage 6: HAC Newey-West t-stat, Deflated Sharpe Ratio, 2-day pub lag, and 37.5 bps PSX tx cost."""
    from backend.app.services.ml_pipeline import (
        PROMOTION_GATE_CONFIG,
        PUBLICATION_SAFE_LAG_DAYS,
        ROUND_TRIP_TX_COST,
        _deflated_sharpe_probability,
        _hac_newey_west_tstat,
    )

    assert PUBLICATION_SAFE_LAG_DAYS == 2
    assert abs(ROUND_TRIP_TX_COST - 0.00375) < 1e-9
    assert PROMOTION_GATE_CONFIG["min_hac_t_stat"] == 2.0
    assert PROMOTION_GATE_CONFIG["min_deflated_sharpe_prob"] == 0.95

    t_sig = _hac_newey_west_tstat([0.12, 0.10, 0.14, 0.09, 0.11, 0.13, 0.10, 0.12])
    t_zero = _hac_newey_west_tstat([0.10, -0.10, 0.10, -0.10, 0.10, -0.10, 0.10, -0.10])
    assert t_sig > 5.0 and abs(t_zero) < 0.05

    dsr_high = _deflated_sharpe_probability(2.5, n_obs=16, n_trials=4)
    dsr_low = _deflated_sharpe_probability(0.2, n_obs=16, n_trials=4)
    dsr_more_trials = _deflated_sharpe_probability(1.5, n_obs=16, n_trials=20)
    dsr_fewer_trials = _deflated_sharpe_probability(1.5, n_obs=16, n_trials=2)
    assert dsr_high > dsr_low
    assert dsr_more_trials < dsr_fewer_trials


def test_scale_period_filename_and_ligature_regression_guards():
    """Regression guards for scale detection, board-date filtering, hex-hash filename years, and custom PDF ligatures."""
    from backend.app.services.pdf_extractor import (
        _nfkc,
        detect_scale,
        extract_fy_from_filename,
        extract_period_end_from_filename,
        parse_period_end,
    )

    # 1. Scale detection: reject negative-number false thousands & prose millions; accept OCR 'OOOs
    assert detect_scale("Rupees\nCash outflow (500,000)\nTotal assets 12,000,000") == 1.0
    assert detect_scale("Rupees\nThe Company invested Rs. 73 million in capital projects.") == 1.0
    assert detect_scale("Condensed Interim Cash Flow (Rs. 'OOOs)\nCash generated 12,345") == 1000.0
    assert detect_scale("Rupees in '000\nRevenue 1,234,567") == 1000.0

    # 2. Board approval date must never override statement period-end date
    txt_board = "Statement of Profit or Loss for the year ended June 30, 2026. Authorized for issue on September 15, 2026."
    assert parse_period_end(txt_board, fye_month_hint=6, is_interim=False) == (2026, "2026-06-30")
    assert parse_period_end("Authorized for issue by the Board on September 15, 2026", fye_month_hint=6, is_interim=False) is None

    # 3. Filename year/date extraction must never match hex hashes or typo years (1560, 1772, 2925) or mid-month filing dates
    assert extract_fy_from_filename("EFERT_Quarterly_DATE_REVIEW_EFERT_156096b56fc2_80c766.pdf") is None
    assert extract_fy_from_filename("PSO_Quarterly_DATE_REVIEW_PSO_f747e8fb273b_17728a.pdf") is None
    assert extract_fy_from_filename("PPL_2925-09-30_Quarterly_264362_357f5d.pdf") is None
    assert extract_fy_from_filename("LUCK_AnnualReport_FY2025.pdf") == 2025
    assert extract_period_end_from_filename("DGKC_Quarterly_Period_Ended_2021-03-04_2296bc40.pdf") is None
    assert extract_period_end_from_filename("LUCK_Quarterly_Period_Ended_2025-12-31_248070.pdf") == "2025-12-31"

    # 4. Custom PDF font ligatures normalized cleanly
    assert _nfkc("Deprecia\u019fon and amor\u019fsa\u019fon") == "Depreciation and amortisation"
    assert _nfkc("Profi\u014dt a\u014der tax").lower() == "profiftt after tax" or _nfkc("A\u014der tax") == "After tax"


def test_stage8_4col_ytd_vs_3m_disambiguation_all_layouts():
    """Stage 8 Regression: 4-col interim PL selects cumulative H1/9M over standalone 3M across all PSX layouts."""
    from backend.app.services.pdf_extractor import _select_quarterly_columns

    # Case 1: NML layout — 'Period ended' (left) vs 'Quarter ended' (right), title has 'NINE MONTHS'
    rows_nml = [
        [(50.0, 20.0, 400.0, 30.0, "Consolidated Condensed Interim Statement of Profit or Loss")],
        [(50.0, 35.0, 400.0, 45.0, "For the nine months ended 31 March 2024 (Un-audited)")],
        [(230.0, 60.0, 290.0, 70.0, "Period"), (295.0, 60.0, 330.0, 70.0, "ended"),
         (370.0, 60.0, 415.0, 70.0, "Quarter"), (420.0, 60.0, 455.0, 70.0, "ended")],
        [(230.0, 80.0, 260.0, 90.0, "2024"), (295.0, 80.0, 325.0, 90.0, "2023"),
         (370.0, 80.0, 400.0, 90.0, "2024"), (430.0, 80.0, 460.0, 90.0, "2023")],
        [(40.0, 110.0, 100.0, 120.0, "REVENUE"),
         (220.0, 110.0, 275.0, 120.0, "159,350,195"), (285.0, 110.0, 340.0, 120.0, "143,229,022"),
         (360.0, 110.0, 410.0, 120.0, "56,507,526"), (420.0, 110.0, 470.0, 120.0, "49,187,215")],
    ]
    sx, _, _, is_cum = _select_quarterly_columns(rows_nml, "PL", 2024, 2023)
    assert is_cum is True and sx["CUR"] < 300.0  # Left cumulative pair selected!

    # Case 2: PPL split-row layout — left years on row 3, right years on row 4!
    rows_ppl = [
        [(80.0, 50.0, 350.0, 60.0, "CONDENSED CONSOLIDATED INTERIM STATEMENT OF PROFIT OR LOSS")],
        [(80.0, 65.0, 300.0, 75.0, "FOR THE NINE MONTHS PERIOD ENDED MARCH 31, 2025")],
        [(310.0, 90.0, 350.0, 98.0, "Quarter"), (352.0, 90.0, 375.0, 98.0, "ended"),
         (440.0, 90.0, 465.0, 98.0, "Nine"), (467.0, 90.0, 495.0, 98.0, "months")],
        [(320.0, 106.0, 345.0, 114.0, "2025"), (385.0, 106.0, 410.0, 114.0, "2024"),
         (445.0, 106.0, 475.0, 114.0, "March"), (510.0, 106.0, 535.0, 114.0, "March")],
        [(448.0, 114.0, 472.0, 122.0, "2025"), (510.0, 114.0, 534.0, 122.0, "2024")],
        [(80.0, 140.0, 180.0, 150.0, "Revenue from contracts"),
         (320.0, 140.0, 360.0, 150.0, "64,485,604"), (385.0, 140.0, 425.0, 150.0, "75,506,190"),
         (445.0, 140.0, 490.0, 150.0, "192,561,016"), (510.0, 140.0, 555.0, 150.0, "226,523,512")],
    ]
    sx_ppl, _, _, is_cum_ppl = _select_quarterly_columns(rows_ppl, "PL", 2025, 2024)
    assert is_cum_ppl is True and sx_ppl["CUR"] > 420.0  # Right cumulative pair selected!

    # Case 3: EFERT H1 FY2018 (includes 2017 comparative column)
    rows_efert = [
        [(40.0, 40.0, 300.0, 50.0, "for the half year ended june 30, 2018")],
        [(240.0, 125.0, 290.0, 133.0, "Quarter ended"), (370.0, 125.0, 430.0, 133.0, "Half year ended")],
        [(225.0, 145.0, 245.0, 153.0, "2018"), (292.0, 145.0, 312.0, 153.0, "2017"),
         (355.0, 145.0, 375.0, 153.0, "2018"), (424.0, 145.0, 444.0, 153.0, "2017")],
        [(40.0, 175.0, 90.0, 185.0, "Net sales"),
         (220.0, 175.0, 260.0, 185.0, "22,897,535"), (288.0, 175.0, 328.0, 185.0, "17,247,288"),
         (355.0, 175.0, 395.0, 185.0, "41,116,414"), (422.0, 175.0, 462.0, 185.0, "27,311,019")],
    ]
    sx_ef, _, _, _ = _select_quarterly_columns(rows_efert, "PL", 2018, 2017)
    assert sx_ef["CUR"] > 340.0  # Right H1 pair selected!

    # Case 4: HUBC concatenated 'Mar2020' / 'Mar2019' with numeric '3 months ended' vs '9 months ended'
    rows_hubc = [
        [(270.0, 140.0, 390.0, 148.0, "3 months ended 3 months ended"),
         (430.0, 140.0, 550.0, 148.0, "9 months ended 9 months ended")],
        [(280.0, 152.0, 310.0, 160.0, "Mar2020"), (355.0, 152.0, 385.0, 160.0, "Mar2019"),
         (440.0, 152.0, 470.0, 160.0, "Mar2020"), (510.0, 152.0, 540.0, 160.0, "Mar2019")],
        [(40.0, 195.0, 100.0, 205.0, "Turnover"),
         (275.0, 195.0, 315.0, 205.0, "7,059,511"), (350.0, 195.0, 390.0, 205.0, "8,839,930"),
         (435.0, 195.0, 475.0, 205.0, "20,754,794"), (505.0, 195.0, 545.0, 205.0, "27,929,398")],
    ]
    sx_hb, _, _, _ = _select_quarterly_columns(rows_hubc, "PL", 2020, 2019)
    assert sx_hb["CUR"] > 420.0  # Right 9M pair selected!


def test_stage8_basis_segment_da_capex_cfi_eps_ebit_and_ifrs5_guards():
    """Stage 8 Regression: covers every confirmed defect from the Independent Stage 8 Audit."""
    from backend.app.services.pdf_extractor import _detect_structural_statement

    # 1. Hyphenated UN-CONSOLIDATED (HUBC FY2022) must NEVER classify as CONSOLIDATED
    st_h, bas_h = detect_statement_header("UN-CONSOLIDATED STATEMENT OF FINANCIAL POSITION AS AT JUNE 30, 2022")
    assert st_h == "BS" and bas_h == "UNCONSOLIDATED"

    # 2. Operating Segment notes (AIRLINK Note 21 p.35) rejected by both header & structural detectors
    seg_txt = "21 OPERATING SEGMENT INFORMATION\nCost of sales Gross profit Profit before tax 2025 2024"
    assert detect_statement_header(seg_txt, full_page_text=seg_txt)[0] is None
    seg_rows = [
        [(40.0, 20.0, 260.0, 30.0, "21 OPERATING SEGMENT INFORMATION")],
        [(300.0, 50.0, 330.0, 60.0, "2025"), (380.0, 50.0, 410.0, 60.0, "2024")],
    ]
    assert _detect_structural_statement(seg_rows, seg_txt)[0] is None

    # 3. 'nvesting' -> 'investing' bug fixed: clean investing labels map to net_cash_cfi
    assert _map_label("Net cash used in investing activities", "CF") == "net_cash_cfi"
    assert _map_label("Net cash (utilised in) / generated from investing activities", "CF") == "net_cash_cfi"
    assert _map_label("Net cash generated from / (utlilised in) operating activities", "CF") == "net_cash_cfo"

    # 4. D&A excludes accumulated depreciation (SYS FY2022 p.216) & deferred grants
    assert _map_label("Accumulated depreciation", "CF") is None
    assert _map_label("Accumulated amortisation of intangibles", "CF") is None
    assert _map_label("Depreciation on property, plant and equipment", "CF") == "depreciation_amortisation"

    # 5. CapEx covers PAEL OCR 'properly', ENGROH '&', SYS intangibles, MARI E&P (strictly under INVESTING)
    assert _map_label("Purchase of properly, plant and equipment", "CF", cf_section="INVESTING") == "capex"
    assert _map_label("Purchases of property, plant & equipment and intangible assets", "CF", cf_section="INVESTING") == "capex"
    assert _map_label("Purchase / Development of intangibles", "CF", cf_section="INVESTING") == "capex"
    assert _map_label("Development and production assets", "CF", cf_section="INVESTING") == "capex"
    assert _map_label("Exploration and evaluation assets", "CF", cf_section="INVESTING") == "capex"
    assert _map_label("Development and production assets", "CF", cf_section="OPERATING") is None
    assert _map_label("Proceeds from disposal of property, plant and equipment", "CF", cf_section="INVESTING") is None

    # 6. EPS priority (PPL 'Basic and diluted') & unit-header exclusion (EFERT 'except for earnings per share')
    assert _map_label("Basic and diluted earnings per share (Rs.)", "PL") == "eps_basic"
    assert _map_label("Earnings per share - basic and diluted (in Rupees)", "PL") == "eps_basic"
    assert _map_label("(Amounts in thousand except for earnings per share)", "PL") is None

    # 7. SNGP 'Operating income net of cost of gas sales' excluded from EBIT; tariff revenue maps to turnover_net
    assert _map_label("Operating income net of cost of gas sales", "PL") is None
    assert _map_label("Operating profit", "PL") == "operating_profit_ebit"
    assert _map_label("Revenue and tariff adjustment", "PL") == "turnover_net"

    # 8. IFRS 5 Discontinued Operations (LUCK/SEARL) & Post-Tax Non-Refinery (ATRL) strictly reconcile; garble rejected
    ifrs5_items = [
        ExtractedLineItem("turnover_net", "Revenue", 28_599_834.0, 219, "PL", 2025),
        ExtractedLineItem("profit_before_tax", "Profit before income tax", 1_531_229.0, 219, "PL", 2025),
        ExtractedLineItem("income_tax", "Income tax expense", -723_861.0, 219, "PL", 2025),
        ExtractedLineItem("profit_after_tax_continuing", "Profit from continuing operations", 807_368.0, 219, "PL", 2025),
        ExtractedLineItem("profit_discontinued_operations", "Loss from discontinued operations - net of tax", -2_179_511.0, 219, "PL", 2025),
        ExtractedLineItem("profit_after_tax", "Loss for the year", -1_372_143.0, 219, "PL", 2025),
    ]
    assert validate_statement_items("PL", ifrs5_items) == []

    garble_ocr_pl = [
        ExtractedLineItem("turnover_net", "Revenue", 20_960.66, 14, "PL", 2025),
        ExtractedLineItem("profit_after_tax", "Profit after tax", 1_013_273_690.0, 14, "PL", 2025),
    ]
    garble_errs = validate_statement_items("PL", garble_ocr_pl)
    assert any("internal magnitude corruption" in e for e in garble_errs)


def test_stage8_cross_period_scale_guard_catches_1000x_and_ocr_garble():
    """Stage 8 Regression: Cross-period scale validator recalibrates 1000x errors and quarantines OCR garble."""
    from types import SimpleNamespace
    from backend.app.services.ingestion import validate_cross_period_scale_in_memory

    comp = SimpleNamespace(ticker="CPHL", market_cap_pkr=15e9)
    # Case A: Simultaneous 1,000x BS & PL overstatement (9.98T assets vs 10.7B median) -> recalibrated 1000 -> 1
    st_bs = ExtractedStatement(
        ticker="CPHL", fiscal_year=2024, period_end_date="2023-09-30", period_type="Q1",
        is_cumulative_ytd=False, basis="UNCONSOLIDATED", statement_type="BS", currency="PKR",
        reporting_scale=1000.0, reported_unit="PKR_THOUSANDS", source_file="cphl_q1.pdf",
        source_sha256="a" * 64, extraction_method="PYMUPDF_COORDS", validation_status="VERIFIED",
        line_items=[ExtractedLineItem("total_assets", "Total Assets", 9_979_040_080.0, 6, "BS", 2024)],
    )
    validate_cross_period_scale_in_memory(
        [st_bs], comp, ref_assets_by_basis={"UNCONSOLIDATED": 10.7e9}, ref_rev_by_basis={"UNCONSOLIDATED": 12.0e9}
    )
    assert st_bs.reporting_scale == 1.0 and st_bs.validation_status == "VERIFIED"

    # Case B: Internal OCR dot/comma garble (FFL: rev=20,960.66, PAT=1.01B) -> NEVER rescaled to 1e6; quarantined!
    st_ffl = ExtractedStatement(
        ticker="FFL", fiscal_year=2025, period_end_date="2025-09-30", period_type="9M",
        is_cumulative_ytd=True, basis="UNCONSOLIDATED", statement_type="PL", currency="PKR",
        reporting_scale=1.0, reported_unit="PKR", source_file="ffl_9m.pdf",
        source_sha256="b" * 64, extraction_method="TESSERACT_OCR_V5", validation_status="VERIFIED",
        line_items=[
            ExtractedLineItem("turnover_net", "Revenue", 20_960.66, 14, "PL", 2025),
            ExtractedLineItem("profit_after_tax", "Profit after tax", 1_013_273_690.0, 14, "PL", 2025),
        ],
    )
    validate_cross_period_scale_in_memory(
        [st_ffl], SimpleNamespace(ticker="FFL", market_cap_pkr=40e9),
        ref_assets_by_basis={"UNCONSOLIDATED": 15e9}, ref_rev_by_basis={"UNCONSOLIDATED": 12.3e9},
    )
    assert st_ffl.reporting_scale == 1.0
    assert st_ffl.validation_status == "REVIEW_REQUIRED"
    assert any("CROSS_PERIOD_SCALE_ANOMALY" in e for e in st_ffl.validation_errors)


def test_stage8_closure_parser_and_scale_guards():
    """Stage 8 Final Closure Regressions: Cost-of-revenue priority, title PAT guard, FX/reval/amp mappings, filename month-end, 10-digit scale, and CF anchor ranking."""
    from backend.app.services.ingestion import _candidate_rank
    from backend.app.services.pdf_extractor import (
        _map_label,
        detect_scale,
        extract_period_end_from_filename,
    )

    # 1. Cost of revenue MUST map to cost_of_sales and NEVER turnover_net (HUBC Q1 FY2027 fix)
    assert _map_label("Cost of revenue", "PL") == "cost_of_sales"
    assert _map_label("Cost of revenue PROFIT", "PL") == "cost_of_sales"
    assert _map_label("Revenue from contracts with customers", "PL") == "turnover_net"

    # 2. Statement title banners must NEVER map to profit_after_tax (FCCL FY2018 OCR fix)
    assert _map_label("Statement of Profit or Loss for the year ended 30 June 2018", "PL") is None
    assert _map_label("(Loss) / profit before taxation", "PL") == "profit_before_tax"
    assert _map_label("(Loss) / profit after taxation", "PL") == "profit_after_tax"

    # 3. BS '&' and associates revaluation reserve mappings (EFERT 9M OCR & FFC FY2023 BS fixes)
    assert _map_label("TOTAL EQUITY & LIABILITIES", "BS") == "total_equity_and_liabilities"
    assert _map_label("Share in revaluation reserve of associates–net", "BS") == "revaluation_reserve"
    assert _map_label("Share of revaluation reserve of associates", "BS") == "revaluation_reserve"

    # 4. CF FX & omitted-'in' net change mappings (PPL, SYS, FFC CF fixes)
    assert _map_label("Net foreign exchange differences", "CF") == "fx_effect_on_cash"
    assert _map_label("Net increase / (decrease) cash and cash equivalents", "CF") == "net_change_in_cash"

    # 5. Filename period-end guard rejects mid-month PSX transmission dates (DGKC 2025-02-27) while keeping month-ends (PRL 2022-12-31)
    assert extract_period_end_from_filename("DGKC_Quarterly_Period_Ended_2025-02-27_dec54f32.pdf") is None
    assert extract_period_end_from_filename("DGKC_Quarterly_Period_Ended_2026-02-26_72d6027c.pdf") is None
    assert extract_period_end_from_filename("PRL_Quarterly_Period_Ended_2022-12-31_HalfYearly_d86065.pdf") == "2022-12-31"

    # 6. 10-digit exact-Rupees scale heuristic (SAZEW 9M OCR) vs explicit thousands header
    sazew_like = "AS AT MARCH 31, 2024\nAssets 21,097,437,622\nLiabilities 13,975,754,402\nEquity 7,121,683,220\nReserves 5,959,817,388"
    assert detect_scale(sazew_like) == 1.0
    assert detect_scale("Rupees in '000\nAssets 21,097,437,622\nLiabilities 13,975,754,402\nEquity 7,121,683,220\nReserves 5,959,817,388") == 1000.0

    # 7. CF candidate ranking prefers VERIFIED Direct CF with CapEx+D&A over Indirect CF missing CapEx (FCCL FY2023)
    cf_direct = ExtractedStatement(
        ticker="FCCL", fiscal_year=2023, period_end_date="2023-06-30", period_type="FY",
        basis="UNCONSOLIDATED", statement_type="CF", reporting_scale=1000.0,
        source_file="FCCL_AnnualReport_FY2023.pdf", source_sha256="a" * 64,
        validation_status="VERIFIED",
        line_items=[
            ExtractedLineItem("net_cash_cfo", "CFO", 16200329.0, 172, "CF", 2023),
            ExtractedLineItem("capex", "CapEx", -33903442.0, 172, "CF", 2023),
            ExtractedLineItem("depreciation_amortisation", "D&A", 3649886.0, 172, "CF", 2023),
            ExtractedLineItem("cash_ending", "Cash end", -3560524.0, 172, "CF", 2023),
        ],
    )
    cf_indirect = ExtractedStatement(
        ticker="FCCL", fiscal_year=2023, period_end_date="2023-06-30", period_type="FY",
        basis="UNCONSOLIDATED", statement_type="CF", reporting_scale=1000.0,
        source_file="FCCL_AnnualReport_FY2023.pdf", source_sha256="a" * 64,
        validation_status="VERIFIED",
        line_items=[
            ExtractedLineItem("net_cash_cfo", "CFO", 16200329.0, 212, "CF", 2023, note_ref="39"),
            ExtractedLineItem("depreciation_amortisation", "D&A", 3649886.0, 212, "CF", 2023),
            ExtractedLineItem("cash_ending", "Cash end", -3560524.0, 212, "CF", 2023),
        ],
    )
    assert _candidate_rank(cf_direct, 1000.0) > _candidate_rank(cf_indirect, 1000.0)


# ===========================================================================
# Section: Stage 9 Trading Decision Readiness & Production Audit Guards
# ===========================================================================


def test_stage9_split_adjusted_price_repair_and_continuity():
    """Stage 9: Deterministic split/bonus & Yahoo pre-split glitch repair + 0 >20% jumps in live DB."""
    from backend.app.services.market_data import repair_split_adjusted_series
    from backend.app.core import MarketObservation

    # Synthetic LUCK-like 5:1 split with 3-day Yahoo pre-split glitch pocket
    raw_series = [1400.0, 1425.0, 286.0, 281.0, 279.0, 1385.0, 1450.0, 1525.0, 310.0, 315.0]
    cleaned, events = repair_split_adjusted_series(raw_series)
    assert len(events) == 2
    for prev_v, cur_v in zip(cleaned, cleaned[1:]):
        assert abs(cur_v / prev_v - 1.0) < 0.10, f"Unrepaired jump: {prev_v} -> {cur_v}"
    assert abs(cleaned[-1] - 315.0) < 1e-6  # Post-split anchor preserved verbatim

    # Live DB check: zero >20% single-day jumps in adjusted_close_pkr across all 30 companies
    db = SessionLocal()
    try:
        for comp in db.query(Company).order_by(Company.ticker).all():
            rows = (
                db.query(MarketObservation.observation_date, MarketObservation.adjusted_close_pkr)
                .filter(MarketObservation.company_id == comp.id)
                .order_by(MarketObservation.observation_date.asc())
                .all()
            )
            prev_px = None
            for dt_v, adj_px in rows:
                if prev_px and prev_px > 0 and adj_px and adj_px > 0:
                    assert abs(adj_px / prev_px - 1.0) <= 0.20, (
                        f"{comp.ticker} {dt_v} adjusted_close jump: {prev_px} -> {adj_px}"
                    )
                prev_px = adj_px
    finally:
        db.close()


def test_stage9_wacc_sovereign_floor_and_tax_normalization_guard():
    """Stage 9: WACC >= sovereign Rf + 100bps and multi-year tax guard eliminates one-off tax credits while preserving structural exemptions."""
    from backend.app.services.valuation import compute_normalized_effective_tax_rate

    # Heavily leveraged firm whose unfloored WACC drops below 12.85% PIB yield gets sovereign-floored
    w_raw = compute_wacc(ke=0.23, kd=0.1285, equity_weight=0.25, debt_weight=0.75, tax_rate=0.55, sector_code="OMC")
    w_flr = compute_wacc(ke=0.23, kd=0.1285, equity_weight=0.25, debt_weight=0.75, tax_rate=0.55, sector_code="OMC", sovereign_floor=0.1385)
    assert w_raw is not None and w_raw < 0.1285
    assert w_flr == 0.1385

    # One-off E&P tax credit (5% latest vs 35% prior median) normalized to multi-year median
    ep_hist = {
        2023: {"profit_before_tax": 100.0, "income_tax": -35.0},
        2024: {"profit_before_tax": 100.0, "income_tax": -38.0},
        2025: {"profit_before_tax": 100.0, "income_tax": -32.0},
        2026: {"profit_before_tax": 100.0, "income_tax": -5.0},
    }
    t_ep, src_ep, meta_ep = compute_normalized_effective_tax_rate(ep_hist, 2026, ep_hist[2026])
    assert src_ep == "VERIFIED_ICAP_EFFECTIVE"
    assert meta_ep["normalized_from_multiyear_median"] is True
    assert abs(t_ep - 0.35) < 1e-6

    # Structural IT export low-tax regime (6-11% every year) preserved as-is
    it_hist = {
        2023: {"profit_before_tax": 100.0, "income_tax": -6.0},
        2024: {"profit_before_tax": 100.0, "income_tax": -10.0},
        2025: {"profit_before_tax": 100.0, "income_tax": -11.0},
    }
    t_it, _, meta_it = compute_normalized_effective_tax_rate(it_hist, 2025, it_hist[2025])
    assert meta_it["normalized_from_multiyear_median"] is False
    assert abs(t_it - 0.11) < 1e-6

    # Live DB invariant: zero COMPOSITE ValuationRun rows have WACC < 12.85% sovereign Rf
    db = SessionLocal()
    try:
        low_rows = (
            db.query(ValuationRun)
            .filter(ValuationRun.model_type == "COMPOSITE", ValuationRun.wacc.isnot(None), ValuationRun.wacc < 0.1285)
            .all()
        )
        assert low_rows == []
    finally:
        db.close()


def test_stage9_trade_readiness_single_model_cf_gate_and_shariah_flags():
    """Stage 9: Single-model fallbacks, missing verified CF, missing free-float blocked from TRADE_READY; risk flags explicit."""
    from backend.app.core import evaluate_trade_readiness

    today = dt.date(2026, 12, 11)
    base_contract = {
        "available": True,
        "valuation_status": "VERIFIED",
        "valuation_data_warning": None,
        "valuation_divergence_warning": False,
        "circular_debt_haircut_per_share": 0.0,
        "upside_pct": 0.25,
        "params": {
            "valuation_confidence": "HIGH",
            "scale_anomalies_blocked": 0,
            "verified_statement_types_latest": ["BS", "CF", "PL"],
            "normalized_weights": {"DCF_FCFF": 0.588, "RELATIVE_MULTIPLES": 0.412},
        },
    }
    # 1. Single-model fallback (PAEL/SSGC/TREET pattern) -> MUST be RESEARCH_ONLY
    single_mod = dict(base_contract, params=dict(base_contract["params"], normalized_weights={"RELATIVE_MULTIPLES": 1.0}))
    tr_single = evaluate_trade_readiness("LUCK", single_mod, True, today, 30.0, today, shariah_compliant=True)
    assert tr_single["status"] == "RESEARCH_ONLY"
    assert tr_single["checks"]["valuation_models_converged"] is False
    assert "SINGLE_MODEL_FALLBACK" in tr_single["risk_flags"]

    # 2. Missing VERIFIED CF (SSGC FY2026 pattern) -> MUST fail accounting gate
    no_cf = dict(base_contract, params=dict(base_contract["params"], verified_statement_types_latest=["BS", "PL"]))
    tr_nocf = evaluate_trade_readiness("LUCK", no_cf, True, today, 30.0, today, shariah_compliant=True)
    assert tr_nocf["status"] == "RESEARCH_ONLY"
    assert tr_nocf["checks"]["accounting_gates_passed"] is False
    assert "INCOMPLETE_VERIFIED_STATEMENTS" in tr_nocf["risk_flags"]

    # 3. Missing free float must NOT silently pass liquidity gate
    tr_noff = evaluate_trade_readiness("LUCK", base_contract, True, today, None, today, shariah_compliant=True)
    assert tr_noff["status"] == "RESEARCH_ONLY"
    assert tr_noff["checks"]["liquidity_passed"] is False
    assert "LOW_FREE_FLOAT" in tr_noff["risk_flags"]

    # 4. Shariah proxy flag & overvaluation flag surface transparently
    overval = dict(base_contract, upside_pct=-0.68, params=dict(base_contract["params"], latest_beneish_m_score=-1.4))
    tr_ov = evaluate_trade_readiness("LUCK", overval, True, today, 30.0, today, shariah_compliant=False)
    assert tr_ov["status"] == "TRADE_READY"
    assert "SHARIAH_PROXY_SCREEN_FLAGGED" in tr_ov["risk_flags"]
    assert "ELEVATED_ACCRUAL_RISK" in tr_ov["risk_flags"]
    assert "OVERVALUED_VS_BASE_FV" in tr_ov["risk_flags"]


def test_stage9_core_ebit_strips_embedded_other_income_and_mebl_bank_income():
    """Stage 9: Core EBIT derives GP from rev-cos & strips embedded other income (ATRL); bank ratios use total_bank_income (MEBL)."""
    from backend.app.services.fundamentals import _derive_ebit, compute_company_year_metrics

    # ATRL FY2017 pattern (no explicit gross_profit row; explicit EBIT embeds other_operating_income)
    atrl_facts = {
        "turnover_net": 101_411_792_000.0,
        "cost_of_sales": -97_078_919_000.0,
        "operating_profit_ebit": 4_920_365_000.0,
        "other_operating_income": 1_434_222_000.0,
        "profit_after_tax": 7_414_814_000.0,
    }
    core_ebit = _derive_ebit(atrl_facts)
    gp = 101_411_792_000.0 - 97_078_919_000.0
    assert core_ebit is not None and core_ebit <= gp
    m_atrl = {m.metric_code: m for m in compute_company_year_metrics("ATRL", "REFINERY", 2017, atrl_facts)}
    assert m_atrl["operating_margin"].value is not None and m_atrl["gross_margin"].value is not None
    assert m_atrl["operating_margin"].value <= m_atrl["gross_margin"].value

    # MEBL pattern (total_bank_income instead of turnover_net)
    mebl_facts = {
        "total_bank_income": 290_647_948_000.0,
        "gross_profit": 252_454_511_000.0,
        "profit_attributable_owners": 90_717_235_000.0,
        "total_assets": 4_000_000_000_000.0,
        "total_equity": 300_000_000_000.0,
    }
    m_mebl = {m.metric_code: m for m in compute_company_year_metrics("MEBL", "COMMERCIAL_BANKS", 2025, mebl_facts)}
    assert m_mebl["net_spread_margin"].value is not None and 0.80 < m_mebl["net_spread_margin"].value < 0.90
    assert m_mebl["net_margin"].value is not None and 0.30 < m_mebl["net_margin"].value < 0.35


def test_stage9_zero_rejected_metrics_and_zero_percentile_preservation():
    """Stage 9: Zero REJECTED-sourced metrics, zero OM>GM violations, SEARL FY19 clean, and 0.0 percentile preserved."""
    from backend.app.core import FactorScore, FundamentalMetric
    from sqlalchemy import func as _sql_func

    db = SessionLocal()
    try:
        rej_cnt = (
            db.query(FundamentalMetric)
            .filter(FundamentalMetric.source_provenance_json.like("%REJECTED%"))
            .count()
        )
        assert rej_cnt == 0, f"Found {rej_cnt} FundamentalMetric rows sourced from REJECTED statements"

        # SEARL FY2019 consolidated CF scale-clash blocked -> no 1948% dividend yield
        searl = db.query(Company).filter(Company.ticker == "SEARL").first()
        searl_dy = (
            db.query(FundamentalMetric.value)
            .filter(
                FundamentalMetric.company_id == searl.id,
                FundamentalMetric.fiscal_year == 2019,
                FundamentalMetric.basis == "CONSOLIDATED",
                FundamentalMetric.metric_code == "dividend_yield",
            )
            .scalar()
        )
        assert searl_dy is None

        # Zero OM > GM across all 30 companies
        gm_rows = db.query(FundamentalMetric).filter(FundamentalMetric.metric_code == "gross_margin", FundamentalMetric.value.isnot(None)).all()
        om_rows = db.query(FundamentalMetric).filter(FundamentalMetric.metric_code == "operating_margin", FundamentalMetric.value.isnot(None)).all()
        gm_map = {(r.company_id, r.fiscal_year, r.basis): r.value for r in gm_rows}
        for r in om_rows:
            gm_v = gm_map.get((r.company_id, r.fiscal_year, r.basis))
            if gm_v is not None:
                assert r.value <= gm_v + 0.002, f"OM {r.value} > GM {gm_v} on cid={r.company_id} FY{r.fiscal_year}"

        # Legitimate 0.0 percentile score preserved (not overwritten to 50.0)
        min_val_score = db.query(_sql_func.min(FactorScore.value_score)).scalar()
        assert min_val_score == 0.0
    finally:
        db.close()


# ===========================================================================
# Section: Stage 10 Pre-Production Validation & Deployment Readiness Guards
# ===========================================================================


def test_stage10_corporate_actions_official_reconciliation_and_raw_preservation():
    """Stage 10: LUCK (5:1 split), MARI (800% bonus), SYS (5:1 split + 100% bonus) verified vs official PSX records."""
    from backend.app.core import CorporateAction, MarketObservation

    db = SessionLocal()
    try:
        rows = (
            db.query(Company.ticker, CorporateAction)
            .join(CorporateAction, CorporateAction.company_id == Company.id)
            .filter(Company.ticker.in_(("LUCK", "MARI", "SYS")), CorporateAction.action_type != "CASH_DIVIDEND")
            .all()
        )
        by_key = {(tk, ca.ex_date.isoformat()): ca for tk, ca in rows}

        # LUCK 5-for-1 split (ex 2025-04-21, record 2025-04-25, board notice 2025-02-21)
        luck_ca = by_key[("LUCK", "2025-04-21")]
        assert luck_ca.action_type == "SPLIT" and luck_ca.split_ratio == 5.0
        assert luck_ca.record_date == dt.date(2025, 4, 25)
        assert "PSX Notice" in (luck_ca.source or "") and "LUCK_AnnualReport_FY2025" in (luck_ca.source or "")

        # MARI 800% Bonus Issue (ex 2024-09-16, record 2024-09-18, 9:1 multiplier)
        mari_ca = by_key[("MARI", "2024-09-16")]
        assert mari_ca.action_type == "BONUS_ISSUE" and mari_ca.bonus_percentage == 800.0 and mari_ca.split_ratio == 9.0
        assert mari_ca.record_date == dt.date(2024, 9, 18)
        assert "MARI_AnnualReport_FY2025" in (mari_ca.source or "")

        # SYS 5-for-1 split (ex 2025-05-29, record 2025-05-31) + 100% bonus (ex 2022-03-31)
        sys_ca = by_key[("SYS", "2025-05-29")]
        assert sys_ca.action_type == "SPLIT" and sys_ca.split_ratio == 5.0
        assert sys_ca.record_date == dt.date(2025, 5, 31)
        assert "SYS_AnnualReport_FY2025" in (sys_ca.source or "")
        assert by_key[("SYS", "2022-03-31")].action_type == "BONUS_ISSUE"

        # Raw historical close_price_pkr strictly preserved (pre-split LUCK > 1000 PKR, pre-bonus MARI > 3000 PKR)
        luck_pre = (
            db.query(MarketObservation.close_price_pkr)
            .join(Company, Company.id == MarketObservation.company_id)
            .filter(Company.ticker == "LUCK", MarketObservation.observation_date == dt.date(2025, 4, 9))
            .scalar()
        )
        mari_pre = (
            db.query(MarketObservation.close_price_pkr)
            .join(Company, Company.id == MarketObservation.company_id)
            .filter(Company.ticker == "MARI", MarketObservation.observation_date == dt.date(2024, 9, 4))
            .scalar()
        )
        assert luck_pre is not None and luck_pre > 1400.0
        assert mari_pre is not None and mari_pre > 3400.0
    finally:
        db.close()


def test_stage10_macro_rf_dated_provenance_and_historical_reproducibility():
    """Stage 10: Dated SBP 10Y PIB provenance & point-in-time historical lookup + persisted macro_provenance."""
    from backend.app.services.market_data import load_macro_rates

    curr = load_macro_rates()
    assert curr["risk_free_rate"] == 0.1285
    assert curr["observation_date"] == "2026-11-04"
    assert curr["effective_date"] == "2026-11-04"
    assert curr["wacc_sovereign_floor"] == 0.1385
    assert "sbp.org.pk" in (curr.get("source_url") or "")

    # Reproducible historical point-in-time resolution
    h_2025 = load_macro_rates(as_of_date=dt.date(2025, 6, 1))
    assert h_2025["risk_free_rate"] == 0.11 and h_2025["effective_date"] == "2025-01-15"
    h_jun26 = load_macro_rates(as_of_date=dt.date(2026, 6, 30))
    assert h_jun26["risk_free_rate"] == 0.1261 and h_jun26["wacc_sovereign_floor"] == 0.1361

    db = SessionLocal()
    try:
        comp_runs = (
            db.query(ValuationRun)
            .filter(ValuationRun.model_type == "COMPOSITE", ValuationRun.scenario == "BASE", ValuationRun.is_applicable == True)
            .all()
        )
        assert len(comp_runs) == 30
        for vr in comp_runs:
            p = json.loads(vr.parameters_json or "{}")
            mp = p.get("macro_provenance")
            assert isinstance(mp, dict) and mp.get("observation_date") == "2026-11-04" and mp.get("risk_free_rate") == 0.1285
    finally:
        db.close()


def test_stage10_ddm_suitability_terminal_reinvestment_and_divergence_diagnosis():
    """Stage 10: Sustaining terminal reinvestment rejects negative-median cyclical DCF (NRL); CFA DDM gate excludes low-payout reinvestors."""
    from backend.app.services.valuation import classify_divergence_cause

    # Sustaining terminal CapEx >= D&A invariant: negative median EBIT margin (-0.4%) MUST NOT produce positive TV even if D&A > CapEx
    neg_margin_anchors = {
        "years_count": 8,
        "years_used": list(range(2019, 2027)),
        "base_revenue_pkr": 200e9,
        "current_ebit_margin": 0.071,
        "median_ebit_margin": -0.004,
        "current_capex_ratio": 0.005,
        "median_capex_ratio": 0.004,
        "median_da_ratio": 0.015,
        "eff_tax": 0.39,
    }
    dcf_nrl = compute_fcff_dcf(
        base_fcff=10e9,
        stage1_growth=0.05,
        terminal_growth=0.025,
        wacc=0.22,
        cash_pkr=1e9,
        total_debt_pkr=5e9,
        minority_interest_pkr=0.0,
        trade_debts_pkr=0.0,
        circular_debt_haircut=0.0,
        shares_outstanding=80e6,
        turnover_pkr=200e9,
        sector_code="REFINERY",
        cyclical_anchors=neg_margin_anchors,
    )
    assert dcf_nrl["status"] == "INVALID" and dcf_nrl["reason"] == "NON_POSITIVE_TERMINAL_FCFF"

    # Divergence cause classifier produces structured category + explanation
    diag = classify_divergence_cause(
        sector_code="COMMERCIAL_BANKS",
        div_details={"high_model": "JUSTIFIED_PB", "high_value_pkr": 319.34, "low_model": "DDM_TWO_STAGE", "low_value_pkr": 178.84, "max_min_ratio": 1.79},
        ke=0.2206,
        wacc=None,
    )
    assert diag is not None and diag["category"] == "BANK_ROE_REINVESTMENT_VS_DIVIDEND_DISCOUNT" and len(diag["explanation"]) > 20

    # Live DB: NRL demoted to single-model RESEARCH_ONLY; LUCK DDM cleanly marked UNSUITABLE_LOW_PAYOUT_REINVESTOR
    db = SessionLocal()
    try:
        luck = db.query(Company).filter(Company.ticker == "LUCK").first()
        luck_ddm = db.query(ValuationRun).filter(ValuationRun.company_id == luck.id, ValuationRun.model_type == "DDM_TWO_STAGE", ValuationRun.scenario == "BASE").first()
        assert luck_ddm is not None and luck_ddm.is_applicable is False
        assert json.loads(luck_ddm.parameters_json)["reason"] == "UNSUITABLE_LOW_PAYOUT_REINVESTOR"

        nrl = db.query(Company).filter(Company.ticker == "NRL").first()
        nrl_dcf = db.query(ValuationRun).filter(ValuationRun.company_id == nrl.id, ValuationRun.model_type == "DCF_FCFF", ValuationRun.scenario == "BASE").first()
        assert nrl_dcf is not None and nrl_dcf.is_applicable is False
    finally:
        db.close()


def test_stage10_shariah_verified_vs_proxy_provenance_and_ogdc_ppl_fixes():
    """Stage 10: IFRS BS identity fixes OGDC illiquid ratio (>=25%), Total Revenue fixes PPL (<5%), and proxy vs verified screens are distinguished."""
    from backend.app.services.fundamentals import classify_shariah_provenance, evaluate_from_facts
    from backend.app.core import ShariahScreening

    # OGDC-like multi-subtotal Non-Current Assets (331.85B fixed + 289.14B LT investments/receivables = 620.99B = TA - CA)
    ev_ogdc = evaluate_from_facts(
        ticker="OGDC",
        sector_code="E_AND_P",
        facts={
            "total_assets": 1852.83e9,
            "current_assets": 1231.84e9,
            "non_current_assets": 331.85e9,
            "stores_spares": 24.86e9,
            "inventory": 1.61e9,
            "total_equity": 1519.55e9,
            "turnover_net": 449.19e9,
            "other_operating_income": 54.39e9,
        },
        shares_outstanding=4.3009e9,
        market_price=290.69,
    )
    assert ev_ogdc is not None and ev_ogdc.illiquid_screen_passed is True
    assert 0.34 <= ev_ogdc.illiquid_to_assets_ratio <= 0.36

    # Proxy-only vs verified-screen fail provenance distinction
    prov_proxy = classify_shariah_provenance("DGKC", True, 0.07, True, 0.20, True, 0.0536, False, 0.77, True, True)
    assert prov_proxy["compliance_classification"] == "PROXY_FLAGGED_FOOTNOTE_REQUIRED"
    assert prov_proxy["failed_verified_screens"] == [] and prov_proxy["failed_proxy_screens"] == ["non_compliant_income"]

    prov_ver_fail = classify_shariah_provenance("SNGP", True, 0.12, True, 0.0, True, 0.022, True, 0.237, False, True)
    assert prov_ver_fail["compliance_classification"] == "FAIL_VERIFIED_SCREEN"
    assert prov_ver_fail["failed_verified_screens"] == ["illiquid_assets"]

    # Live DB verify OGDC illiquid PASS & PPL conservative proxy PASS
    db = SessionLocal()
    try:
        ogdc_sh = (
            db.query(ShariahScreening).join(Company).filter(Company.ticker == "OGDC").order_by(ShariahScreening.fiscal_year.desc()).first()
        )
        ppl_sh = (
            db.query(ShariahScreening).join(Company).filter(Company.ticker == "PPL").order_by(ShariahScreening.fiscal_year.desc()).first()
        )
        assert ogdc_sh is not None and ogdc_sh.illiquid_screen_passed is True and ogdc_sh.illiquid_to_assets_ratio > 0.34
        assert ppl_sh is not None and ppl_sh.is_compliant is True and ppl_sh.income_screen_passed is True
    finally:
        db.close()


def test_stage10_psx_live_monitor_parser_circuit_breaker_and_dedup():
    """Stage 10: PSX HTML parser, PUCARS classifier (excluding non-financial board meetings), period extraction, and circuit breakers."""
    from backend.app.services.market_data import (
        _check_psx_circuit_breaker,
        _classify_pucars_announcement,
        _extract_period_end_from_announcement,
        parse_psx_company_page,
    )

    sample_html = """
    <html><body>
      <div class="quote__close">Rs.418.93</div>
      <div class="quote__date">^ As of Fri, Dec 11, 2026 4:43 PM</div>
      <div class="stats_item"><span class="stats_label">Open</span><span class="stats_value">415.00</span></div>
      <div class="stats_item"><span class="stats_label">Volume</span><span class="stats_value">974,968</span></div>
      <div id="announcements"><table>
        <tr><td>Oct 30, 2026</td><td>Transmission of Quarterly Report for the Period Ended September 30, 2026</td><td><a href="/download/document/288146.pdf">View PDF</a></td></tr>
        <tr><td>Dec 11, 2026</td><td>Board Meeting Other Than Financial Results</td><td><a href="/download/document/290920.pdf">View PDF</a></td></tr>
      </table></div>
    </body></html>
    """
    parsed = parse_psx_company_page(sample_html, "LUCK")
    assert parsed["close_price_pkr"] == 418.93
    assert parsed["quote_date"] == "2026-12-11"
    assert parsed["open_price_pkr"] == 415.00
    assert parsed["volume"] == 974968.0
    assert len(parsed["announcements"]) == 2
    assert parsed["announcements"][0]["category"] == "QUARTERLY_REPORT"
    assert parsed["announcements"][0]["doc_id"] == "288146"
    assert parsed["announcements"][1]["category"] == "OTHER"

    assert _classify_pucars_announcement("Board Meeting Other Than Financial Results") == "OTHER"
    assert _extract_period_end_from_announcement("Transmission of Quarterly Report for the Period Ended September 30, 2026") == dt.date(2026, 9, 30)
    assert _extract_period_end_from_announcement("Financial Results for the 1st Quarter Ended 30th September 2026") == dt.date(2026, 9, 30)

    # PSX official circuit breaker guards
    assert _check_psx_circuit_breaker(100.0, 109.5)[0] is True
    assert _check_psx_circuit_breaker(100.0, 125.0)[0] is False
    assert _check_psx_circuit_breaker(15.0, 16.0)[0] is True
    assert _check_psx_circuit_breaker(15.0, 17.5)[0] is False


def test_stage11_pending_filings_parser_and_audited_shariah_disclosures():
    """Stage 11 Regression: '30-Sept-26' header parsing, corrupted embedded-OCR detection, and SECP Fourth Schedule Shariah note governance."""
    from backend.app.services.pdf_extractor import _SHORT_DATE_COL_RE, _is_garbled_text, _map_label
    from backend.app.services.fundamentals import (
        classify_shariah_provenance,
        evaluate_from_facts,
        load_verified_shariah_disclosures,
    )

    # 1. AIRLINK Q1 FY2027 4-letter 'Sept' date header & FCCL/SSGC CF aliases
    m_sept = _SHORT_DATE_COL_RE.match("30-Sept-26")
    assert m_sept is not None and m_sept.group(2) == "26"
    assert _map_label("Net decrease in cash and cash equivalent", "CF") == "net_change_in_cash"
    assert _map_label("Decrase in cash and cash equivalents", "CF") == "net_change_in_cash"

    # 2. Corrupted Adobe embedded-OCR layer detector (SSGC FY2026 CF p.8/p.13)
    bad_ocr = "Cash flows from operating activities " + " word " * 30 + " (81,6t9,299) (103,731,61!L (e3e)"
    assert _is_garbled_text(bad_ocr) is True

    # 3. SECP SRO 1278(I)/2024 Fourth Schedule audited disclosures: ONLY AIRLINK & PSO override; DGKC/HUBC/NML/OGDC preserve conservative flags
    disc = load_verified_shariah_disclosures()
    assert len(disc) == 6
    assert disc[("AIRLINK", 2026)]["verified_for_override"] is True
    assert disc[("PSO", 2026)]["verified_for_override"] is True
    for conserved in ("DGKC", "HUBC", "NML", "OGDC"):
        assert disc[(conserved, 2026)]["verified_for_override"] is False

    # AIRLINK FY2026 Unconsolidated passes via audited Note 25 & Note 46 (23.27% < 37% debt; 0.40% < 5% inc)
    air_eval = evaluate_from_facts(
        ticker="AIRLINK",
        sector_code="TECH_AND_COMM",
        facts={
            "total_assets": 48_126_618_561.0,
            "total_equity": 16_000_000_000.0,
            "current_assets": 30_000_000_000.0,
            "inventory": 6_500_000_000.0,
            "turnover_net": 60_083_493_569.0,
            "other_operating_income": 376_095_421.0,
            "short_term_borrowings": 26_141_043_763.0,
            "long_term_borrowings": 1_253_200_000.0,
            "lease_liabilities": 401_023_737.0,
            "short_term_investments": 2_096_266_281.0,
        },
        shares_outstanding=395_269_200.0,
        market_price=108.98,
        fiscal_year=2026,
        basis="UNCONSOLIDATED",
    )
    assert air_eval is not None and air_eval.is_compliant is True
    assert abs(air_eval.debt_to_assets - 0.2327) < 0.002
    air_prov = classify_shariah_provenance(
        ticker="AIRLINK",
        core_business_compliant=air_eval.core_business_compliant,
        debt_to_assets=air_eval.debt_to_assets,
        debt_screen_passed=air_eval.debt_screen_passed,
        non_compliant_investments_ratio=air_eval.non_compliant_investments_ratio,
        investments_screen_passed=air_eval.investments_screen_passed,
        non_compliant_income_ratio=air_eval.non_compliant_income_ratio,
        income_screen_passed=air_eval.income_screen_passed,
        illiquid_to_assets_ratio=air_eval.illiquid_to_assets_ratio,
        illiquid_screen_passed=air_eval.illiquid_screen_passed,
        price_to_nlaps_passed=air_eval.price_to_nlaps_passed,
        fiscal_year=2026,
    )
    assert air_prov["compliance_classification"] == "VERIFIED_NOTE_PASS"
    assert air_prov["screen_data_basis"]["debt_to_assets"] == "VERIFIED_FOURTH_SCHEDULE_NOTE"

