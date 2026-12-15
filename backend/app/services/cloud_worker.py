"""
Stage 11.2 / 12.1: Cloud-Ready Automated PSX Data Pipeline Worker.

Architecture:
  PSX / PUCARS -> Scheduled Cloud Worker -> Financial Data Validation
               -> PostgreSQL (or local SQLite) -> Research Engines -> DB Artifacts -> Vercel API -> Frontend

Features:
- Dedicated direct (non-pooled) PostgreSQL session advisory lock (`pg_try_advisory_lock`) opened via
  `get_direct_database_url()` with TCP keepalives + `AUTOCOMMIT` isolation (never holds session advisory
  locks on PgBouncer transaction-pooled connections, and never hits `idle_in_transaction_session_timeout`).
- Automatic PgBouncer-safe fallback (`pg_try_advisory_xact_lock` inside the `pipeline_locks` transaction)
  when only a pooled PostgreSQL URL is configured, preserving mutual exclusion without detached session locks.
- Durable lease locking (`pipeline_locks`) with heartbeats, connection-loss liveness detection/recovery,
  and guaranteed cleanup on completion, exception, or cancellation (`KeyboardInterrupt` / `SystemExit`).
- Automatic crash recovery marking orphaned `RUNNING` jobs whose lock expired as `INTERRUPTED`.
- Durable `pipeline_runs` execution ledger (users never see `SUCCESS` when ingestion or DB persistence fails).
- DB-backed `pipeline_artifacts` persistence eliminating stale static `data/processed/*.json` in production.
- Idempotent post-close PSX price ingestion, PUCARS filing detection, and automatic analytics refresh
  (market analytics, fundamentals/Shariah, valuations, quant scores, sector intelligence, portfolio risk).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import socket
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from backend.app.core import (
    Company,
    FinancialStatement,
    PipelineLock,
    PipelineRun,
    ROOT_DIR,
    SessionLocal,
    ensure_phase7_schema,
    get_direct_database_url,
    invalidate_artifact_cache,
    is_pooled_postgres_url,
    is_postgres_url,
    normalize_database_url,
    upsert_pipeline_artifact,
)

logger = logging.getLogger(__name__)

DEFAULT_LOCK_NAME = "psx_daily_cloud_sync"
ADVISORY_LOCK_KEY = 420_301_930  # Deterministic 64-bit PostgreSQL advisory lock key for KMI-30 sync


@dataclass
class AdvisoryLockHandle:
    """Tracks the dedicated direct PostgreSQL connection holding a session-level advisory lock."""

    lock_name: str
    owner_id: str
    mode: str  # "direct_session_lock" | "pgbouncer_xact_lock_plus_lease" | "sqlite_lease_only"
    lock_key: int = ADVISORY_LOCK_KEY
    direct_url: Optional[str] = None
    engine: Optional[Engine] = None
    connection: Optional[Connection] = None

    def is_connection_alive(self) -> bool:
        """Verify the dedicated direct connection is still alive (and holds the advisory lock on real PG)."""
        if self.mode != "direct_session_lock" or self.connection is None:
            return True
        try:
            if getattr(self.connection, "closed", False):
                return False
            self.connection.execute(text("SELECT 1")).scalar()
            return True
        except Exception:
            return False

    def unlock_and_close(self) -> None:
        """Safely release the session advisory lock (if held) and dispose dedicated connection/engine."""
        conn = self.connection
        eng = self.engine
        self.connection = None
        self.engine = None
        if conn is not None:
            try:
                if not getattr(conn, "closed", False):
                    conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": self.lock_key})
            except Exception:
                pass
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
        if eng is not None:
            try:
                eng.dispose()
            except Exception:
                pass


# In-process registry mapping (lock_name, owner_id) -> AdvisoryLockHandle for clean release/heartbeat
_ACTIVE_ADVISORY_HANDLES: Dict[Tuple[str, str], AdvisoryLockHandle] = {}


def _utcnow_naive() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def _create_direct_advisory_engine(direct_url: str) -> Engine:
    """Create a dedicated single-connection non-pooled PostgreSQL engine with TCP keepalives and Neon cold-wake timeout."""
    norm_url = normalize_database_url(direct_url, enforce_tls=True)
    return create_engine(
        norm_url,
        poolclass=NullPool,
        connect_args={
            "connect_timeout": 30,
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 3,
        },
    )


def _resolve_advisory_lock_url(db: Session, explicit_direct_url: Optional[str] = None) -> Tuple[str, bool]:
    """
    Resolve the PostgreSQL URL for advisory locking without ever logging credentials or hostnames.
    Returns `(normalized_url, is_direct_non_pooled)`.
    """
    candidates: List[str] = []
    if explicit_direct_url:
        candidates.append(explicit_direct_url.strip())
    else:
        env_direct = get_direct_database_url()
        if is_postgres_url(env_direct):
            candidates.append(env_direct)
        bind = db.get_bind()
        if bind is not None and getattr(bind, "url", None) is not None:
            bind_url = bind.url.render_as_string(hide_password=False)
            if is_postgres_url(bind_url):
                candidates.append(bind_url)

    for raw in candidates:
        norm = normalize_database_url(raw, enforce_tls=True)
        if is_postgres_url(norm) and not is_pooled_postgres_url(norm):
            return norm, True
    for raw in candidates:
        norm = normalize_database_url(raw, enforce_tls=True)
        if is_postgres_url(norm):
            return norm, False
    return "", False


def _open_and_acquire_direct_session_lock(
    direct_url: str,
    lock_name: str,
    owner_id: str,
    lock_key: int = ADVISORY_LOCK_KEY,
    max_connect_attempts: int = 2,
) -> Tuple[bool, Optional[AdvisoryLockHandle], Optional[str]]:
    """
    Open a dedicated direct AUTOCOMMIT PostgreSQL connection and acquire `pg_try_advisory_lock`.
    Retries once on transient OperationalError (e.g., Neon scale-to-zero cold wake) and closes/disposes
    immediately on contention or any error so zero connections ever leak.
    """
    import time
    from sqlalchemy.exc import OperationalError

    last_exc_name = "Exception"
    for attempt in range(1, max(1, max_connect_attempts) + 1):
        adv_engine: Optional[Engine] = None
        adv_conn: Optional[Connection] = None
        try:
            adv_engine = _create_direct_advisory_engine(direct_url)
            adv_conn = adv_engine.connect().execution_options(isolation_level="AUTOCOMMIT")
            got_adv = bool(adv_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": lock_key}).scalar())
            if not got_adv:
                try:
                    adv_conn.close()
                finally:
                    adv_engine.dispose()
                return False, None, "Active PostgreSQL advisory lock held by concurrent worker"
            handle = AdvisoryLockHandle(
                lock_name=lock_name,
                owner_id=owner_id,
                mode="direct_session_lock",
                lock_key=lock_key,
                direct_url=direct_url,
                engine=adv_engine,
                connection=adv_conn,
            )
            return True, handle, None
        except OperationalError as exc:
            last_exc_name = type(exc).__name__
            if adv_conn is not None:
                try:
                    adv_conn.close()
                except Exception:
                    pass
            if adv_engine is not None:
                try:
                    adv_engine.dispose()
                except Exception:
                    pass
            if attempt < max_connect_attempts:
                time.sleep(1.5)
                continue
        except Exception as exc:
            last_exc_name = type(exc).__name__
            if adv_conn is not None:
                try:
                    adv_conn.close()
                except Exception:
                    pass
            if adv_engine is not None:
                try:
                    adv_engine.dispose()
                except Exception:
                    pass
            break
    return False, None, f"Failed to acquire direct PostgreSQL advisory lock ({last_exc_name})"


def get_active_advisory_handle(lock_name: str, owner_id: str) -> Optional[AdvisoryLockHandle]:
    """Return the active AdvisoryLockHandle for `(lock_name, owner_id)` if registered."""
    return _ACTIVE_ADVISORY_HANDLES.get((lock_name, owner_id))


def acquire_pipeline_lock(
    db: Session,
    lock_name: str = DEFAULT_LOCK_NAME,
    *,
    owner_id: Optional[str] = None,
    ttl_minutes: int = 20,
    metadata: Optional[Dict[str, Any]] = None,
    direct_lock_url: Optional[str] = None,
    lock_key: int = ADVISORY_LOCK_KEY,
) -> Tuple[bool, str, Optional[str]]:
    """
    Acquire a distributed lease lock stored in `pipeline_locks`, paired with PgBouncer-safe
    PostgreSQL advisory locking when running against PostgreSQL:
      - If a direct (non-pooled) PostgreSQL URL is available (`DATABASE_URL_DIRECT` / `get_direct_database_url()`),
        opens a dedicated direct AUTOCOMMIT connection and holds session-level `pg_try_advisory_lock`
        for the entire worker lifetime (immune to PgBouncer transaction-pool detachment).
      - If only a pooled PgBouncer PostgreSQL URL is configured, never runs session-level locks over
        PgBouncer; instead executes `pg_try_advisory_xact_lock` inside the `SELECT ... FOR UPDATE`
        lease transaction to guarantee atomic mutual exclusion.

    Returns `(acquired, owner_id, contention_reason)`.
    Automatically recovers expired leases left behind by crashed/interrupted workers.
    """
    now = _utcnow_naive()
    expires = now + dt.timedelta(minutes=max(1, ttl_minutes))
    owner = owner_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
    dialect = db.get_bind().dialect.name.lower()

    handle: Optional[AdvisoryLockHandle] = None
    lock_mode = "sqlite_lease_only"

    if dialect == "postgresql":
        adv_url, is_direct = _resolve_advisory_lock_url(db, explicit_direct_url=direct_lock_url)
        if is_direct and adv_url:
            got_direct, handle, err = _open_and_acquire_direct_session_lock(
                adv_url, lock_name=lock_name, owner_id=owner, lock_key=lock_key
            )
            if not got_direct:
                return False, owner, err
            lock_mode = "direct_session_lock"
        else:
            lock_mode = "pgbouncer_xact_lock_plus_lease"
            logger.warning(
                "Direct non-pooled PostgreSQL URL unavailable for lock '%s'; "
                "using PgBouncer-safe transaction advisory lock + durable lease.",
                lock_name,
            )

    lock_meta = dict(metadata or {})
    lock_meta["advisory_lock_mode"] = lock_mode

    try:
        if dialect == "postgresql" and lock_mode == "pgbouncer_xact_lock_plus_lease":
            got_xact = bool(db.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": lock_key}).scalar())
            if not got_xact:
                db.rollback()
                return False, owner, "Active PostgreSQL transaction advisory lock held by concurrent worker"

        q = db.query(PipelineLock).filter(PipelineLock.lock_name == lock_name)
        if dialect == "postgresql":
            q = q.with_for_update()
        existing = q.first()
        if existing is not None:
            if existing.expires_at > now:
                db.rollback()
                if handle is not None:
                    handle.unlock_and_close()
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
            existing.metadata_json = json.dumps(lock_meta)
        else:
            db.add(
                PipelineLock(
                    lock_name=lock_name,
                    owner_id=owner,
                    acquired_at=now,
                    heartbeat_at=now,
                    expires_at=expires,
                    metadata_json=json.dumps(lock_meta),
                )
            )
        db.commit()
        if handle is None:
            handle = AdvisoryLockHandle(lock_name=lock_name, owner_id=owner, mode=lock_mode, lock_key=lock_key)
        _ACTIVE_ADVISORY_HANDLES[(lock_name, owner)] = handle
        return True, owner, None
    except Exception as exc:
        db.rollback()
        if handle is not None:
            handle.unlock_and_close()
        return False, owner, f"Failed to acquire lock '{lock_name}': {type(exc).__name__}"


def heartbeat_pipeline_lock(
    db: Session,
    lock_name: str,
    owner_id: str,
    *,
    ttl_minutes: int = 20,
) -> bool:
    """
    Renew the `pipeline_locks` lease and verify the dedicated direct PostgreSQL advisory-lock
    connection is still alive. If the dedicated connection dropped mid-run while our DB lease
    is still owned, attempts clean reconnection & advisory lock re-acquisition without logging URLs.
    """
    now = _utcnow_naive()
    row = db.query(PipelineLock).filter(PipelineLock.lock_name == lock_name, PipelineLock.owner_id == owner_id).first()
    if row is None:
        return False

    handle = _ACTIVE_ADVISORY_HANDLES.get((lock_name, owner_id))
    if handle is not None and handle.mode == "direct_session_lock":
        if not handle.is_connection_alive():
            logger.warning(
                "Direct PostgreSQL advisory-lock connection lost for '%s'; attempting safe recovery.",
                lock_name,
            )
            direct_url = handle.direct_url
            lock_key = handle.lock_key
            handle.unlock_and_close()
            if not direct_url:
                _ACTIVE_ADVISORY_HANDLES.pop((lock_name, owner_id), None)
                return False
            got_direct, new_handle, _ = _open_and_acquire_direct_session_lock(
                direct_url, lock_name=lock_name, owner_id=owner_id, lock_key=lock_key
            )
            if not got_direct or new_handle is None:
                _ACTIVE_ADVISORY_HANDLES.pop((lock_name, owner_id), None)
                logger.error("Failed to re-acquire direct PostgreSQL advisory lock for '%s'; aborting lease renewal.", lock_name)
                return False
            _ACTIVE_ADVISORY_HANDLES[(lock_name, owner_id)] = new_handle
            logger.info("Recovered direct PostgreSQL advisory-lock connection for '%s'.", lock_name)

    row.heartbeat_at = now
    row.expires_at = now + dt.timedelta(minutes=max(1, ttl_minutes))
    db.commit()
    return True


def release_pipeline_lock(db: Session, lock_name: str, owner_id: str) -> None:
    """Release durable `pipeline_locks` lease AND always unlock/close/dispose any direct advisory connection."""
    try:
        db.query(PipelineLock).filter(
            PipelineLock.lock_name == lock_name,
            PipelineLock.owner_id == owner_id,
        ).delete()
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        handle = _ACTIVE_ADVISORY_HANDLES.pop((lock_name, owner_id), None)
        if handle is not None:
            handle.unlock_and_close()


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
    direct_lock_url: Optional[str] = None,
) -> Dict[str, Any]:
    """
    End-to-end cloud-safe automated pipeline worker:
      1. Acquires distributed lease lock + dedicated direct PostgreSQL advisory lock.
      2. Recovers any stale `RUNNING` rows -> `INTERRUPTED`.
      3. Creates durable `PipelineRun(status='RUNNING')` row.
      4. Runs idempotent PSX EOD price sync & PUCARS filing monitor against active DB.
      5. When new prices were inserted (or `force_refresh=True`) and `not dry_run`:
         refreshes market analytics, fundamentals/Shariah, valuations, quant scores,
         sector intelligence, and portfolio risk analytics — persisting every artifact
         directly into `pipeline_artifacts` in PostgreSQL/SQLite.
      6. Finalizes `PipelineRun` (`SUCCESS` / `PARTIAL_FAILURE` / `FAILED` / `INTERRUPTED`) and
         unconditionally unlocks/closes the dedicated advisory connection on completion,
         exception, or cancellation (`KeyboardInterrupt` / `SystemExit`).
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
            direct_lock_url=direct_lock_url,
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

        active_handle = get_active_advisory_handle(job_name, owner_id)
        lock_mode = active_handle.mode if active_handle else "unknown"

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
            if not heartbeat_pipeline_lock(db, job_name, owner_id, ttl_minutes=lock_ttl_minutes):
                raise RuntimeError("Lost distributed pipeline lock ownership during market sync")

        refreshed_engines: List[str] = []
        should_refresh = (not dry_run) and (
            force_refresh or int(summary.get("new_prices_inserted") or 0) > 0
        )

        # Step 2: Downstream Research Engine Refreshes (only when new prices arrive or forced)
        if should_refresh and cp.get("run_status") != "FAILED":
            logger.info(
                "Refreshing downstream analytics engines (new_prices=%s, force=%s, lock_mode=%s)...",
                summary.get("new_prices_inserted"),
                force_refresh,
                lock_mode,
            )
            mkt_payload = compute_market_analytics(db)
            upsert_pipeline_artifact(db, "market_summary", mkt_payload, source_run_id=run_id)
            refreshed_engines.append("market_analytics")
            if not heartbeat_pipeline_lock(db, job_name, owner_id, ttl_minutes=lock_ttl_minutes):
                raise RuntimeError("Lost distributed pipeline lock ownership after market_analytics")

            macro_payload = load_macro_rates()
            upsert_pipeline_artifact(db, "macro_rates", macro_payload, source_run_id=run_id)

            run_fundamentals_persistence()
            refreshed_engines.append("fundamentals_and_shariah")
            if not heartbeat_pipeline_lock(db, job_name, owner_id, ttl_minutes=lock_ttl_minutes):
                raise RuntimeError("Lost distributed pipeline lock ownership after fundamentals_and_shariah")

            val_summary = run_valuation_pipeline()
            if isinstance(val_summary, dict):
                upsert_pipeline_artifact(db, "valuation_summary", val_summary, source_run_id=run_id)
            refreshed_engines.append("valuation_engine")
            if not heartbeat_pipeline_lock(db, job_name, owner_id, ttl_minutes=lock_ttl_minutes):
                raise RuntimeError("Lost distributed pipeline lock ownership after valuation_engine")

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
            "advisory_lock_mode": lock_mode,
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
            "advisory_lock_mode": lock_mode,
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
    except BaseException as cancel_exc:
        # Handle KeyboardInterrupt / SystemExit / asyncio.CancelledError cleanly
        logger.warning("Cloud sync pipeline cancelled/interrupted (run_id=%s, type=%s)", run_id, type(cancel_exc).__name__)
        try:
            db.rollback()
            if not dry_run and run_row is not None:
                r = db.query(PipelineRun).filter(PipelineRun.run_id == run_id).first()
                if r is not None:
                    r.status = "INTERRUPTED"
                    r.finished_at = _utcnow_naive()
                    r.error_message = f"Cancelled ({type(cancel_exc).__name__})"
                    db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        raise
    finally:
        if acquired:
            release_pipeline_lock(db, job_name, owner_id)
        db.close()
