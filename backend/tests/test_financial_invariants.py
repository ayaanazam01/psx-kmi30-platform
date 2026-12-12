"""Tests for Phase 2 financial parsing, scale detection, typographic repair proofs, and sector-aware invariants."""

from backend.app.services.ocr.pdf_extractor import (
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
from backend.app.services.ocr.ingestion_pipeline import _candidate_rank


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
