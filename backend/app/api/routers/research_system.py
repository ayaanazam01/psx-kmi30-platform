"""Consolidated API Routers: ML Experiments, Data Quality & Report Downloads."""

from __future__ import annotations

from collections import Counter
import csv
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from backend.app.api.routers.market_universe import get_universe
from backend.app.db.session import get_db
from backend.app.models import (
    Company,
    DataQualityIssue,
    FinancialLineItem,
    FinancialStatement,
    IngestionLog,
    MLExperimentRun,
)
from backend.app.services.sectors.research_engine import synthesize_company_research






ML_RESULTS_PATH = Path(__file__).resolve().parents[4] / "data/processed/ml_experiment_results.json"

ml_router = APIRouter(prefix="/api/v1/ml", tags=["ml_research"])


@ml_router.get("/experiments")
def get_ml_experiments(db: Session = Depends(get_db)) -> Dict[str, Any]:
    runs = db.query(MLExperimentRun).order_by(MLExperimentRun.id.asc()).all()
    if runs:
        baselines = json.loads(runs[0].baselines_json) if runs[0].baselines_json else {}
        return {
            "count": len(runs),
            "any_model_beats_baseline": any(r.beats_baseline for r in runs),
            "all_null_results": all(r.null_result for r in runs),
            "baselines": baselines,
            "experiments": [
                {
                    "run_id": r.run_id,
                    "model_name": r.model_name,
                    "target_name": r.target_name,
                    "validation_scheme": r.validation_scheme,
                    "embargo_days": r.embargo_days,
                    "n_samples": r.n_samples,
                    "n_folds": r.n_folds,
                    "mean_spearman_ic": r.mean_spearman_ic,
                    "ic_ir": r.ic_ir,
                    "oos_rmse": r.oos_rmse,
                    "oos_sharpe_net": r.oos_sharpe_net,
                    "beats_baseline": r.beats_baseline,
                    "null_result": r.null_result,
                    "fold_metrics": json.loads(r.fold_metrics_json) if r.fold_metrics_json else [],
                    "feature_importance": json.loads(r.feature_importance_json) if r.feature_importance_json else {},
                    "predictions": json.loads(r.predictions_json) if r.predictions_json else [],
                    "limitations_summary": r.limitations_summary,
                }
                for r in runs
            ],
        }

    if ML_RESULTS_PATH.exists():
        try:
            return json.loads(ML_RESULTS_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"count": 0, "experiments": [], "all_null_results": True}

# --- Data Quality ---





quality_router = APIRouter(prefix="/api/v1/quality", tags=["data_quality"])

_ROOT_DIR = Path(__file__).resolve().parents[4]
INGESTION_SUMMARY_PATH = _ROOT_DIR / "data/processed/ingestion_summary.json"
GOLDEN_SET_PATH = _ROOT_DIR / "data/golden_set/ocr_golden_set.json"


@quality_router.get("")
def get_data_quality_report(
    severity: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    q_issues = db.query(DataQualityIssue).order_by(DataQualityIssue.id.desc())
    if severity:
        q_issues = q_issues.filter(DataQualityIssue.severity == severity.upper())
    issues = q_issues.limit(300).all()

    logs = db.query(IngestionLog).order_by(IngestionLog.id.desc()).all()
    log_status_counts = Counter(l.status for l in logs)
    log_stage_counts = Counter(l.stage for l in logs)

    stmts = db.query(FinancialStatement).all()
    stmt_status = Counter(s.validation_status for s in stmts)
    stmt_method = Counter(s.extraction_method for s in stmts)
    line_items_count = db.query(FinancialLineItem).count()

    ingestion_summary = {}
    if INGESTION_SUMMARY_PATH.exists():
        try:
            ingestion_summary = json.loads(INGESTION_SUMMARY_PATH.read_text(encoding="utf-8"))
        except Exception:
            ingestion_summary = {}

    golden_meta = {"status": "UNVERIFIED_AUTOMATED_CANDIDATE", "record_count": 0, "sample_records": []}
    if GOLDEN_SET_PATH.exists():
        try:
            g = json.loads(GOLDEN_SET_PATH.read_text(encoding="utf-8"))
            golden_meta = {
                "status": g.get("status"),
                "note": g.get("note"),
                "record_count": g.get("record_count", 0),
                "sample_records": (g.get("records") or [])[:25],
            }
        except Exception:
            pass

    return {
        "statements_total": len(stmts),
        "line_items_total": line_items_count,
        "validation_status_counts": dict(stmt_status),
        "extraction_method_counts": dict(stmt_method),
        "ingestion_logs_total": len(logs),
        "ingestion_status_counts": dict(log_status_counts),
        "ingestion_stage_counts": dict(log_stage_counts),
        "issues_total": len(issues),
        "issues": [
            {
                "id": i.id,
                "entity_type": i.entity_type,
                "entity_id": i.entity_id,
                "issue_type": i.issue_type,
                "severity": i.severity,
                "description": i.description,
                "source_reference": i.source_reference,
                "is_resolved": i.is_resolved,
            }
            for i in issues
        ],
        "company_coverage": ingestion_summary.get("companies", []),
        "golden_set": golden_meta,
    }

# --- Reports ---





reports_router = APIRouter(prefix="/api/v1/reports", tags=["reports"])


@reports_router.get("/kmi30-summary/download")
def download_kmi30_summary(
    format: str = Query("csv", pattern="^(csv|md)$"),
    db: Session = Depends(get_db),
) -> Response:
    univ = get_universe(db)["constituents"]
    if format == "csv":
        buf = io.StringIO()
        fieldnames = [
            "kmi30_rank", "ticker", "name", "sector_name", "latest_price_pkr",
            "market_cap_pkr", "index_weight_pct", "psx_pe_ttm",
            "base_intrinsic_value_pkr", "margin_of_safety", "implied_upside",
            "classification", "composite_score", "shariah_compliant", "years_covered",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for row in sorted(univ, key=lambda x: x.get("kmi30_rank") or 999):
            writer.writerow({k: row.get(k) for k in fieldnames})
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="KMI30_Valuation_Screener_Report.csv"'},
        )

    lines = [
        "# PSX KMI-30 Universe Valuation & Quantitative Screener Report",
        "",
        "| Rank | Ticker | Sector | Price (PKR) | Base Fair Value (PKR) | MoS | Classification | Quant Score | Shariah |",
        "|---:|---|---|---:|---:|---:|---|---:|---|",
    ]
    for r in sorted(univ, key=lambda x: x.get("kmi30_rank") or 999):
        mos_s = f"{r['margin_of_safety']*100:.1f}%" if r.get("margin_of_safety") is not None else "N/A"
        lines.append(
            f"| {r.get('kmi30_rank') or '-'} | {r['ticker']} | {r['sector_name']} | "
            f"{r.get('latest_price_pkr') or 'N/A'} | {r.get('base_intrinsic_value_pkr') or 'N/A'} | "
            f"{mos_s} | {r['classification']} | {r.get('composite_score') or 'N/A'} | "
            f"{'PASS' if r.get('shariah_compliant') else ('FLAG' if r.get('shariah_compliant') is False else 'N/A')} |"
        )
    return Response(
        content="\n".join(lines),
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="KMI30_Valuation_Screener_Report.md"'},
    )


@reports_router.get("/{ticker}/download")
def download_company_report(
    ticker: str,
    format: str = Query("html", pattern="^(html|md|csv)$"),
    db: Session = Depends(get_db),
) -> Response:
    t = ticker.upper().strip()
    comp = db.query(Company).filter(Company.ticker == t).first()
    if not comp:
        raise HTTPException(status_code=404, detail=f"Company '{t}' not found")

    if format == "csv":
        stmts = (
            db.query(FinancialStatement)
            .filter(FinancialStatement.company_id == comp.id)
            .order_by(FinancialStatement.fiscal_year.desc(), FinancialStatement.statement_type)
            .all()
        )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "ticker", "fiscal_year", "basis", "statement_type", "period_end_date",
            "filing_date", "concept_code", "raw_label", "reported_value",
            "reporting_scale", "normalized_value_pkr", "page_number", "source_file_name",
        ])
        for st in stmts:
            items = db.query(FinancialLineItem).filter(FinancialLineItem.statement_id == st.id).all()
            for li in items:
                writer.writerow([
                    t, st.fiscal_year, st.basis, st.statement_type, st.period_end_date.isoformat(),
                    st.filing_date.isoformat(), li.concept_code, li.raw_label, li.reported_value,
                    st.reporting_scale, li.normalized_value_pkr, li.page_number, st.source_file_name,
                ])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{t}_normalized_financials.csv"'},
        )

    memo = synthesize_company_research(db, t)
    if format == "md":
        md = [
            f"# Institutional Equity Research Report: {memo['name']} ({t})",
            "",
            f"- **Sector**: {memo['sector_name']}",
            f"- **Valuation Classification**: {memo['valuation_classification']}",
            f"- **Years Covered**: {', '.join(str(y) for y in memo['years_covered'])}",
            f"- **KMI-30 Quant Rank**: #{memo['quant_rank'].get('kmi30_rank')} (Score: {memo['quant_rank'].get('composite_score')})",
            "",
            "## Executive Thesis",
            memo["thesis_summary"],
            "",
            "## Valuation Scenarios",
            f"- **Bear Fair Value**: PKR {memo['scenarios'].get('bear_pkr')}",
            f"- **Base Fair Value**: PKR {memo['scenarios'].get('base_pkr')}",
            f"- **Bull Fair Value**: PKR {memo['scenarios'].get('bull_pkr')}",
            f"- **Current Price**: PKR {memo['scenarios'].get('current_price_pkr')}",
            "",
            "## Key Strengths",
            *[f"- {s}" for s in memo["key_strengths"]],
            "",
            "## Key Risks & Thesis Invalidation",
            *[f"- {r}" for r in memo["key_risks_and_invalidation"]],
            "",
            "## Data Limitations",
            *[f"- {l}" for l in memo["data_limitations"]],
        ]
        return Response(
            content="\n".join(md),
            media_type="text/markdown",
            headers={"Content-Disposition": f'attachment; filename="{t}_Equity_Research_Report.md"'},
        )

    # HTML printable institutional research tearsheet
    sc = memo["scenarios"]
    strengths_li = "".join(f"<li>{s}</li>" for s in memo["key_strengths"]) or "<li>No automated highlights recorded.</li>"
    risks_li = "".join(f"<li>{r}</li>" for r in memo["key_risks_and_invalidation"])
    limits_li = "".join(f"<li>{l}</li>" for l in memo["data_limitations"]) or "<li>None flagged.</li>"
    mos_pct = f"{sc['margin_of_safety']*100:.1f}%" if sc.get("margin_of_safety") is not None else "N/A"
    html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{t} - Equity Research Tearsheet</title>
<style>body{{font-family:system-ui,Segoe UI,sans-serif;max-width:900px;margin:2rem auto;color:#0f172a;line-height:1.5}}
.hdr{{border-bottom:2px solid #0f766e;padding-bottom:12px;margin-bottom:20px}}
.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0}}
.card{{background:#f8fafc;border:1px solid #cbd5e1;border-radius:6px;padding:12px}}
.lbl{{font-size:12px;color:#64748b;text-transform:uppercase}}.val{{font-size:18px;font-weight:700}}
</style></head><body>
<div class="hdr"><h1>{memo['name']} ({t})</h1>
<p><strong>Sector:</strong> {memo['sector_name']} | <strong>Classification:</strong> {memo['valuation_classification']} | <strong>Shariah:</strong> {'COMPLIANT' if memo['shariah_status'].get('is_compliant') else 'FLAGGED/UNSCREENED'}</p></div>
<div class="grid">
<div class="card"><div class="lbl">Current Price</div><div class="val">PKR {sc.get('current_price_pkr') or 'N/A'}</div></div>
<div class="card"><div class="lbl">Base Fair Value</div><div class="val">PKR {sc.get('base_pkr') or 'N/A'}</div></div>
<div class="card"><div class="lbl">Margin of Safety</div><div class="val">{mos_pct}</div></div>
<div class="card"><div class="lbl">KMI-30 Quant Rank</div><div class="val">#{memo['quant_rank'].get('kmi30_rank') or '-'}</div></div>
</div>
<h2>Executive Thesis</h2><p>{memo['thesis_summary']}</p>
<h2>Valuation Range &amp; Forensics</h2>
<p><strong>Bear / Base / Bull:</strong> PKR {sc.get('bear_pkr')} / {sc.get('base_pkr')} / {sc.get('bull_pkr')}</p>
<p><strong>Piotroski F-Score:</strong> {memo['forensic_snapshot'].get('piotroski_f_score')}/9 | <strong>Beneish M-Score:</strong> {memo['forensic_snapshot'].get('beneish_m_score')} | <strong>Altman Z':</strong> {memo['forensic_snapshot'].get('altman_z_prime')}</p>
<h2>Key Fundamental Strengths</h2><ul>{strengths_li}</ul>
<h2>Key Risks &amp; Invalidation Catalysts</h2><ul>{risks_li}</ul>
<h2>Data Coverage &amp; Limitations</h2><ul>{limits_li}</ul>
</body></html>"""
    return Response(
        content=html,
        media_type="text/html",
        headers={"Content-Disposition": f'attachment; filename="{t}_Equity_Research_Report.html"'},
    )

routers = [ml_router, quality_router, reports_router]
