from fastapi import FastAPI, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy import func, text
from collections import defaultdict, deque
from datetime import date, datetime, timezone
import hashlib
import json
import time

from backend.app.core import (
    DB_BACKEND,
    DB_MISCONFIGURED_REASON,
    DB_POOL_MODE,
    Company,
    FinancialStatement,
    MarketObservation,
    PipelineArtifact,
    PipelineRun,
    ROOT_DIR,
    Sector,
    SessionLocal,
    _db_url,
    get_allowed_cors_origins,
    get_cors_origin_regex,
    get_db,
    load_pipeline_artifact,
    settings,
)
from backend.app.api import fundamentals_and_valuation, market_and_research

_DB_SHA256_CACHE: str | None = None
_DB_SIZE_MB_CACHE: float | None = None
_RATE_BUCKETS: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_RATE_WINDOW_SECONDS = 60.0


def reset_rate_limiter() -> None:
    """Clear in-memory sliding-window rate-limit buckets (used by automated tests)."""
    _RATE_BUCKETS.clear()


def _load_live_monitor_checkpoint(db: Session | None = None) -> dict | None:
    return load_pipeline_artifact(
        db,
        "live_monitor_checkpoint",
        fallback_path=ROOT_DIR / "data/processed/live_monitor_checkpoint.json",
    )


def _get_active_db_fingerprint() -> tuple[str | None, float | None]:
    global _DB_SHA256_CACHE, _DB_SIZE_MB_CACHE
    if DB_BACKEND != "sqlite":
        return None, None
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


def _build_freshness_snapshot(db: Session, newest_price_date: date | None) -> tuple[dict, dict]:
    """
    Build authoritative DB-backed data freshness & live monitor status.
    Strictly separates `last_successful_sync_utc` from the latest run's status so
    a failed or interrupted ingestion run NEVER displays as a successful sync.
    """
    live_cp = _load_live_monitor_checkpoint(db)
    latest_run = None
    last_success_run = None
    consec_failed_runs = 0
    try:
        latest_run = db.query(PipelineRun).order_by(PipelineRun.started_at.desc(), PipelineRun.id.desc()).first()
        last_success_run = (
            db.query(PipelineRun)
            .filter(PipelineRun.status == "SUCCESS")
            .order_by(PipelineRun.finished_at.desc(), PipelineRun.id.desc())
            .first()
        )
        recent_runs = db.query(PipelineRun).order_by(PipelineRun.started_at.desc(), PipelineRun.id.desc()).limit(10).all()
        for r in recent_runs:
            if r.status in ("FAILED", "INTERRUPTED"):
                consec_failed_runs += 1
            else:
                break
    except Exception:
        latest_run = None
        last_success_run = None

    cp_summary = (live_cp.get("summary") or {}) if isinstance(live_cp, dict) else {}
    price_lag = (date.today() - newest_price_date).days if newest_price_date else cp_summary.get("price_lag_calendar_days")

    if latest_run is not None:
        run_status = latest_run.status
        last_run_utc = (latest_run.finished_at or latest_run.started_at).isoformat() if (latest_run.finished_at or latest_run.started_at) else None
        last_success_utc = (
            (last_success_run.finished_at or last_success_run.started_at).isoformat()
            if last_success_run is not None
            else (live_cp.get("last_market_sync_utc") if isinstance(live_cp, dict) and live_cp.get("run_status") == "SUCCESS" else None)
        )
        tickers_succeeded = latest_run.tickers_succeeded
        tickers_failed = latest_run.tickers_failed
        pending_count = latest_run.new_filings_pending_count
        alerts_count = latest_run.alerts_count
        consec_failures = max(consec_failed_runs, int(live_cp.get("consecutive_failures", 0)) if isinstance(live_cp, dict) else 0)
        last_error = latest_run.error_message
    elif isinstance(live_cp, dict):
        run_status = live_cp.get("run_status")
        last_run_utc = live_cp.get("last_run_utc")
        last_success_utc = live_cp.get("last_market_sync_utc") if run_status in ("SUCCESS", "PARTIAL_FAILURE") else None
        tickers_succeeded = cp_summary.get("tickers_succeeded")
        tickers_failed = cp_summary.get("tickers_failed")
        pending_count = cp_summary.get("new_filings_pending_count", 0)
        alerts_count = cp_summary.get("alerts_count", 0)
        consec_failures = int(live_cp.get("consecutive_failures", 0))
        last_error = None
    else:
        run_status = "NOT_YET_RUN"
        last_run_utc = None
        last_success_utc = None
        tickers_succeeded = None
        tickers_failed = None
        pending_count = 0
        alerts_count = 0
        consec_failures = 0
        last_error = None

    last_run_failed = run_status in ("FAILED", "INTERRUPTED")
    live_monitor = {
        "run_status": run_status,
        "last_run_utc": last_run_utc,
        "last_market_sync_utc": last_success_utc,
        "last_pucars_scan_utc": live_cp.get("last_pucars_scan_utc") if isinstance(live_cp, dict) else last_success_utc,
        "consecutive_failures": consec_failures,
        "tickers_succeeded": tickers_succeeded,
        "tickers_failed": tickers_failed,
        "price_lag_calendar_days": price_lag,
        "new_filings_pending_count": pending_count,
        "alerts_count": alerts_count,
        "last_error": last_error,
    }
    freshness = {
        "latest_price_date": newest_price_date.isoformat() if newest_price_date else None,
        "price_lag_calendar_days": price_lag,
        "last_successful_sync_utc": last_success_utc,
        "last_run_utc": last_run_utc,
        "last_run_status": run_status,
        "last_run_failed": last_run_failed,
        "consecutive_failures": consec_failures,
        "stale_warning": bool(price_lag is not None and price_lag > 5),
        "new_filings_pending_count": pending_count,
        "alerts_count": alerts_count,
        "data_version": f"{newest_price_date.isoformat() if newest_price_date else 'none'}:{last_success_utc or 'none'}",
    }
    return live_monitor, freshness


app = FastAPI(
    title=settings.APP_NAME,
    description="PSX KMI-30 Fundamental Equity Research, Valuation, and Intelligence Platform API",
    version="1.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS (stateless public research API — credentials disabled, explicit allowlist in production;
# own-team Preview deployment pattern enabled strictly when VERCEL_ENV=preview)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_cors_origins(),
    allow_origin_regex=get_cors_origin_regex(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "X-Requested-With"],
)


@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_exception_handler(request: Request, exc: SQLAlchemyError):
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Production database unavailable",
            "error": "DATABASE_UNAVAILABLE",
            "db_backend": DB_BACKEND,
        },
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
        },
    )


@app.middleware("http")
async def add_security_rate_limit_and_cache_headers(request: Request, call_next):
    # Sliding-window IP rate limiter (protects /simulate POST & heavy GET endpoints from abuse)
    limit = 0
    remaining = 0
    if settings.RATE_LIMIT_ENABLED and request.method != "OPTIONS":
        xff = request.headers.get("x-forwarded-for")
        client_ip = (xff.split(",")[0].strip() if xff else (request.client.host if request.client else "unknown"))
        is_post = request.method == "POST"
        if client_ip == "testclient":
            limit = 600 if not is_post else 120
        else:
            limit = settings.RATE_LIMIT_POST_PER_MINUTE if is_post else settings.RATE_LIMIT_GET_PER_MINUTE
        bucket_key = (client_ip, "POST" if is_post else "GET")
        now_m = time.monotonic()
        dq = _RATE_BUCKETS[bucket_key]
        cutoff = now_m - _RATE_WINDOW_SECONDS
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= limit:
            retry_after = max(1, int(_RATE_WINDOW_SECONDS - (now_m - dq[0])))
            return JSONResponse(
                status_code=429,
                content={
                    "detail": "Rate limit exceeded. Please slow down requests.",
                    "limit_per_minute": limit,
                    "retry_after_seconds": retry_after,
                },
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                    "X-Content-Type-Options": "nosniff",
                    "X-Frame-Options": "DENY",
                },
            )
        dq.append(now_m)
        remaining = max(0, limit - len(dq))

    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if limit > 0:
        response.headers.setdefault("X-RateLimit-Limit", str(limit))
        response.headers.setdefault("X-RateLimit-Remaining", str(remaining))
    if (
        request.method == "GET"
        and response.status_code < 400
        and not request.url.path.endswith("/health")
        and not request.url.path.endswith("/system/status")
    ):
        response.headers.setdefault("Cache-Control", "public, max-age=60")
    else:
        response.headers.setdefault("Cache-Control", "no-store")
    response.headers.setdefault("X-DB-Backend", DB_BACKEND)
    return response


for router_mod in (market_and_research, fundamentals_and_valuation):
    for sub_router in router_mod.routers:
        app.include_router(sub_router)


@app.get("/api/v1/health", tags=["System"])
def health_check():
    """Real dialect-safe health endpoint asserting DB connectivity, integrity, freshness, and verification counts."""
    if DB_MISCONFIGURED_REASON:
        return JSONResponse(
            status_code=503,
            content={
                "status": "degraded",
                "app": settings.APP_NAME,
                "environment": settings.ENVIRONMENT,
                "db_backend": DB_BACKEND,
                "db_pool_mode": DB_POOL_MODE,
                "database": "unconfigured",
                "db_integrity": "unconfigured",
                "error": DB_MISCONFIGURED_REASON,
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            },
            headers={"Cache-Control": "no-store"},
        )

    journal_mode = None
    db_integrity = "unknown"
    db_server_version = None
    stmts_total = stmts_verified = stmts_review = stmts_rejected = 0
    newest_filing_date = None
    newest_price_date_obj = None
    newest_price_date = None
    last_pipeline_run_utc = None
    live_monitor = {"run_status": "NOT_YET_RUN"}
    data_freshness = {}

    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        db_status = "healthy"
        if DB_BACKEND == "postgresql":
            try:
                ver_row = db.execute(text("SHOW server_version")).fetchone()
                db_server_version = str(ver_row[0]).split()[0] if ver_row else None
                rec_row = db.execute(text("SELECT pg_is_in_recovery()")).fetchone()
                journal_mode = "replica_ro" if (rec_row and rec_row[0]) else "primary_rw"
                db_integrity = "ok"
            except Exception as pg_err:
                db_integrity = f"unavailable: {pg_err}" if settings.DEBUG else "error"
        else:
            try:
                jm_row = db.execute(text("PRAGMA journal_mode")).fetchone()
                journal_mode = str(jm_row[0]).lower() if jm_row else None
                qc_row = db.execute(text("PRAGMA quick_check(1)")).fetchone()
                db_integrity = "ok" if (qc_row and str(qc_row[0]).lower() == "ok") else f"failed: {qc_row}"
            except Exception as pragma_err:
                db_integrity = f"unavailable: {pragma_err}" if settings.DEBUG else "error"

        stmts_total = db.query(FinancialStatement).count()
        stmts_verified = db.query(FinancialStatement).filter(FinancialStatement.validation_status == "VERIFIED").count()
        stmts_review = db.query(FinancialStatement).filter(FinancialStatement.validation_status == "REVIEW_REQUIRED").count()
        stmts_rejected = db.query(FinancialStatement).filter(FinancialStatement.validation_status == "REJECTED").count()
        max_pub = db.query(func.max(FinancialStatement.publication_date)).scalar()
        newest_filing_date = max_pub.isoformat() if max_pub else None
        newest_price_date_obj = db.query(func.max(MarketObservation.observation_date)).scalar()
        newest_price_date = newest_price_date_obj.isoformat() if newest_price_date_obj else None

        ing_art = load_pipeline_artifact(
            db,
            "ingestion_summary",
            fallback_path=ROOT_DIR / "data/processed/ingestion_summary.json",
        )
        if isinstance(ing_art, dict):
            last_pipeline_run_utc = ing_art.get("generated_at_utc")

        live_monitor, data_freshness = _build_freshness_snapshot(db, newest_price_date_obj)
    except Exception as e:
        db_status = f"unhealthy: {str(e)}" if settings.DEBUG else "unhealthy"
        db_integrity = "error"
        data_freshness = {"last_run_failed": True, "last_run_status": "DB_UNAVAILABLE"}
    finally:
        db.close()

    db_sha256, db_size_mb = _get_active_db_fingerprint()
    is_healthy = db_status == "healthy" and db_integrity == "ok"
    payload = {
        "status": "online" if is_healthy else "degraded",
        "app": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
        "db_backend": DB_BACKEND,
        "db_pool_mode": DB_POOL_MODE,
        "db_server_version": db_server_version,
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
        "live_monitor": live_monitor,
        "data_freshness": data_freshness,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    if not is_healthy:
        return JSONResponse(status_code=503, content=payload, headers={"Cache-Control": "no-store"})
    return payload


@app.get("/api/v1/system/status", tags=["System"])
def system_status(db: Session = Depends(get_db)):
    """Detailed system diagnostic status including DB-backed pipeline runs, freshness, and PSX/PUCARS monitor checkpoints."""
    companies_count = db.query(Company).count()
    sectors_count = db.query(Sector).count()
    statements_count = db.query(FinancialStatement).count()
    newest_price_date = db.query(func.max(MarketObservation.observation_date)).scalar()
    live_cp = _load_live_monitor_checkpoint(db)
    live_monitor_status, data_freshness = _build_freshness_snapshot(db, newest_price_date)

    recent_runs = []
    try:
        for r in db.query(PipelineRun).order_by(PipelineRun.started_at.desc(), PipelineRun.id.desc()).limit(10).all():
            recent_runs.append({
                "run_id": r.run_id,
                "job_name": r.job_name,
                "trigger_source": r.trigger_source,
                "status": r.status,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "tickers_succeeded": r.tickers_succeeded,
                "tickers_failed": r.tickers_failed,
                "new_prices_inserted": r.new_prices_inserted,
                "duplicates_prevented": r.duplicates_prevented,
                "new_filings_pending_count": r.new_filings_pending_count,
                "alerts_count": r.alerts_count,
                "latest_price_date": r.latest_price_date.isoformat() if r.latest_price_date else None,
                "error_message": r.error_message,
            })
    except Exception:
        recent_runs = []

    artifact_keys = []
    try:
        artifact_keys = [
            {"artifact_key": a.artifact_key, "updated_at": a.updated_at.isoformat() if a.updated_at else None, "sha256_prefix": a.payload_sha256[:12]}
            for a in db.query(PipelineArtifact).order_by(PipelineArtifact.artifact_key.asc()).all()
        ]
    except Exception:
        artifact_keys = []

    db_server_version = None
    try:
        if DB_BACKEND == "postgresql":
            ver_row = db.execute(text("SHOW server_version")).fetchone()
            db_server_version = str(ver_row[0]).split()[0] if ver_row else None
        else:
            ver_row = db.execute(text("SELECT sqlite_version()")).fetchone()
            db_server_version = str(ver_row[0]) if ver_row else None
    except Exception:
        db_server_version = None

    return {
        "app_name": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
        "service_health": "online",
        "database_status": "healthy",
        "db_backend": DB_BACKEND,
        "db_server_version": db_server_version,
        "db_pool_mode": DB_POOL_MODE,
        "db_tls_enforced": bool(DB_BACKEND == "postgresql" and "sslmode=require" in (_db_url or "").lower()),
        "companies_registered": companies_count,
        "sectors_registered": sectors_count,
        "financial_statements_count": statements_count,
        "kmi30_index_target": 30,
        "rate_limiting": {
            "enabled": settings.RATE_LIMIT_ENABLED,
            "get_per_minute": settings.RATE_LIMIT_GET_PER_MINUTE,
            "post_per_minute": settings.RATE_LIMIT_POST_PER_MINUTE,
        },
        "data_freshness": data_freshness,
        "live_monitor": live_cp.get("summary") if isinstance(live_cp, dict) else live_monitor_status,
        "live_monitor_status": live_monitor_status,
        "live_monitor_alerts": (live_cp.get("alerts") or [])[:25] if isinstance(live_cp, dict) else [],
        "new_filings_pending": (live_cp.get("new_filings_pending") or [])[:25] if isinstance(live_cp, dict) else [],
        "recent_pipeline_runs": recent_runs,
        "db_artifacts": artifact_keys,
        "server_time_utc": datetime.now(timezone.utc).isoformat(),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8000, reload=True)
