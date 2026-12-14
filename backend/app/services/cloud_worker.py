"""
Stage 11.2: Cloud-Ready Automated PSX Data Pipeline Worker.

Architecture:
  PSX / PUCARS -> Scheduled Cloud Worker -> Financial Data Validation
               -> PostgreSQL (or local SQLite) -> Research Engines -> DB Artifacts -> Vercel API -> Frontend

Features:
- Distributed lease locking (`pipeline_locks` + PostgreSQL `pg_try_advisory_lock`) preventing concurrent job overlap.
- Automatic crash recovery marking orphaned `RUNNING` jobs whose lock expired as `INTERRUPTED`.
- Durable `pipeline_runs` execution ledger (users never see `SUCCESS` when ingestion or DB persistence fails).
- DB-backed `pipeline_artifacts` persistence eliminating stale static `data/processed/*.json` in production.
- Idempotent post-close PSX price ingestion, PUCARS filing detection, and automatic analytics refresh
  (market analytics, fundamentals/Shariah, valuations, quant scores, sector intelligence, portfolio risk).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import socket
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.core import (
    DB_BACKEND,
    Company,
    FinancialStatement,
    IngestionLog,
    MarketObservation,
    PipelineArtifact,
    PipelineLock,
    PipelineRun,
    ROOT_DIR,
    SessionLocal,
    ensure_phase7_schema,
    invalidate_artifact_cache,
    upsert_pipeline_artifact,
)

logger = logging.getLogger(__name__)

DEFAULT_LOCK_NAME = "psx_daily_cloud_sync"
ADVISORY_LOCK_KEY = 420_301_930  # Deterministic 64-bit PostgreSQL advisory lock key for KMI-30 sync


def _utcnow_naive() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def acquire_pipeline_lock(
    db: Session,
    lock_name: str = DEFAULT_LOCK_NAME,
    *,
    owner_id: Optional[str] = None,
    ttl_minutes: int = 20,
    metadata: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str, Optional[str]]:
    """
    Acquire a distributed lease lock stored in `pipeline_locks` (augmented with
    PostgreSQL `pg_try_advisory_lock` when connected to PostgreSQL).

    Returns `(acquired, owner_id, contention_reason)`.
    Automatically recovers expired leases left behind by crashed/interrupted workers.
    """
    now = _utcnow_naive()
    expires = now + dt.timedelta(minutes=max(1, ttl_minutes))
    owner = owner_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
    dialect = db.get_bind().dialect.name.lower()

    if dialect == "postgresql":
        got_adv = db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": ADVISORY_LOCK_KEY}).scalar()
        if not got_adv:
            return False, owner, "Active PostgreSQL advisory lock held by concurrent worker"

    try:
        q = db.query(PipelineLock).filter(PipelineLock.lock_name == lock_name)
        if dialect == "postgresql":
            q = q.with_for_update()
        existing = q.first()
        if existing is not None:
            if existing.expires_at > now:
                if dialect == "postgresql":
                    db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": ADVISORY_LOCK_KEY})
                db.rollback()
                return (
                    False,
                    owner,
                    f"Lock '{lock_name}' held by '{existing.owner_id}' until {existing.expires_at.isoformat()}Z",
                )
            # Recover expired lease from an interrupted worker
            existing.owner_id = owner
            existing.acquired_at = now
            existing.heartbeat_at = now
            existing.expires_at = expires
            existing.metadata_json = json.dumps(metadata or {})
        else:
            db.add(
                PipelineLock(
                    lock_name=lock_name,
                    owner_id=owner,
                    acquired_at=now,
                    heartbeat_at=now,
                    expires_at=expires,
                    metadata_json=json.dumps(metadata or {}),
                )
            )
        db.commit()
        return True, owner, None
    except Exception as exc:
        db.rollback()
        if dialect == "postgresql":
            try:
                db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": ADVISORY_LOCK_KEY})
            except Exception:
                pass
        return False, owner, f"Failed to acquire lock '{lock_name}': {type(exc).__name__}"


def heartbeat_pipeline_lock(
    db: Session,
    lock_name: str,
    owner_id: str,
    *,
    ttl_minutes: int = 20,
) -> bool:
    now = _utcnow_naive()
    row = db.query(PipelineLock).filter(PipelineLock.lock_name == lock_name, PipelineLock.owner_id == owner_id).first()
    if row is None:
        return False
    row.heartbeat_at = now
    row.expires_at = now + dt.timedelta(minutes=max(1, ttl_minutes))
    db.commit()
    return True


def release_pipeline_lock(db: Session, lock_name: str, owner_id: str) -> None:
    dialect = db.get_bind().dialect.name.lower()
    try:
        db.query(PipelineLock).filter(
            PipelineLock.lock_name == lock_name,
            PipelineLock.owner_id == owner_id,
        ).delete()
        db.commit()
    except Exception:
        db.rollback()
    finally:
        if dialect == "postgresql":
            try:
                db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": ADVISORY_LOCK_KEY})
            except Exception:
                pass


def recover_interrupted_runs(db: Session, job_name: str = "psx_daily_cloud_sync") -> int:
    """Mark orphaned `RUNNING` records from crashed workers as `INTERRUPTED` before starting a new run."""
    stale_runs = (
        db.query(PipelineRun)
        .filter(PipelineRun.job_name == job_name, PipelineRun.status == "RUNNING")
        .all()
    )
    if not stale_runs:
        return 0
    now = _utcnow_naive()
    for r in stale_runs:
        r.status = "INTERRUPTED"
        r.finished_at = now
        r.error_message = r.error_message or "Recovered after interrupted worker execution (lock lease expired)."
    db.commit()
    return len(stale_runs)


def seed_processed_artifacts_to_db(db: Session, source_run_id: Optional[str] = None) -> List[str]:
    """
    Seed/sync existing processed JSON artifacts from disk into `pipeline_artifacts`.
    Used during initial SQLite -> PostgreSQL migration and local bootstrap.
    """
    mapping = {
        "live_monitor_checkpoint": ROOT_DIR / "data/processed/live_monitor_checkpoint.json",
        "market_summary": ROOT_DIR / "data/processed/market_summary.json",
        "risk_analytics": ROOT_DIR / "data/processed/risk_analytics.json",
        "sector_intelligence": ROOT_DIR / "data/processed/sector_intelligence.json",
        "ml_experiment_results": ROOT_DIR / "data/processed/ml_experiment_results.json",
        "valuation_summary": ROOT_DIR / "data/processed/valuation_summary.json",
        "ingestion_summary": ROOT_DIR / "data/processed/ingestion_summary.json",
        "macro_rates": ROOT_DIR / "data/raw/market/macro_rates.json",
    }
    seeded: List[str] = []
    for key, path in mapping.items():
        if path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    upsert_pipeline_artifact(
                        db,
                        key,
                        payload,
                        schema_version=str(payload.get("schema_version", "1.0.0")),
                        source_run_id=source_run_id,
                        commit=False,
                    )
                    seeded.append(key)
            except Exception as exc:
                logger.warning("Skipping artifact %s (%s): %s", key, path.name, exc)
    db.commit()
    invalidate_artifact_cache()
    return seeded


def _persist_ingestion_summary_from_db(db: Session, run_id: str) -> Dict[str, Any]:
    """Build lightweight live ingestion summary directly from DB tables and persist into `pipeline_artifacts`."""
    companies = db.query(Company).order_by(Company.ticker).all()
    rows = []
    for c in companies:
        stmts = db.query(FinancialStatement).filter(FinancialStatement.company_id == c.id).all()
        yrs = sorted({s.fiscal_year for s in stmts if s.period_type in ("FY", "ANNUAL") and s.validation_status != "REJECTED"})
        passed = sum(1 for s in stmts if s.validation_status == "VERIFIED")
        warns = sum(1 for s in stmts if s.validation_status != "VERIFIED")
        pdfs = len({s.source_doc_sha256 for s in stmts if s.source_doc_sha256})
        rows.append({
            "ticker": c.ticker,
            "pdfs_scanned": pdfs,
            "statements_persisted": len(stmts),
            "years_covered": yrs,
            "invariants_passed": passed,
            "invariants_warnings": warns,
        })
    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "source": "db_authoritative",
        "companies": rows,
    }
    upsert_pipeline_artifact(db, "ingestion_summary", payload, source_run_id=run_id)
    return payload


def run_cloud_sync_pipeline(
    *,
    trigger_source: str = "scheduled_cloud_worker",
    dry_run: bool = False,
    force_refresh: bool = False,
    tickers: Optional[List[str]] = None,
    lock_ttl_minutes: int = 20,
    polite_delay_sec: float = 0.35,
    max_retries: int = 3,
    session_factory=None,
) -> Dict[str, Any]:
    """
    End-to-end cloud-safe automated pipeline worker:
      1. Acquires distributed lease lock (rejects overlapping jobs cleanly).
      2. Recovers any stale `RUNNING` rows -> `INTERRUPTED`.
      3. Creates durable `PipelineRun(status='RUNNING')` row.
      4. Runs idempotent PSX EOD price sync & PUCARS filing monitor against active DB.
      5. When new prices were inserted (or `force_refresh=True`) and `not dry_run`:
         refreshes market analytics, fundamentals/Shariah, valuations, quant scores,
         sector intelligence, and portfolio risk analytics — persisting every artifact
         directly into `pipeline_artifacts` in PostgreSQL/SQLite.
      6. Finalizes `PipelineRun` (`SUCCESS` / `PARTIAL_FAILURE` / `FAILED`) so users never
         observe a false-positive success status after any ingestion or DB error.
    """
    from backend.app.services.market_data import compute_market_analytics, load_macro_rates, sync_psx_daily_and_pucars
    from backend.app.services.fundamentals import run_fundamentals_persistence
    from backend.app.services.valuation import run_valuation_pipeline
    from backend.app.services.quant_research import build_sector_intelligence, run_quant_scoring
    from backend.app.services.ml_pipeline import compute_portfolio_risk_layer

    sf = session_factory or SessionLocal
    ensure_phase7_schema(sf.kw["bind"] if hasattr(sf, "kw") and "bind" in sf.kw else None)

    run_id = f"sync_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    job_name = DEFAULT_LOCK_NAME
    db = sf()
    acquired = False
    owner_id = ""
    run_row: Optional[PipelineRun] = None

    try:
        acquired, owner_id, contention = acquire_pipeline_lock(
            db,
            job_name,
            ttl_minutes=lock_ttl_minutes,
            metadata={"run_id": run_id, "trigger_source": trigger_source, "dry_run": dry_run},
        )
        if not acquired:
            logger.warning("Cloud sync lock contention: %s", contention)
            return {
                "run_id": run_id,
                "run_status": "LOCK_CONTENTION",
                "dry_run": dry_run,
                "error": contention,
                "recovered_interrupted_runs": 0,
            }

        recovered = recover_interrupted_runs(db, job_name=job_name)
        if recovered:
            logger.warning("Recovered %d interrupted prior pipeline run(s).", recovered)

        if not dry_run:
            run_row = PipelineRun(
                run_id=run_id,
                job_name=job_name,
                trigger_source=trigger_source,
                status="RUNNING",
                started_at=_utcnow_naive(),
            )
            db.add(run_row)
            db.commit()

        # Step 1: PSX EOD Price Sync & PUCARS Announcement Monitor
        cp = sync_psx_daily_and_pucars(
            tickers=tickers,
            dry_run=dry_run,
            polite_delay_sec=polite_delay_sec,
            max_retries=max_retries,
            db_session=db,
        )
        summary = cp.get("summary") or {}
        if not dry_run:
            upsert_pipeline_artifact(db, "live_monitor_checkpoint", cp, source_run_id=run_id)
            heartbeat_pipeline_lock(db, job_name, owner_id, ttl_minutes=lock_ttl_minutes)

        refreshed_engines: List[str] = []
        should_refresh = (not dry_run) and (
            force_refresh or int(summary.get("new_prices_inserted") or 0) > 0
        )

        # Step 2: Downstream Research Engine Refreshes (only when new prices arrive or forced)
        if should_refresh and cp.get("run_status") != "FAILED":
            logger.info("Refreshing downstream analytics engines (new_prices=%s, force=%s)...", summary.get("new_prices_inserted"), force_refresh)
            mkt_payload = compute_market_analytics(db)
            upsert_pipeline_artifact(db, "market_summary", mkt_payload, source_run_id=run_id)
            refreshed_engines.append("market_analytics")
            heartbeat_pipeline_lock(db, job_name, owner_id, ttl_minutes=lock_ttl_minutes)

            macro_payload = load_macro_rates()
            upsert_pipeline_artifact(db, "macro_rates", macro_payload, source_run_id=run_id)

            run_fundamentals_persistence()
            refreshed_engines.append("fundamentals_and_shariah")
            heartbeat_pipeline_lock(db, job_name, owner_id, ttl_minutes=lock_ttl_minutes)

            val_summary = run_valuation_pipeline()
            if isinstance(val_summary, dict):
                upsert_pipeline_artifact(db, "valuation_summary", val_summary, source_run_id=run_id)
            refreshed_engines.append("valuation_engine")
            heartbeat_pipeline_lock(db, job_name, owner_id, ttl_minutes=lock_ttl_minutes)

            run_quant_scoring()
            refreshed_engines.append("quant_scorer")

            sec_payload = build_sector_intelligence(db)
            if isinstance(sec_payload, dict):
                upsert_pipeline_artifact(db, "sector_intelligence", sec_payload, source_run_id=run_id)
            refreshed_engines.append("sector_intelligence")

            risk_payload = compute_portfolio_risk_layer(db)
            if isinstance(risk_payload, dict):
                upsert_pipeline_artifact(db, "risk_analytics", risk_payload, source_run_id=run_id)
            refreshed_engines.append("risk_analytics")

            _persist_ingestion_summary_from_db(db, run_id)
            refreshed_engines.append("ingestion_summary")

        final_status = str(cp.get("run_status") or "SUCCESS")
        latest_dt_str = summary.get("latest_db_price_date")
        latest_dt = dt.date.fromisoformat(latest_dt_str) if latest_dt_str else None
        full_summary = {
            **summary,
            "recovered_interrupted_runs": recovered,
            "refreshed_engines": refreshed_engines,
            "db_backend": db.get_bind().dialect.name,
        }

        if not dry_run and run_row is not None:
            run_row.status = final_status
            run_row.finished_at = _utcnow_naive()
            run_row.tickers_targeted = int(summary.get("tickers_targeted") or 0)
            run_row.tickers_succeeded = int(summary.get("tickers_succeeded") or 0)
            run_row.tickers_failed = int(summary.get("tickers_failed") or 0)
            run_row.new_prices_inserted = int(summary.get("new_prices_inserted") or 0)
            run_row.duplicates_prevented = int(summary.get("duplicates_prevented") or 0)
            run_row.new_filings_pending_count = int(summary.get("new_filings_pending_count") or 0)
            run_row.alerts_count = int(summary.get("alerts_count") or 0)
            run_row.latest_price_date = latest_dt
            run_row.summary_json = json.dumps(full_summary)
            run_row.error_message = None if final_status == "SUCCESS" else f"Monitor completed with status {final_status}"
            db.commit()
            invalidate_artifact_cache()

        return {
            "run_id": run_id,
            "run_status": final_status,
            "dry_run": dry_run,
            "recovered_interrupted_runs": recovered,
            "refreshed_engines": refreshed_engines,
            "summary": full_summary,
            "alerts": cp.get("alerts", []),
            "new_filings_pending": cp.get("new_filings_pending", []),
        }

    except Exception as exc:
        logger.exception("Cloud sync pipeline failed (run_id=%s)", run_id)
        db.rollback()
        err_msg = f"{type(exc).__name__}: {str(exc)[:400]}"
        if not dry_run and run_row is not None:
            try:
                r = db.query(PipelineRun).filter(PipelineRun.run_id == run_id).first()
                if r is not None:
                    r.status = "FAILED"
                    r.finished_at = _utcnow_naive()
                    r.error_message = err_msg
                    db.commit()
            except Exception:
                db.rollback()
        return {
            "run_id": run_id,
            "run_status": "FAILED",
            "dry_run": dry_run,
            "error": err_msg,
        }
    finally:
        if acquired:
            release_pipeline_lock(db, job_name, owner_id)
        db.close()
