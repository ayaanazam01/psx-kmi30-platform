from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text
from datetime import datetime, timezone

from backend.app.core import Company, FinancialStatement, Sector, get_db, settings
from backend.app.api import fundamentals_and_valuation, market_and_research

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
    """Health check endpoint asserting DB connectivity, journal mode, and integrity."""
    journal_mode = None
    db_integrity = "unknown"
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
    except Exception as e:
        db_status = f"unhealthy: {str(e)}"
        db_integrity = "error"

    return {
        "status": "online" if db_status == "healthy" else "degraded",
        "app": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
        "database": db_status,
        "journal_mode": journal_mode,
        "db_integrity": db_integrity,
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

