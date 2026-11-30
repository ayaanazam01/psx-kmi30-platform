"""
Phase 2 (Upgraded): PDF Extraction, Scale Calibration, Invariant Auditing & Persistence Pipeline.

Reads all official PDFs under C:/FYP2/Reports/, deduplicates byte-identical files (SHA-256)
and comparative vs. primary filings, calibrates reporting scales across BS/PL/CF within each
filing + PSX Portal benchmarks, runs sector-aware 3-state financial validation
(VERIFIED / REVIEW_REQUIRED / REJECTED), and persists full provenance including typographic
raw_value_text / proposed_value / correction_reason records.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from backend.app.db.session import SessionLocal
from backend.app.models.audit import DataQualityIssue, IngestionLog
from backend.app.models.company import Company, Sector
from backend.app.models.financial_statement import FinancialLineItem, FinancialStatement
from backend.app.services.ocr.pdf_extractor import (
    ExtractedLineItem,
    ExtractedStatement,
    PDFExtractor,
    classify_statement_validation,
    extract_fy_from_filename,
    scale_to_reported_unit,
    sha256_file,
)

logger = logging.getLogger(__name__)

REPORTS_DIR = Path("C:/FYP2/Reports")
BENCHMARKS_PATH = Path("C:/FYP2/data/raw/metadata/psx_portal_financial_benchmarks.json")
NORMALIZED_DIR = Path("C:/FYP2/data/normalized")
PROCESSED_DIR = Path("C:/FYP2/data/processed")
GOLDEN_DIR = Path("C:/FYP2/data/golden_set")
REPORTS_OUT_DIR = Path("C:/FYP2/reports")

VALID_SCALES = (1.0, 1000.0, 1_000_000.0)
_QUALITY_RANK = {"VERIFIED": 3, "REVIEW_REQUIRED": 2, "REJECTED": 1}


def _load_benchmarks() -> Dict[str, Any]:
    if not BENCHMARKS_PATH.exists():
        return {}
    try:
        payload = json.loads(BENCHMARKS_PATH.read_text(encoding="utf-8"))
        return payload.get("companies", {}) or {}
    except Exception:
        return {}


def _item_map(stmt: ExtractedStatement) -> Dict[str, float]:
    return {li.concept_code: li.reported_value for li in stmt.line_items}


def _calibrate_pdf_statements(
    stmts: List[ExtractedStatement],
    company: Company,
    sector_code: str,
    benchmark: Dict[str, Any],
) -> List[DataQualityIssue]:
    """
    Calibrate reporting scales across PL, BS, and CF inside the same PDF using:
    1) PSX Portal 4-year financial summary benchmarks (when PL aligns cleanly).
    2) Intra-filing coherence (same-PDF/same-basis PL scale, BS Cash vs CF Ending Cash,
       Asset/Revenue ratio bounds, and Market Cap magnitude bounds).
    """
    issues: List[DataQualityIssue] = []
    annual_bench: Dict[str, Dict[str, float]] = benchmark.get("annual_summary", {}) or {}

    calibrated_scale_by_basis_yr: Dict[Tuple[str, int], float] = {}

    # 1) Calibrate PL scale against official PSX Portal benchmarks & Market Cap sanity
    for st in stmts:
        if st.statement_type != "PL":
            continue
        yr_key = str(st.fiscal_year)
        yr_bench = annual_bench.get(yr_key)
        vals = _item_map(st)
        ext_sales = vals.get("turnover_net") or vals.get("total_bank_income")
        ext_pat = vals.get("profit_after_tax")

        if yr_bench:
            bench_sales_pkr = (yr_bench.get("Sales") or yr_bench.get("Mark-up Earned") or yr_bench.get("Revenue"))
            bench_pat_pkr = yr_bench.get("Profit after Taxation")
            bench_sales_abs = bench_sales_pkr * 1000.0 if bench_sales_pkr else None
            bench_pat_abs = bench_pat_pkr * 1000.0 if bench_pat_pkr else None

            best_scale = st.reporting_scale
            best_rel_err = float("inf")
            for cand_scale in VALID_SCALES:
                errs: List[float] = []
                if bench_sales_abs and ext_sales and abs(ext_sales) > 0:
                    errs.append(abs((ext_sales * cand_scale) / bench_sales_abs - 1.0))
                if bench_pat_abs and ext_pat and abs(bench_pat_abs) > 0:
                    errs.append(abs((ext_pat * cand_scale) / bench_pat_abs - 1.0))
                if errs:
                    avg_err = sum(errs) / len(errs)
                    if avg_err < best_rel_err:
                        best_rel_err = avg_err
                        best_scale = cand_scale

            cur_errs: List[float] = []
            if bench_sales_abs and ext_sales and abs(ext_sales) > 0:
                cur_errs.append(abs((ext_sales * st.reporting_scale) / bench_sales_abs - 1.0))
            if bench_pat_abs and ext_pat and abs(bench_pat_abs) > 0:
                cur_errs.append(abs((ext_pat * st.reporting_scale) / bench_pat_abs - 1.0))
            cur_err = (sum(cur_errs) / len(cur_errs)) if cur_errs else 0.0

            if best_scale != st.reporting_scale and cur_err > 5.0 and best_rel_err < 0.65:
                old_scale = st.reporting_scale
                st.reporting_scale = best_scale
                st.reported_unit = scale_to_reported_unit(best_scale)
                issues.append(
                    DataQualityIssue(
                        entity_type="EXTRACTION",
                        entity_id=f"{company.ticker}:{st.fiscal_year}:{st.basis}:PL",
                        issue_type="SCALE_CALIBRATED_VIA_PSX_BENCHMARK",
                        severity="INFO",
                        description=(
                            f"Adjusted PL reporting_scale from {old_scale:g} to {best_scale:g} using PSX Portal "
                            f"benchmark (err reduced {cur_err:.2f} -> {best_rel_err:.3f})."
                        ),
                        source_reference=st.source_file,
                    )
                )
            elif st.basis == "UNCONSOLIDATED" and best_rel_err > 0.20 and bench_pat_abs:
                issues.append(
                    DataQualityIssue(
                        entity_type="EXTRACTION",
                        entity_id=f"{company.ticker}:{st.fiscal_year}:UNCONSOLIDATED:PL",
                        issue_type="PSX_PORTAL_BENCHMARK_DIVERGENCE",
                        severity="WARNING",
                        description=(
                            f"Extracted unconsolidated PAT/Sales diverges from PSX Portal summary by {best_rel_err*100:.1f}% "
                            f"(portal={bench_pat_pkr}k PAT)."
                        ),
                        source_reference=st.source_file,
                    )
                )

        calibrated_scale_by_basis_yr[(st.basis, st.fiscal_year)] = st.reporting_scale

    # Also build same-basis fallback scale across primary/comparative columns in same PDF
    basis_scale_fallback: Dict[str, float] = {}
    for (bas, _), sc in calibrated_scale_by_basis_yr.items():
        basis_scale_fallback.setdefault(bas, sc)

    mcap = company.market_cap_pkr or ((benchmark.get("market_cap_pkr") if benchmark else None))
    pl_rev_pkr: Dict[Tuple[str, int], float] = {}
    bs_by_basis_yr: Dict[Tuple[str, int], ExtractedStatement] = {}
    for st in stmts:
        if st.statement_type == "PL":
            v = _item_map(st)
            rev = v.get("turnover_net") or v.get("total_bank_income") or v.get("profit_after_tax")
            if rev:
                pl_rev_pkr[(st.basis, st.fiscal_year)] = abs(rev) * st.reporting_scale
        elif st.statement_type == "BS":
            bs_by_basis_yr[(st.basis, st.fiscal_year)] = st

    # 2) Calibrate BS first, then CF using both BS Cash and PL Revenue anchors
    for target_type in ("BS", "CF"):
        for st in stmts:
            if st.statement_type != target_type:
                continue
            vals = _item_map(st)
            if target_type == "BS":
                anchor = (
                    abs(vals["total_assets"]) if "total_assets" in vals
                    else abs(vals["total_equity"]) if "total_equity" in vals
                    else abs(vals.get("current_assets") or vals.get("non_current_assets") or 0.0)
                )
            else:
                anchor = (
                    abs(vals["net_cash_cfo"]) if "net_cash_cfo" in vals and vals["net_cash_cfo"] != 0
                    else abs(vals["cash_ending"]) if "cash_ending" in vals and vals["cash_ending"] != 0
                    else abs(vals["cash_beginning"]) if "cash_beginning" in vals and vals["cash_beginning"] != 0
                    else abs(vals.get("depreciation_amortisation") or vals.get("capex") or vals.get("dividends_paid") or 0.0)
                )

            if anchor <= 0:
                continue

            pl_sc = calibrated_scale_by_basis_yr.get((st.basis, st.fiscal_year)) or basis_scale_fallback.get(st.basis)
            cur_abs = anchor * st.reporting_scale
            ref_rev = pl_rev_pkr.get((st.basis, st.fiscal_year))

            needs_check = False
            # Physical cap sanity
            if sector_code != "COMMERCIAL_BANKS" and cur_abs > 10e12:
                needs_check = True
            elif sector_code == "COMMERCIAL_BANKS" and cur_abs > 50e12:
                needs_check = True
            # Intra-PDF scale disagreement against PL (or BS)
            elif pl_sc and pl_sc != st.reporting_scale:
                # Never shrink BS/CF down to a bogus 1.0x PL if pl_sc violates Market Cap magnitude (< 0.5% of MCap)
                mcap_forbids_plsc = bool(
                    mcap and mcap > 0 and ((anchor * pl_sc) / mcap < 0.005) and (cur_abs / mcap >= 0.01)
                )
                if not mcap_forbids_plsc:
                    if ref_rev and ref_rev > 0:
                        ratio_cur = cur_abs / ref_rev
                        ratio_plsc = (anchor * pl_sc) / ref_rev
                        # If same-PDF PL has opposite scale and switching to pl_sc keeps BS assets/rev in realistic band
                        if target_type == "BS" and (ratio_cur < 0.4 or ratio_cur > 40.0) and (0.2 <= ratio_plsc <= 40.0):
                            needs_check = True
                        elif target_type == "CF":
                            needs_check = True
                    elif target_type == "CF":
                        needs_check = True
            elif ref_rev and ref_rev > 0 and (cur_abs / ref_rev > 250.0 or cur_abs / ref_rev < 0.002):
                needs_check = True
            elif mcap and mcap > 0 and (cur_abs / mcap > 300.0 or (target_type == "BS" and cur_abs / mcap < 0.005)):
                needs_check = True

            # Direct BS Cash vs CF Ending Cash cross-check
            if target_type == "CF" and not needs_check:
                bs_st = bs_by_basis_yr.get((st.basis, st.fiscal_year))
                if bs_st:
                    bs_vals = _item_map(bs_st)
                    bs_cash = (bs_vals.get("cash_and_equivalents") or 0.0) + (bs_vals.get("cash_other_banks") or 0.0)
                    cf_cash = vals.get("cash_ending") or vals.get("cash_beginning")
                    if bs_cash > 0 and cf_cash and cf_cash > 0:
                        cash_ratio = (abs(cf_cash) * st.reporting_scale) / (abs(bs_cash) * bs_st.reporting_scale)
                        if cash_ratio > 50.0 or cash_ratio < 0.02:
                            needs_check = True
                            pl_sc = bs_st.reporting_scale

            if needs_check and pl_sc and pl_sc != st.reporting_scale:
                old_sc = st.reporting_scale
                st.reporting_scale = pl_sc
                st.reported_unit = scale_to_reported_unit(pl_sc)
                issues.append(
                    DataQualityIssue(
                        entity_type="EXTRACTION",
                        entity_id=f"{company.ticker}:{st.fiscal_year}:{st.basis}:{st.statement_type}",
                        issue_type="SCALE_ALIGNED_WITH_SAME_PDF",
                        severity="INFO",
                        description=f"Aligned {st.statement_type} scale from {old_sc:g} to {pl_sc:g} matching same-PDF statement & cash/revenue magnitude.",
                        source_reference=st.source_file,
                    )
                )
            elif needs_check and ref_rev and ref_rev > 0:
                best_sc = min(VALID_SCALES, key=lambda sc: abs(((anchor * sc) / ref_rev) - 2.0))
                if best_sc != st.reporting_scale and 0.02 <= (anchor * best_sc) / ref_rev <= 80.0:
                    old_sc = st.reporting_scale
                    st.reporting_scale = best_sc
                    st.reported_unit = scale_to_reported_unit(best_sc)
                    issues.append(
                        DataQualityIssue(
                            entity_type="EXTRACTION",
                            entity_id=f"{company.ticker}:{st.fiscal_year}:{st.basis}:{st.statement_type}",
                            issue_type="SCALE_MAGNITUDE_CORRECTED",
                            severity="INFO",
                            description=f"Corrected {st.statement_type} scale from {old_sc:g} to {best_sc:g} via asset/revenue magnitude.",
                            source_reference=st.source_file,
                        )
                    )

    # 3) Reverse-check PL against BS/CF/MCap when PL has a spurious 1.0 (e.g. '--- Rupees ---' EPS footer)
    dom_bs_cf_scales = [s.reporting_scale for s in stmts if s.statement_type in ("BS", "CF")]
    pdf_dom_sc = max(set(dom_bs_cf_scales), key=dom_bs_cf_scales.count) if dom_bs_cf_scales else None
    for st in stmts:
        if st.statement_type != "PL":
            continue
        bs_st = bs_by_basis_yr.get((st.basis, st.fiscal_year))
        target_sc = bs_st.reporting_scale if bs_st else pdf_dom_sc
        if not target_sc or target_sc == st.reporting_scale:
            continue
        pl_vals = _item_map(st)
        pl_rev = abs(pl_vals.get("turnover_net") or pl_vals.get("total_bank_income") or 0.0)
        if pl_rev <= 0:
            continue

        should_align = False
        reason_str = ""
        if bs_st:
            bs_vals = _item_map(bs_st)
            bs_assets = abs(bs_vals.get("total_assets") or bs_vals.get("total_equity") or 0.0) * bs_st.reporting_scale
            if bs_assets > 0:
                ratio_cur = bs_assets / (pl_rev * st.reporting_scale)
                ratio_bssc = bs_assets / (pl_rev * target_sc)
                if (ratio_cur > 50.0 or ratio_cur < 0.02) and (0.05 <= ratio_bssc <= 50.0):
                    should_align = True
                    reason_str = f"BS asset/revenue ratio ({ratio_cur:.1f} -> {ratio_bssc:.2f})"
        if not should_align and mcap and mcap > 0:
            m_cur = (pl_rev * st.reporting_scale) / mcap
            m_tgt = (pl_rev * target_sc) / mcap
            if m_cur < 0.005 and m_tgt >= 0.01:
                should_align = True
                reason_str = f"MCap/revenue ratio ({m_cur:.4f} -> {m_tgt:.2f})"

        if should_align:
            old_sc = st.reporting_scale
            st.reporting_scale = target_sc
            st.reported_unit = scale_to_reported_unit(target_sc)
            issues.append(
                DataQualityIssue(
                    entity_type="EXTRACTION",
                    entity_id=f"{company.ticker}:{st.fiscal_year}:{st.basis}:PL",
                    issue_type="PL_SCALE_ALIGNED_WITH_BS",
                    severity="INFO",
                    description=f"Aligned PL scale from {old_sc:g} to {target_sc:g} matching same-PDF {reason_str}.",
                    source_reference=st.source_file,
                )
            )

    return issues


def _candidate_rank(st: ExtractedStatement, dominant_scale: Optional[float] = None) -> Tuple[int, int, int, int, int, int, int, int]:
    """Deterministic ranking across duplicate / *_v2 / comparative columns, favoring scale coherence & note refs."""
    q_rank = _QUALITY_RANK.get(st.validation_status, 1)
    scale_coherent = 1 if (dominant_scale is None or abs(st.reporting_scale - dominant_scale) < 1e-3) else 0
    has_note_refs = 1 if any(li.note_ref for li in st.line_items) else 0
    digital = 1 if st.extraction_method != "TESSERACT_OCR_V5" else 0
    primary_col = 1 if not st.is_comparative_column else 0
    non_v2 = 1 if "_v2" not in st.source_file.lower() else 0
    has_key_anchor = sum(
        1 for li in st.line_items
        if li.concept_code in (
            "total_assets", "total_equity", "total_liabilities",
            "turnover_net", "total_bank_income", "profit_after_tax",
            "net_cash_cfo", "cash_ending",
        )
    )
    return (q_rank, scale_coherent, has_note_refs, digital, primary_col, non_v2, has_key_anchor, len(st.line_items))


def _compute_filing_date(period_end_str: str) -> Tuple[dt.date, dt.date]:
    try:
        ped = dt.date.fromisoformat(period_end_str)
    except Exception:
        ped = dt.date(2025, 6, 30)
    fd = ped + dt.timedelta(days=105)
    today = dt.date(2026, 11, 15)
    if fd > today and ped <= today:
        fd = today
    if fd < ped:
        fd = ped
    return ped, fd


def _load_cached_or_extract(
    pdf_path: Path,
    ticker: str,
    fye_hint: int,
    sector_code: str,
    enable_ocr_fallback: bool,
    force_reextract: bool = False,
) -> Tuple[str, List[ExtractedStatement]]:
    """Run fresh Phase 2 extractor (or reuse valid v2 JSON cache if force_reextract=False)."""
    cache_file = Path("C:/FYP2/data/extracted/ocr") / ticker / f"{pdf_path.stem}_extracted.json"
    if not force_reextract and cache_file.exists():
        try:
            payload = json.loads(cache_file.read_text(encoding="utf-8"))
            if "reported_unit" in (payload.get("statements") or [{}])[0]:
                sha = payload["sha256"]
                src_name = payload.get("file_name", pdf_path.name)
                reconstructed: List[ExtractedStatement] = []
                for s in payload.get("statements", []):
                    fy = int(s["fiscal_year"])
                    st_type = str(s["statement_type"])
                    items = [
                        ExtractedLineItem(
                            concept_code=li["concept_code"],
                            raw_label=li["raw_label"],
                            reported_value=float(li["reported_value"]),
                            page_number=int(li["page_number"]),
                            statement_type=st_type,
                            fiscal_year=fy,
                            note_ref=li.get("note_ref"),
                            is_comparative=bool(li.get("is_comparative", False)),
                            bbox=li.get("bbox"),
                            raw_value_text=li.get("raw_value_text"),
                            proposed_value=li.get("proposed_value"),
                            correction_reason=li.get("correction_reason"),
                            verification_evidence=li.get("verification_evidence"),
                        )
                        for li in s.get("line_items", [])
                    ]
                    reconstructed.append(
                        ExtractedStatement(
                            ticker=ticker,
                            fiscal_year=fy,
                            period_end_date=s["period_end_date"],
                            period_type="FY",
                            basis=s["basis"],
                            statement_type=st_type,
                            currency="PKR",
                            reporting_scale=float(s["reporting_scale"]),
                            reported_unit=s.get("reported_unit", scale_to_reported_unit(float(s["reporting_scale"]))),
                            source_file=src_name,
                            source_sha256=sha,
                            source_fiscal_year=s.get("source_fiscal_year"),
                            extraction_method=s.get("extraction_method", "PYMUPDF_COORDS"),
                            is_comparative_column=bool(s.get("is_comparative_column", False)),
                            line_items=items,
                            validation_errors=list(s.get("validation_errors", [])),
                            validation_status=s.get("validation_status", "REVIEW_REQUIRED"),
                            confidence_score=float(s.get("confidence_score", 0.9)),
                            audit_notes=s.get("audit_notes"),
                            page_numbers=list(s.get("page_numbers", [])),
                        )
                    )
                return sha, reconstructed
        except Exception as exc:
            logger.warning("Cached JSON invalid for %s (%s); re-extracting PDF.", pdf_path.name, exc)

    extractor = PDFExtractor(str(pdf_path), ticker=ticker, fye_month_hint=fye_hint, sector_code=sector_code)
    return extractor.sha256, extractor.extract(enable_ocr_fallback=enable_ocr_fallback)


def _persist_statement_row(
    db: Session,
    company_id: int,
    st: ExtractedStatement,
    ped: dt.date,
    fd: dt.date,
    restated: bool,
    extra_note: Optional[str],
) -> int:
    """Persist one FinancialStatement + its FinancialLineItems and return line item count."""
    v_status = st.validation_status
    fs_row = FinancialStatement(
        company_id=company_id,
        fiscal_year=st.fiscal_year,
        period_type=st.period_type,
        period_end_date=ped,
        filing_date=fd,
        statement_type=st.statement_type,
        basis=st.basis,
        currency=st.currency,
        reporting_scale=st.reporting_scale,
        reported_unit=st.reported_unit,
        source_doc_sha256=st.source_sha256,
        source_file_name=st.source_file,
        source_fiscal_year=st.source_fiscal_year,
        extraction_method=st.extraction_method,
        confidence_score=st.confidence_score,
        validation_status=v_status,
        manual_verification_status="UNREVIEWED",
        validation_notes="; ".join(st.validation_errors) if st.validation_errors else None,
        audit_notes=extra_note,
        is_restated=restated,
    )
    db.add(fs_row)
    db.flush()

    count = 0
    for li in st.line_items:
        item_scale = 1.0 if li.concept_code in ("eps_basic", "eps_diluted", "dps") else st.reporting_scale
        norm_val = li.reported_value * item_scale
        db.add(
            FinancialLineItem(
                statement_id=fs_row.id,
                concept_code=li.concept_code,
                raw_label=li.raw_label[:255],
                raw_value_text=li.raw_value_text[:100] if li.raw_value_text else None,
                reported_value=li.reported_value,
                proposed_value=li.proposed_value,
                correction_reason=li.correction_reason,
                verification_evidence=li.verification_evidence,
                normalized_value_pkr=norm_val,
                page_number=li.page_number,
                note_ref=li.note_ref[:50] if li.note_ref else None,
                is_comparative=li.is_comparative,
                verification_status=v_status,
                bbox_json=json.dumps(li.bbox) if li.bbox else None,
            )
        )
        count += 1
    return count


def run_ingestion_pipeline(
    tickers: Optional[List[str]] = None,
    enable_ocr_fallback: bool = True,
    force_reextract: bool = False,
    preserve_verified: bool = True,
    repair_scale_clashes: bool = False,
) -> Dict[str, Any]:
    """Execute complete Phase 2/3 extraction, calibration, deduplication, and immutability-safe persistence."""
    NORMALIZED_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_OUT_DIR.mkdir(parents=True, exist_ok=True)

    benchmarks = _load_benchmarks()
    db: Session = SessionLocal()

    try:
        q = db.query(Company, Sector).join(Sector, Company.sector_id == Sector.id)
        if tickers:
            q = q.filter(Company.ticker.in_([t.upper() for t in tickers]))
        company_rows = q.order_by(Company.ticker).all()

        incremental_mode = bool(tickers and preserve_verified)
        if not tickers:
            db.query(FinancialLineItem).delete()
            db.query(FinancialStatement).delete()
            db.query(DataQualityIssue).delete()
            db.query(IngestionLog).delete()
            db.commit()
        elif not preserve_verified:
            cids = [c.id for c, _ in company_rows]
            st_ids = [s.id for s in db.query(FinancialStatement.id).filter(FinancialStatement.company_id.in_(cids)).all()]
            if st_ids:
                db.query(FinancialLineItem).filter(FinancialLineItem.statement_id.in_(st_ids)).delete(synchronize_session=False)
                db.query(FinancialStatement).filter(FinancialStatement.id.in_(st_ids)).delete(synchronize_session=False)
            db.commit()

        summary_rows: List[Dict[str, Any]] = []
        golden_candidates: List[Dict[str, Any]] = []
        total_pdfs_processed = 0
        total_stmts_persisted = 0
        total_line_items_persisted = 0
        status_totals = {"VERIFIED": 0, "REVIEW_REQUIRED": 0, "REJECTED": 0}
        preserved_verified_count = 0
        upgraded_count = 0
        inserted_count = 0

        for company, sector in company_rows:
            ticker = company.ticker
            fye_hint = company.fiscal_year_end_month or 6
            pdf_dirs = list(REPORTS_DIR.glob(f"{ticker} - *"))
            pdf_files = sorted(pdf_dirs[0].glob("*.pdf")) if pdf_dirs else []
            bench = benchmarks.get(ticker, {})

            # Load existing DB statements for incremental immutability check
            existing_by_key: Dict[Tuple[int, str, str], FinancialStatement] = {}
            existing_item_counts: Dict[int, int] = {}
            if incremental_mode:
                ex_rows = db.query(FinancialStatement).filter(FinancialStatement.company_id == company.id).all()
                for ex in ex_rows:
                    existing_by_key[(ex.fiscal_year, ex.basis, ex.statement_type)] = ex
                    existing_item_counts[ex.id] = (
                        db.query(FinancialLineItem).filter(FinancialLineItem.statement_id == ex.id).count()
                    )

            # Dedup candidates by (fiscal_year, basis, statement_type) -> list of (ExtractedStatement, dominant_pdf_scale)
            candidates_by_key: Dict[Tuple[int, str, str], List[Tuple[ExtractedStatement, Optional[float]]]] = {}
            ticker_issues: List[DataQualityIssue] = []
            seen_sha256: Dict[str, str] = {}

            # Sort newest FY first, non-_v2 preferred before _v2
            ordered_pdfs = sorted(
                pdf_files,
                key=lambda p: (-(extract_fy_from_filename(p.name) or 0), 1 if "_v2" in p.stem.lower() else 0, p.name),
            )

            for pdf_path in ordered_pdfs:
                total_pdfs_processed += 1
                try:
                    f_sha = sha256_file(str(pdf_path))
                    if f_sha in seen_sha256:
                        db.add(
                            IngestionLog(
                                source_file_name=pdf_path.name,
                                source_sha256=f_sha,
                                stage="PDF_DEDUP",
                                status="SKIPPED",
                                details=f"Byte-identical duplicate of {seen_sha256[f_sha]} (SHA-256 match).",
                            )
                        )
                        continue
                    seen_sha256[f_sha] = pdf_path.name

                    file_sha256, stmts = _load_cached_or_extract(
                        pdf_path=pdf_path,
                        ticker=ticker,
                        fye_hint=fye_hint,
                        sector_code=sector.code,
                        enable_ocr_fallback=enable_ocr_fallback,
                        force_reextract=force_reextract,
                    )

                    cal_issues = _calibrate_pdf_statements(stmts, company, sector.code, bench)
                    ticker_issues.extend(cal_issues)

                    if not stmts:
                        db.add(
                            IngestionLog(
                                source_file_name=pdf_path.name,
                                source_sha256=file_sha256,
                                stage="OCR_EXTRACT",
                                status="QUARANTINE",
                                details="No primary statements matched digital, structural, or Tesseract OCR rules.",
                            )
                        )
                        ticker_issues.append(
                            DataQualityIssue(
                                entity_type="EXTRACTION",
                                entity_id=f"{ticker}:{pdf_path.name}",
                                issue_type="NO_STATEMENTS_EXTRACTED",
                                severity="WARNING",
                                description=f"No primary statements extracted from {pdf_path.name}.",
                                source_reference=pdf_path.name,
                            )
                        )
                    else:
                        method_used = "TESSERACT_OCR_V5" if any(s.extraction_method == "TESSERACT_OCR_V5" for s in stmts) else "PYMUPDF_COORDS"
                        db.add(
                            IngestionLog(
                                source_file_name=pdf_path.name,
                                source_sha256=file_sha256,
                                stage="PDF_PARSE" if method_used == "PYMUPDF_COORDS" else "OCR",
                                status="SUCCESS",
                                details=f"Extracted {len(stmts)} statement columns via {method_used}.",
                            )
                        )

                    # Dominant BS/CF scale per basis in this PDF (enforces intra-filing scale coherence on PL)
                    dominant_scale_by_basis: Dict[str, float] = {}
                    scale_votes: Dict[str, Dict[float, int]] = {}
                    for st in stmts:
                        if st.statement_type in ("BS", "CF"):
                            bv = scale_votes.setdefault(st.basis, {})
                            bv[st.reporting_scale] = bv.get(st.reporting_scale, 0) + 1
                    for bas, votes in scale_votes.items():
                        dominant_scale_by_basis[bas] = max(votes.items(), key=lambda kv: kv[1])[0]

                    # Precompute BS cash in PKR per (basis, fy) inside this PDF for strict CF cross-check
                    pdf_bs_cash: Dict[Tuple[str, int], float] = {}
                    for st in stmts:
                        if st.statement_type == "BS":
                            vm = _item_map(st)
                            c_val = (
                                (vm.get("cash_and_equivalents") or 0.0)
                                + (vm.get("cash_other_banks") or 0.0)
                                + (vm.get("short_term_investments") or 0.0)
                            )
                            if c_val > 0:
                                pdf_bs_cash[(st.basis, st.fiscal_year)] = c_val * st.reporting_scale

                    for st in stmts:
                        if not (2017 <= st.fiscal_year <= 2027):
                            continue
                        has_unproven = any(
                            li.proposed_value is not None and not (li.verification_evidence and "Verified" in li.verification_evidence)
                            for li in st.line_items
                        )
                        bs_c = pdf_bs_cash.get((st.basis, st.fiscal_year)) if st.statement_type == "CF" else None
                        v_status, v_errs, conf = classify_statement_validation(
                            stmt_type=st.statement_type,
                            items=st.line_items,
                            sector_code=sector.code,
                            bs_cash_pkr=bs_c,
                            reporting_scale=st.reporting_scale,
                            has_unproven_repair=has_unproven,
                        )
                        st.validation_status = v_status
                        st.validation_errors = v_errs
                        st.confidence_score = conf
                        dom_sc = dominant_scale_by_basis.get(st.basis)
                        candidates_by_key.setdefault((st.fiscal_year, st.basis, st.statement_type), []).append((st, dom_sc))

                except Exception as exc:
                    db.add(
                        IngestionLog(
                            source_file_name=pdf_path.name,
                            source_sha256="ERROR",
                            stage="PDF_PARSE",
                            status="FAILURE",
                            details=str(exc)[:400],
                        )
                    )
                    ticker_issues.append(
                        DataQualityIssue(
                            entity_type="EXTRACTION",
                            entity_id=f"{ticker}:{pdf_path.name}",
                            issue_type="PDF_EXTRACTION_EXCEPTION",
                            severity="CRITICAL",
                            description=f"Extraction failed for {pdf_path.name}: {exc}",
                            source_reference=pdf_path.name,
                        )
                    )

            # Resolve best statement per key & detect restatements in comparative columns
            best_by_key: Dict[Tuple[int, str, str], Tuple[ExtractedStatement, bool, Optional[str]]] = {}
            for key, cand_pairs in sorted(candidates_by_key.items()):
                best, _ = max(cand_pairs, key=lambda pair: _candidate_rank(pair[0], dominant_scale=pair[1]))
                cand_list = [pair[0] for pair in cand_pairs]
                restated = False
                rest_note = best.audit_notes
                prim = next((c for c in cand_list if not c.is_comparative_column and c.source_fiscal_year == key[0]), None)
                comp_next = next((c for c in cand_list if c.is_comparative_column and c.source_fiscal_year == key[0] + 1), None)
                if prim and comp_next:
                    pm, cm = _item_map(prim), _item_map(comp_next)
                    for anchor_k in ("total_assets", "profit_after_tax", "net_cash_cfo"):
                        pv = (pm.get(anchor_k) or 0.0) * prim.reporting_scale
                        cv = (cm.get(anchor_k) or 0.0) * comp_next.reporting_scale
                        if abs(pv) > 0 and abs(cv) > 0 and abs(cv - pv) / abs(pv) > 0.005:
                            restated = True
                            msg = f"Comparative FY{key[0]+1} ({comp_next.source_file}) differs on {anchor_k}: {pv:,.0f} -> {cv:,.0f}"
                            rest_note = f"{rest_note}; {msg}" if rest_note else msg
                            break
                best_by_key[key] = (best, restated, rest_note)

            # Determine reference BS/CF scale per (fy, basis) for scale-clash check
            ref_scale_by_yr_basis: Dict[Tuple[int, str], float] = {}
            for key, (st_obj, _, _) in best_by_key.items():
                if key[2] in ("BS", "CF"):
                    ref_scale_by_yr_basis.setdefault((key[0], key[1]), st_obj.reporting_scale)
            for key, ex_obj in existing_by_key.items():
                if key[2] in ("BS", "CF") and (key[0], key[1]) not in ref_scale_by_yr_basis:
                    ref_scale_by_yr_basis[(key[0], key[1])] = ex_obj.reporting_scale

            norm_records: List[Dict[str, Any]] = []
            company_years_covered: set[int] = set()
            comp_counts = {"VERIFIED": 0, "REVIEW_REQUIRED": 0, "REJECTED": 0}

            for key in sorted(best_by_key.keys()):
                st, restated, extra_note = best_by_key[key]
                if not st.line_items:
                    continue
                ped, fd = _compute_filing_date(st.period_end_date)

                if incremental_mode and key in existing_by_key:
                    ex = existing_by_key[key]
                    ref_sc = ref_scale_by_yr_basis.get((key[0], key[1]))
                    if ex.validation_status == "VERIFIED":
                        is_scale_clash = (
                            repair_scale_clashes
                            and ref_sc is not None
                            and abs(ex.reporting_scale - ref_sc) > 1e-3
                            and abs(st.reporting_scale - ref_sc) < 1e-3
                            and st.validation_status == "VERIFIED"
                        )
                        if not is_scale_clash:
                            preserved_verified_count += 1
                            continue
                        repair_msg = f"SCALE_CLASH_REPAIRED: {ex.reporting_scale:g} -> {st.reporting_scale:g} (aligned to {ref_sc:g})"
                        extra_note = f"{extra_note}; {repair_msg}" if extra_note else repair_msg
                        ticker_issues.append(
                            DataQualityIssue(
                                entity_type="EXTRACTION",
                                entity_id=f"{ticker}:{key[0]}:{key[1]}:{key[2]}",
                                issue_type="SCALE_CLASH_REPAIRED",
                                severity="INFO",
                                description=repair_msg,
                                source_reference=st.source_file,
                            )
                        )
                        db.query(FinancialLineItem).filter(FinancialLineItem.statement_id == ex.id).delete(synchronize_session=False)
                        db.delete(ex)
                        db.flush()
                        upgraded_count += 1
                    else:
                        new_q = _QUALITY_RANK.get(st.validation_status, 1)
                        old_q = _QUALITY_RANK.get(ex.validation_status, 1)
                        old_items_n = existing_item_counts.get(ex.id, 0)
                        if (new_q > old_q) or (new_q == old_q and len(st.line_items) > old_items_n):
                            db.query(FinancialLineItem).filter(FinancialLineItem.statement_id == ex.id).delete(synchronize_session=False)
                            db.delete(ex)
                            db.flush()
                            upgraded_count += 1
                        else:
                            continue
                else:
                    inserted_count += 1

                if st.validation_status != "VERIFIED" and st.validation_errors:
                    ticker_issues.append(
                        DataQualityIssue(
                            entity_type="INVARIANT",
                            entity_id=f"{ticker}:{st.fiscal_year}:{st.basis}:{st.statement_type}",
                            issue_type="STATEMENT_VALIDATION_" + st.validation_status,
                            severity="CRITICAL" if st.validation_status == "REJECTED" else "WARNING",
                            description="; ".join(st.validation_errors),
                            source_reference=st.source_file,
                        )
                    )

                added_items = _persist_statement_row(db, company.id, st, ped, fd, restated, extra_note)
                total_stmts_persisted += 1
                total_line_items_persisted += added_items

            for iss in ticker_issues:
                db.add(iss)
            db.commit()

            # Build normalized JSON & company counts from the authoritative final DB state
            final_stmts = (
                db.query(FinancialStatement)
                .filter(FinancialStatement.company_id == company.id)
                .order_by(FinancialStatement.fiscal_year, FinancialStatement.basis, FinancialStatement.statement_type)
                .all()
            )
            for fs_row in final_stmts:
                v_status = fs_row.validation_status or "REVIEW_REQUIRED"
                comp_counts[v_status] = comp_counts.get(v_status, 0) + 1
                status_totals[v_status] = status_totals.get(v_status, 0) + 1
                company_years_covered.add(fs_row.fiscal_year)

                db_items = (
                    db.query(FinancialLineItem)
                    .filter(FinancialLineItem.statement_id == fs_row.id)
                    .order_by(FinancialLineItem.id)
                    .all()
                )
                norm_items: List[Dict[str, Any]] = []
                for li in db_items:
                    norm_items.append(
                        {
                            "concept_code": li.concept_code,
                            "raw_label": li.raw_label,
                            "raw_value_text": li.raw_value_text,
                            "reported_value": li.reported_value,
                            "proposed_value": li.proposed_value,
                            "correction_reason": li.correction_reason,
                            "verification_evidence": li.verification_evidence,
                            "normalized_value_pkr": li.normalized_value_pkr,
                            "page_number": li.page_number,
                            "note_ref": li.note_ref,
                            "is_comparative": li.is_comparative,
                        }
                    )
                    if (
                        not tickers
                        and not li.is_comparative
                        and li.concept_code in (
                            "turnover_net", "gross_profit", "operating_profit_ebit",
                            "profit_before_levy_and_tax", "levy_final_tax", "profit_before_tax",
                            "income_tax", "profit_after_tax", "eps_basic", "total_assets",
                            "total_equity", "total_liabilities", "current_assets",
                            "current_liabilities", "net_cash_cfo", "capex", "cash_ending",
                        )
                        and len(golden_candidates) < 500
                    ):
                        yr_b = (bench.get("annual_summary") or {}).get(str(fs_row.fiscal_year), {})
                        bench_val = None
                        if li.concept_code == "turnover_net" and yr_b.get("Sales") is not None:
                            bench_val = yr_b["Sales"] * 1000.0
                        elif li.concept_code == "profit_after_tax" and yr_b.get("Profit after Taxation") is not None:
                            bench_val = yr_b["Profit after Taxation"] * 1000.0
                        elif li.concept_code == "eps_basic" and yr_b.get("EPS") is not None:
                            bench_val = yr_b["EPS"]

                        item_scale = 1.0 if li.concept_code in ("eps_basic", "eps_diluted", "dps") else fs_row.reporting_scale
                        golden_candidates.append(
                            {
                                "ticker": ticker,
                                "fiscal_year": fs_row.fiscal_year,
                                "basis": fs_row.basis,
                                "statement_type": fs_row.statement_type,
                                "concept_code": li.concept_code,
                                "raw_label": li.raw_label,
                                "raw_value_text": li.raw_value_text,
                                "reported_value": li.reported_value,
                                "proposed_value": li.proposed_value,
                                "reporting_scale": item_scale,
                                "normalized_value_pkr": li.normalized_value_pkr,
                                "psx_portal_benchmark_pkr": bench_val,
                                "page_number": li.page_number,
                                "source_file": fs_row.source_file_name,
                                "source_sha256": fs_row.source_doc_sha256,
                                "extraction_method": fs_row.extraction_method,
                                "validation_status": v_status,
                                "verification_status": "UNVERIFIED_AUTOMATED_CANDIDATE",
                            }
                        )

                norm_records.append(
                    {
                        "fiscal_year": fs_row.fiscal_year,
                        "source_fiscal_year": fs_row.source_fiscal_year,
                        "period_end_date": fs_row.period_end_date.isoformat() if fs_row.period_end_date else None,
                        "filing_date": fs_row.filing_date.isoformat() if fs_row.filing_date else None,
                        "basis": fs_row.basis,
                        "statement_type": fs_row.statement_type,
                        "reporting_scale": fs_row.reporting_scale,
                        "reported_unit": fs_row.reported_unit,
                        "source_file": fs_row.source_file_name,
                        "source_sha256": fs_row.source_doc_sha256,
                        "extraction_method": fs_row.extraction_method,
                        "confidence_score": fs_row.confidence_score,
                        "validation_status": v_status,
                        "validation_errors": fs_row.validation_notes.split("; ") if fs_row.validation_notes else [],
                        "audit_notes": fs_row.audit_notes,
                        "is_restated": fs_row.is_restated,
                        "line_items": norm_items,
                    }
                )

            (NORMALIZED_DIR / f"{ticker}_financials.json").write_text(
                json.dumps(
                    {
                        "ticker": ticker,
                        "company_name": company.name,
                        "sector_code": sector.code,
                        "years_covered": sorted(company_years_covered),
                        "statements_count": len(norm_records),
                        "statements": norm_records,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

            row_summary = {
                "ticker": ticker,
                "sector": sector.code,
                "pdfs_scanned": len(pdf_files),
                "statements_persisted": len(norm_records),
                "years_covered": sorted(company_years_covered),
                "verified": comp_counts["VERIFIED"],
                "review_required": comp_counts["REVIEW_REQUIRED"],
                "rejected": comp_counts["REJECTED"],
                "issues_logged": len(ticker_issues),
            }
            summary_rows.append(row_summary)
            print(
                f"[{ticker:8s}] pdfs={len(pdf_files)} stmts={len(norm_records):2d} "
                f"VERIFIED={comp_counts['VERIFIED']:2d} REVIEW={comp_counts['REVIEW_REQUIRED']:2d} "
                f"REJECT={comp_counts['REJECTED']:2d}",
                flush=True,
            )

        summary_payload = {
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "companies_processed": len(summary_rows),
            "pdfs_processed": total_pdfs_processed,
            "statements_persisted": total_stmts_persisted,
            "line_items_persisted": total_line_items_persisted,
            "preserved_verified_count": preserved_verified_count,
            "upgraded_count": upgraded_count,
            "inserted_count": inserted_count,
            "verified": status_totals["VERIFIED"],
            "review_required": status_totals["REVIEW_REQUIRED"],
            "rejected": status_totals["REJECTED"],
            "companies": summary_rows,
        }

        if not tickers:
            golden_json = {
                "status": "UNVERIFIED_AUTOMATED_CANDIDATE",
                "note": (
                    "Extracted automatically from primary PSX financial statements and cross-checked with Phase 2 "
                    "accounting & cross-statement invariants. Independent manual spot-verification is required for "
                    "final golden certification."
                ),
                "generated_at_utc": summary_payload["generated_at_utc"],
                "record_count": len(golden_candidates),
                "records": golden_candidates,
            }
            (GOLDEN_DIR / "ocr_golden_set.json").write_text(json.dumps(golden_json, indent=2), encoding="utf-8")

            if golden_candidates:
                with (GOLDEN_DIR / "ocr_golden_set.csv").open("w", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=list(golden_candidates[0].keys()))
                    writer.writeheader()
                    writer.writerows(golden_candidates)

            (PROCESSED_DIR / "ingestion_summary.json").write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

            lines = [
                "# PSX KMI-30 Phase 2 Extraction & Validation Report",
                "",
                f"- **Generated (UTC)**: `{summary_payload['generated_at_utc']}`",
                f"- **Companies Processed**: {len(summary_rows)}",
                f"- **Official PDFs Scanned**: {total_pdfs_processed}",
                f"- **Canonical Statements Persisted**: {total_stmts_persisted}",
                f"- **Normalized Line Items Persisted**: {total_line_items_persisted}",
                f"- **VERIFIED Statements**: {status_totals['VERIFIED']}",
                f"- **REVIEW_REQUIRED Statements**: {status_totals['REVIEW_REQUIRED']}",
                f"- **REJECTED Statements**: {status_totals['REJECTED']}",
                "",
                "## Coverage by Company",
                "",
                "| Ticker | Sector | PDFs | Statements | Fiscal Years Covered | VERIFIED | REVIEW_REQUIRED | REJECTED |",
                "|---|---|---:|---:|---|---:|---:|---:|",
            ]
            for r in summary_rows:
                yrs = ", ".join(str(y) for y in r["years_covered"]) or "None"
                lines.append(
                    f"| {r['ticker']} | {r['sector']} | {r['pdfs_scanned']} | {r['statements_persisted']} | {yrs} | {r['verified']} | {r['review_required']} | {r['rejected']} |"
                )
            (REPORTS_OUT_DIR / "extraction_validation_report.md").write_text("\n".join(lines), encoding="utf-8")

        return summary_payload
    finally:
        db.close()


if __name__ == "__main__":
    result = run_ingestion_pipeline(enable_ocr_fallback=True, force_reextract=True)
    print(
        f"\nINGESTION COMPLETE: stmts={result['statements_persisted']} "
        f"items={result['line_items_persisted']} VERIFIED={result['verified']} "
        f"REVIEW={result['review_required']} REJECTED={result['rejected']}"
    )
