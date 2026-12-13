from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import func, text
from datetime import datetime, timezone
import hashlib
import json

from backend.app.core import Company, FinancialStatement, MarketObservation, ROOT_DIR, Sector, get_db, settings
from backend.app.api import fundamentals_and_valuation, market_and_research

_DB_SHA256_CACHE: str | None = None
_DB_SIZE_MB_CACHE: float | None = None


def _get_active_db_fingerprint() -> tuple[str | None, float | None]:
    global _DB_SHA256_CACHE, _DB_SIZE_MB_CACHE
    if _DB_SHA256_CACHE is not None:
        return _DB_SHA256_CACHE, _DB_SIZE_MB_CACHE
    db_file = ROOT_DIR / "data/psx_kmi30.db"
    if db_file.exists():
        h = hashlib.sha256()
        with db_file.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        _DB_SHA256_CACHE = h.hexdigest()
        _DB_SIZE_MB_CACHE = round(db_file.stat().st_size / 1_048_576.0, 2)
    return _DB_SHA256_CACHE, _DB_SIZE_MB_CACHE

app = FastAPI(
    title=settings.APP_NAME,
    description="PSX KMI-30 Fundamental Equity Research, Valuation, and Intelligence Platform API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_origin_regex=settings.BACKEND_CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router_mod in (market_and_research, fundamentals_and_valuation):
    for sub_router in router_mod.routers:
        app.include_router(sub_router)

@app.get("/api/v1/health", tags=["System"])
def health_check(db: Session = Depends(get_db)):
    """Real health endpoint asserting DB connectivity, SHA-256 fingerprint, freshness, and verification counts."""
    journal_mode = None
    db_integrity = "unknown"
    stmts_total = stmts_verified = stmts_review = stmts_rejected = 0
    newest_filing_date = None
    newest_price_date = None
    last_pipeline_run_utc = None
    try:
        db.execute(text("SELECT 1"))
        db_status = "healthy"
        try:
            jm_row = db.execute(text("PRAGMA journal_mode")).fetchone()
            journal_mode = str(jm_row[0]).lower() if jm_row else None
            qc_row = db.execute(text("PRAGMA quick_check(1)")).fetchone()
            db_integrity = "ok" if (qc_row and str(qc_row[0]).lower() == "ok") else f"failed: {qc_row}"
        except Exception as pragma_err:
            db_integrity = f"unavailable: {pragma_err}"
        stmts_total = db.query(FinancialStatement).count()
        stmts_verified = db.query(FinancialStatement).filter(FinancialStatement.validation_status == "VERIFIED").count()
        stmts_review = db.query(FinancialStatement).filter(FinancialStatement.validation_status == "REVIEW_REQUIRED").count()
        stmts_rejected = db.query(FinancialStatement).filter(FinancialStatement.validation_status == "REJECTED").count()
        max_pub = db.query(func.max(FinancialStatement.publication_date)).scalar()
        newest_filing_date = max_pub.isoformat() if max_pub else None
        max_px = db.query(func.max(MarketObservation.observation_date)).scalar()
        newest_price_date = max_px.isoformat() if max_px else None
    except Exception as e:
        db_status = f"unhealthy: {str(e)}"
        db_integrity = "error"

    ing_path = ROOT_DIR / "data/processed/ingestion_summary.json"
    if ing_path.exists():
        try:
            last_pipeline_run_utc = json.loads(ing_path.read_text(encoding="utf-8")).get("generated_at_utc")
        except Exception:
            pass
    db_sha256, db_size_mb = _get_active_db_fingerprint()

    return {
        "status": "online" if (db_status == "healthy" and db_integrity == "ok") else "degraded",
        "app": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
        "database": db_status,
        "journal_mode": journal_mode,
        "db_integrity": db_integrity,
        "db_sha256": db_sha256,
        "db_size_mb": db_size_mb,
        "statements_total": stmts_total,
        "statements_verified": stmts_verified,
        "statements_review_required": stmts_review,
        "statements_rejected": stmts_rejected,
        "newest_filing_date": newest_filing_date,
        "newest_price_date": newest_price_date,
        "last_pipeline_run_utc": last_pipeline_run_utc,
        "timestamp_utc": datetime.now(timezone.utc).isoformat()
    }

@app.get("/api/v1/system/status", tags=["System"])
def system_status(db: Session = Depends(get_db)):
    """Detailed system diagnostic status."""
    companies_count = db.query(Company).count()
    sectors_count = db.query(Sector).count()
    statements_count = db.query(FinancialStatement).count()

    return {
        "app_name": settings.APP_NAME,
        "database_url": settings.DATABASE_URL.split("://")[0] + "://***",
        "companies_registered": companies_count,
        "sectors_registered": sectors_count,
        "financial_statements_count": statements_count,
        "kmi30_index_target": 30,
        "server_time_utc": datetime.now(timezone.utc).isoformat()
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8000, reload=True)

