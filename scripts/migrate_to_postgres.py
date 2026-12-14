"""
Stage 11.2: Reproducible SQLite -> PostgreSQL Migration, Integrity Verification,
30-Company Calculation Parity Comparator, and PostgreSQL Backup/Restore Utility.

Subcommands:
  migrate    : Migrate full Stage 11 SQLite database (read-only source) into PostgreSQL + seed pipeline_artifacts
  verify     : Validate row counts, PK ranges, FK integrity, and aggregate financial totals between SQLite & PostgreSQL
  parity     : Boot FastAPI against SQLite & PostgreSQL and compare key endpoints + all 30 company valuations/ratios
  backup-pg  : Create a verified PostgreSQL backup archive via pg_dump (custom format)
  restore-pg : Restore a PostgreSQL backup into a target verification database via pg_restore
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.core import (
    Base,
    PipelineArtifact,
    PipelineRun,
    ensure_phase7_schema,
    mask_database_url,
    normalize_database_url,
)
from backend.app.services.cloud_worker import seed_processed_artifacts_to_db

# Strict topological order (parents before children) preserving all FK constraints
MIGRATION_TABLES: List[str] = [
    "sectors",
    "companies",
    "index_memberships",
    "financial_statements",
    "financial_line_items",
    "fundamental_metrics",
    "shariah_screenings",
    "market_observations",
    "corporate_actions",
    "valuation_runs",
    "factor_scores",
    "ml_experiment_runs",
    "data_quality_issues",
    "ingestion_logs",
    "statement_audit_log",
]

FROZEN_BENCHMARKS = {
    "data/golden_set/independent_frozen_blind_benchmark.json": "0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e",
    "data/golden_set/independent_frozen_ocr_extended_benchmark.json": "a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107",
}


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _coerce_row(row_dict: Dict[str, Any], table_obj) -> Dict[str, Any]:
    """Coerce SQLite dynamic affinities (0/1 bools, ISO date/datetime strings) into strict PostgreSQL types."""
    out: Dict[str, Any] = {}
    for col in table_obj.columns:
        name = col.name
        if name not in row_dict:
            continue
        val = row_dict[name]
        if val is None:
            out[name] = None
            continue
        type_name = type(col.type).__name__.upper()
        if "BOOL" in type_name:
            out[name] = bool(int(val)) if isinstance(val, (int, float, str)) else bool(val)
        elif type_name == "DATE":
            if isinstance(val, str):
                out[name] = date.fromisoformat(val[:10])
            else:
                out[name] = val
        elif "DATETIME" in type_name or "TIMESTAMP" in type_name:
            if isinstance(val, str):
                s = val.replace("Z", "+00:00").replace(" ", "T")
                try:
                    dt_val = datetime.fromisoformat(s)
                    out[name] = dt_val.replace(tzinfo=None)
                except Exception:
                    out[name] = datetime.fromisoformat(s[:19])
            else:
                out[name] = val
        elif "INT" in type_name:
            out[name] = int(val)
        elif "FLOAT" in type_name or "NUMERIC" in type_name:
            fval = float(val)
            out[name] = None if (math.isnan(fval) or math.isinf(fval)) else fval
        else:
            out[name] = str(val)
    return out


def _open_sqlite_readonly(sqlite_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{sqlite_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def cmd_migrate(
    sqlite_path: Path,
    target_url: str,
    *,
    truncate: bool = False,
    batch_size: int = 2000,
    run_alembic: bool = True,
) -> Dict[str, Any]:
    if not sqlite_path.exists():
        raise FileNotFoundError(f"Source SQLite DB not found: {sqlite_path}")

    source_sha_before = _file_sha256(sqlite_path)
    norm_target = normalize_database_url(target_url, enforce_tls=True)
    print(f"[MIGRATE] Source SQLite : {sqlite_path} (SHA-256: {source_sha_before[:16]}...)")
    print(f"[MIGRATE] Target DB     : {mask_database_url(norm_target)}")

    if run_alembic:
        env = os.environ.copy()
        env["DATABASE_URL_DIRECT"] = norm_target
        env["DATABASE_URL"] = norm_target
        env["PYTHONPATH"] = str(ROOT_DIR)
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=str(ROOT_DIR),
            env=env,
            check=True,
        )

    pg_engine = create_engine(norm_target, pool_pre_ping=True)
    ensure_phase7_schema(pg_engine)

    src_conn = _open_sqlite_readonly(sqlite_path)
    src_tables = {
        r[0] for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }

    migrated_counts: Dict[str, int] = {}
    try:
        with pg_engine.begin() as pg_conn:
            if truncate:
                if pg_engine.dialect.name == "postgresql":
                    rev_list = ", ".join(MIGRATION_TABLES + ["pipeline_artifacts", "pipeline_runs", "pipeline_locks"])
                    pg_conn.exec_driver_sql(f"TRUNCATE TABLE {rev_list} RESTART IDENTITY CASCADE")
                else:
                    for tname in reversed(MIGRATION_TABLES + ["pipeline_artifacts", "pipeline_runs", "pipeline_locks"]):
                        pg_conn.exec_driver_sql(f"DELETE FROM {tname}")

            for tname in MIGRATION_TABLES:
                if tname not in src_tables:
                    migrated_counts[tname] = 0
                    continue
                table_obj = Base.metadata.tables[tname]
                valid_cols = {c.name for c in table_obj.columns}
                src_cols = [
                    r["name"]
                    for r in src_conn.execute(f"PRAGMA table_info({tname})").fetchall()
                    if r["name"] in valid_cols
                ]
                col_sql = ", ".join(src_cols)
                cursor = src_conn.execute(f"SELECT {col_sql} FROM {tname} ORDER BY id ASC")
                total_t = 0
                while True:
                    rows = cursor.fetchmany(batch_size)
                    if not rows:
                        break
                    payload = [_coerce_row(dict(r), table_obj) for r in rows]
                    pg_conn.execute(table_obj.insert(), payload)
                    total_t += len(payload)
                migrated_counts[tname] = total_t

                # Synchronize PostgreSQL SERIAL sequences after explicit PK preservation
                if pg_engine.dialect.name == "postgresql" and "id" in valid_cols:
                    pg_conn.execute(
                        text(
                            f"SELECT setval(pg_get_serial_sequence('{tname}', 'id'), "
                            f"COALESCE((SELECT MAX(id) FROM {tname}), 1), "
                            f"(SELECT COUNT(*) > 0 FROM {tname}))"
                        )
                    )
                print(f"  [OK] {tname:25s}: {total_t:7d} rows migrated")

        # Seed processed JSON artifacts & initial migration PipelineRun into target DB
        PGSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
        sess = PGSession()
        try:
            run_id = f"migration_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
            seeded_artifacts = seed_processed_artifacts_to_db(sess, source_run_id=run_id)
            max_px_dt = sess.execute(text("SELECT MAX(observation_date) FROM market_observations")).scalar()
            if isinstance(max_px_dt, str):
                max_px_dt = date.fromisoformat(max_px_dt[:10])
            now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
            sess.add(
                PipelineRun(
                    run_id=run_id,
                    job_name="sqlite_to_postgres_migration",
                    trigger_source="stage11_2_migration",
                    status="SUCCESS",
                    started_at=now_naive,
                    finished_at=now_naive,
                    tickers_targeted=30,
                    tickers_succeeded=30,
                    tickers_failed=0,
                    new_prices_inserted=0,
                    duplicates_prevented=0,
                    new_filings_pending_count=0,
                    alerts_count=0,
                    latest_price_date=max_px_dt,
                    summary_json=json.dumps({
                        "source_sqlite_sha256": source_sha_before,
                        "migrated_tables": migrated_counts,
                        "seeded_artifacts": seeded_artifacts,
                    }),
                )
            )
            sess.commit()
        finally:
            sess.close()
    finally:
        src_conn.close()
        pg_engine.dispose()

    source_sha_after = _file_sha256(sqlite_path)
    assert source_sha_before == source_sha_after, "CRITICAL: Source SQLite DB was modified during migration!"

    report = {
        "status": "MIGRATED",
        "source_sqlite_sha256": source_sha_before,
        "source_sqlite_untouched": True,
        "target_db": mask_database_url(norm_target),
        "migrated_counts": migrated_counts,
        "total_rows_migrated": sum(migrated_counts.values()),
        "seeded_artifacts": seeded_artifacts,
    }
    print(json.dumps(report, indent=2))
    return report


def cmd_verify(sqlite_path: Path, target_url: str) -> Dict[str, Any]:
    """Independently compare row counts, PK bounds, FK integrity, status breakdowns, and financial totals."""
    norm_target = normalize_database_url(target_url, enforce_tls=True)
    src_engine = create_engine(f"sqlite:///{sqlite_path.as_posix()}")
    tgt_engine = create_engine(norm_target, pool_pre_ping=True)

    table_checks: Dict[str, Any] = {}
    mismatches: List[str] = []

    with src_engine.connect() as sc, tgt_engine.connect() as tc:
        for tname in MIGRATION_TABLES:
            s_row = sc.execute(text(f"SELECT COUNT(*), MIN(id), MAX(id) FROM {tname}")).fetchone()
            t_row = tc.execute(text(f"SELECT COUNT(*), MIN(id), MAX(id) FROM {tname}")).fetchone()
            ok = tuple(s_row) == tuple(t_row)
            table_checks[tname] = {
                "sqlite": {"count": s_row[0], "min_id": s_row[1], "max_id": s_row[2]},
                "target": {"count": t_row[0], "min_id": t_row[1], "max_id": t_row[2]},
                "match": ok,
            }
            if not ok:
                mismatches.append(f"Table {tname} mismatch: sqlite={s_row} vs target={t_row}")

        # Aggregate financial & market integrity checks
        agg_queries = {
            "verified_statements": "SELECT COUNT(*) FROM financial_statements WHERE validation_status='VERIFIED'",
            "review_statements": "SELECT COUNT(*) FROM financial_statements WHERE validation_status='REVIEW_REQUIRED'",
            "rejected_statements": "SELECT COUNT(*) FROM financial_statements WHERE validation_status='REJECTED'",
            "sum_line_items_normalized_pkr": "SELECT ROUND(CAST(SUM(normalized_value_pkr) AS NUMERIC), 2) FROM financial_line_items",
            "sum_market_close_pkr": "SELECT ROUND(CAST(SUM(close_price_pkr) AS NUMERIC), 2) FROM market_observations",
            "sum_valuation_intrinsic_pkr": "SELECT ROUND(CAST(SUM(intrinsic_value_pkr) AS NUMERIC), 2) FROM valuation_runs",
            "max_price_date": "SELECT MAX(observation_date) FROM market_observations",
            "shariah_compliant_rows": "SELECT COUNT(*) FROM shariah_screenings WHERE is_compliant = TRUE",
            "ml_beats_baseline_rows": "SELECT COUNT(*) FROM ml_experiment_runs WHERE beats_baseline = TRUE",
        }
        agg_checks: Dict[str, Any] = {}
        for k, sql in agg_queries.items():
            if "SUM(" in sql:
                s_sql = sql.replace("CAST(", "").replace(" AS NUMERIC)", "")
                s_val = sc.execute(text(s_sql)).scalar()
                t_val = float(tc.execute(text(sql)).scalar() or 0.0)
                s_val_f = float(s_val or 0.0)
                rel_diff = abs(s_val_f - t_val) / max(1.0, abs(s_val_f))
                ok = rel_diff <= 1e-9
                agg_checks[k] = {"sqlite": s_val_f, "target": t_val, "rel_diff": rel_diff, "match": ok}
            else:
                s_sql = sql.replace("= TRUE", "= 1")
                s_val = sc.execute(text(s_sql)).scalar()
                t_val = tc.execute(text(sql)).scalar()
                ok = str(s_val) == str(t_val)
                agg_checks[k] = {"sqlite": str(s_val), "target": str(t_val), "match": ok}
            if not ok:
                mismatches.append(f"Aggregate {k} mismatch: {agg_checks[k]}")

        # Foreign-key orphan checks on target PostgreSQL
        fk_checks = {
            "orphan_statements": "SELECT COUNT(*) FROM financial_statements fs LEFT JOIN companies c ON fs.company_id=c.id WHERE c.id IS NULL",
            "orphan_line_items": "SELECT COUNT(*) FROM financial_line_items li LEFT JOIN financial_statements fs ON li.statement_id=fs.id WHERE fs.id IS NULL",
            "orphan_metrics": "SELECT COUNT(*) FROM fundamental_metrics fm LEFT JOIN companies c ON fm.company_id=c.id WHERE c.id IS NULL",
            "orphan_observations": "SELECT COUNT(*) FROM market_observations mo LEFT JOIN companies c ON mo.company_id=c.id WHERE c.id IS NULL",
            "orphan_valuations": "SELECT COUNT(*) FROM valuation_runs vr LEFT JOIN companies c ON vr.company_id=c.id WHERE c.id IS NULL",
            "orphan_shariah": "SELECT COUNT(*) FROM shariah_screenings ss LEFT JOIN companies c ON ss.company_id=c.id WHERE c.id IS NULL",
            "orphan_audit_logs": "SELECT COUNT(*) FROM statement_audit_log sal LEFT JOIN companies c ON sal.company_id=c.id WHERE c.id IS NULL",
        }
        fk_results = {k: int(tc.execute(text(sql)).scalar() or 0) for k, sql in fk_checks.items()}
        for k, cnt in fk_results.items():
            if cnt > 0:
                mismatches.append(f"FK orphan error in {k}: {cnt}")

        artifact_count = int(tc.execute(text("SELECT COUNT(*) FROM pipeline_artifacts")).scalar() or 0)
        run_count = int(tc.execute(text("SELECT COUNT(*) FROM pipeline_runs")).scalar() or 0)

    src_engine.dispose()
    tgt_engine.dispose()

    bench_ok = {rel: (_file_sha256(ROOT_DIR / rel) == exp) for rel, exp in FROZEN_BENCHMARKS.items()}
    if not all(bench_ok.values()):
        mismatches.append(f"Frozen benchmark drift: {bench_ok}")

    report = {
        "verified": len(mismatches) == 0,
        "target_db": mask_database_url(norm_target),
        "tables_checked": len(table_checks),
        "tables_matched": sum(1 for v in table_checks.values() if v["match"]),
        "table_checks": table_checks,
        "aggregate_checks": agg_checks,
        "fk_orphan_checks": fk_results,
        "pipeline_artifacts_count": artifact_count,
        "pipeline_runs_count": run_count,
        "frozen_stage8_benchmarks_unchanged": bench_ok,
        "mismatches": mismatches,
    }
    print(json.dumps(report, indent=2))
    return report


def _run_api_snapshot_subprocess(db_url: str, extra_env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env.pop("DATABASE_URL_POOLED", None)
    env.pop("POSTGRES_URL", None)
    env["PYTHONPATH"] = str(ROOT_DIR)
    if extra_env:
        env.update(extra_env)

    code = r"""
import json
from fastapi.testclient import TestClient
from backend.app.main import app, reset_rate_limiter

reset_rate_limiter()
c = TestClient(app)

health = c.get("/api/v1/health").json()
dash = c.get("/api/v1/universe/dashboard").json()
scr = c.get("/api/v1/screener").json()
sh = c.get("/api/v1/shariah").json()
sec = c.get("/api/v1/sectors").json()
ml = c.get("/api/v1/ml/experiments").json()

tickers = sorted([r["ticker"] for r in scr.get("results", [])])
valuations = {}
ratios = {}
for t in tickers:
    v = c.get(f"/api/v1/valuation/{t}").json()
    valuations[t] = {
        "available": v.get("available"),
        "valuation_status": v.get("valuation_status"),
        "base_period": v.get("base_period"),
        "basis": v.get("basis"),
        "fair_value": v.get("fair_value"),
        "current_price": v.get("current_price"),
        "upside_pct": v.get("upside_pct"),
        "margin_of_safety": v.get("margin_of_safety"),
        "wacc": v.get("wacc"),
        "cost_of_equity": v.get("cost_of_equity"),
        "classification": v.get("classification"),
        "circular_debt_haircut_per_share": v.get("circular_debt_haircut_per_share"),
        "valuation_divergence_warning": v.get("valuation_divergence_warning"),
        "trade_readiness_status": (v.get("trade_readiness") or {}).get("status"),
    }
    r_resp = c.get(f"/api/v1/ratios/{t}").json()
    latest_fy = max(r_resp.get("fiscal_years") or [0])
    ratios[t] = {
        "basis": r_resp.get("basis"),
        "latest_fy": latest_fy,
        "ttm_available": bool(r_resp.get("ttm")),
        "ttm_revenue": (r_resp.get("ttm") or {}).get("revenue"),
        "ttm_pat": (r_resp.get("ttm") or {}).get("net_profit"),
        "metric_count": sum(len(v_list) for v_list in (r_resp.get("categories") or {}).values()),
    }

print(json.dumps({
    "db_backend": health.get("db_backend"),
    "statements_verified": health.get("statements_verified"),
    "statements_total": health.get("statements_total"),
    "newest_price_date": health.get("newest_price_date"),
    "dashboard_mcap": dash.get("total_market_cap_pkr"),
    "dashboard_trade_ready": (dash.get("trade_readiness_summary") or {}).get("trade_ready_tickers"),
    "screener_count": len(scr.get("results", [])),
    "screener_top5": [(x["ticker"], x["composite_score"], x["kmi30_rank"]) for x in scr.get("results", [])[:5]],
    "shariah_summary": sh.get("classification_summary"),
    "sectors_count": len(sec.get("sectors", [])),
    "ml_status": ml.get("ml_promotion_status"),
    "ml_any_beats": ml.get("any_model_beats_baseline"),
    "valuations": valuations,
    "ratios": ratios,
}))
"""
    out = subprocess.check_output([sys.executable, "-c", code], cwd=str(ROOT_DIR), env=env, text=True)
    return json.loads(out)


def cmd_parity(sqlite_path: Path, target_url: str) -> Dict[str, Any]:
    """Compare full FastAPI responses across SQLite and PostgreSQL for all 30 KMI-30 companies."""
    norm_target = normalize_database_url(target_url, enforce_tls=True)
    sq_snap = _run_api_snapshot_subprocess(f"sqlite:///{sqlite_path.as_posix()}")
    pg_snap = _run_api_snapshot_subprocess(norm_target)

    diffs: List[Dict[str, Any]] = []
    for top_key in (
        "statements_verified",
        "statements_total",
        "newest_price_date",
        "dashboard_mcap",
        "dashboard_trade_ready",
        "screener_count",
        "screener_top5",
        "shariah_summary",
        "sectors_count",
        "ml_status",
        "ml_any_beats",
    ):
        if sq_snap.get(top_key) != pg_snap.get(top_key):
            diffs.append({"scope": top_key, "sqlite": sq_snap.get(top_key), "postgres": pg_snap.get(top_key)})

    all_tickers = sorted(set(sq_snap["valuations"].keys()) | set(pg_snap["valuations"].keys()))
    val_matched = 0
    ratio_matched = 0
    for t in all_tickers:
        sv = sq_snap["valuations"].get(t)
        pv = pg_snap["valuations"].get(t)
        if sv == pv:
            val_matched += 1
        else:
            diffs.append({"scope": f"valuation:{t}", "sqlite": sv, "postgres": pv})

        sr = sq_snap["ratios"].get(t)
        pr = pg_snap["ratios"].get(t)
        if sr == pr:
            ratio_matched += 1
        else:
            diffs.append({"scope": f"ratios:{t}", "sqlite": sr, "postgres": pr})

    report = {
        "parity_exact": len(diffs) == 0,
        "sqlite_backend": sq_snap.get("db_backend"),
        "postgres_backend": pg_snap.get("db_backend"),
        "companies_compared": len(all_tickers),
        "valuations_exact_match": f"{val_matched}/{len(all_tickers)}",
        "ratios_exact_match": f"{ratio_matched}/{len(all_tickers)}",
        "trade_ready_tickers": pg_snap.get("dashboard_trade_ready"),
        "shariah_summary": pg_snap.get("shariah_summary"),
        "ml_status": pg_snap.get("ml_status"),
        "discrepancies": diffs,
    }
    print(json.dumps(report, indent=2))
    return report


def _to_libpq_dsn(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://").replace("postgresql+psycopg2://", "postgresql://")


def _libpq_env(url: str) -> Dict[str, str]:
    """Build libpq environment variables without placing credentials on the CLI."""
    from urllib.parse import parse_qs, unquote, urlparse

    dsn = _to_libpq_dsn(normalize_database_url(url, enforce_tls=False))
    parsed = urlparse(dsn)
    env = os.environ.copy()
    if parsed.hostname:
        env["PGHOST"] = parsed.hostname
    if parsed.port:
        env["PGPORT"] = str(parsed.port)
    if parsed.username:
        env["PGUSER"] = unquote(parsed.username)
    if parsed.password:
        env["PGPASSWORD"] = unquote(parsed.password)
    db_name = (parsed.path or "").lstrip("/")
    if db_name:
        env["PGDATABASE"] = unquote(db_name)
    qs = parse_qs(parsed.query)
    if qs.get("sslmode"):
        env["PGSSLMODE"] = qs["sslmode"][0]
    return env


def cmd_backup_pg(target_url: str, out_path: Path, pg_bin_dir: Optional[Path] = None) -> Dict[str, Any]:
    pg_dump = str((pg_bin_dir / "pg_dump.exe") if pg_bin_dir else (shutil.which("pg_dump") or "pg_dump"))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    env = _libpq_env(target_url)
    proc = subprocess.run(
        [pg_dump, "--format=custom", "--no-owner", "--no-privileges", "-f", str(out_path)],
        env=env,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"pg_dump failed for {mask_database_url(target_url)} (exit {proc.returncode}): "
            f"{(proc.stderr or proc.stdout or '').strip()}"
        )
    sha = _file_sha256(out_path)
    res = {"backup_file": str(out_path), "bytes": out_path.stat().st_size, "sha256": sha}
    print(json.dumps(res, indent=2))
    return res


def cmd_restore_pg(target_url: str, in_path: Path, pg_bin_dir: Optional[Path] = None) -> Dict[str, Any]:
    pg_restore = str((pg_bin_dir / "pg_restore.exe") if pg_bin_dir else (shutil.which("pg_restore") or "pg_restore"))
    env = _libpq_env(target_url)
    dbname = env.get("PGDATABASE", "postgres")
    proc = subprocess.run(
        [pg_restore, "--clean", "--if-exists", "--no-owner", "--no-privileges", "-d", dbname, str(in_path)],
        env=env,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"pg_restore failed for {mask_database_url(target_url)} (exit {proc.returncode}): "
            f"{(proc.stderr or proc.stdout or '').strip()}"
        )
    eng = create_engine(normalize_database_url(target_url, enforce_tls=False))
    with eng.connect() as conn:
        comps = int(conn.execute(text("SELECT COUNT(*) FROM companies")).scalar() or 0)
        ver = int(conn.execute(text("SELECT COUNT(*) FROM financial_statements WHERE validation_status='VERIFIED'")).scalar() or 0)
        obs = int(conn.execute(text("SELECT COUNT(*) FROM market_observations")).scalar() or 0)
        arts = int(conn.execute(text("SELECT COUNT(*) FROM pipeline_artifacts")).scalar() or 0)
    eng.dispose()
    res = {
        "restored_from": str(in_path),
        "target_db": mask_database_url(target_url),
        "companies": comps,
        "verified_statements": ver,
        "market_observations": obs,
        "pipeline_artifacts": arts,
        "restore_verified": comps == 30 and ver > 0 and obs > 0,
    }
    print(json.dumps(res, indent=2))
    return res


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PSX KMI-30 Stage 11.2 SQLite -> PostgreSQL Migration Utility")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_mig = sub.add_parser("migrate")
    p_mig.add_argument("--source", default=str(ROOT_DIR / "data/psx_kmi30.db"))
    p_mig.add_argument("--target", default=os.environ.get("DATABASE_URL_DIRECT") or os.environ.get("DATABASE_URL", ""))
    p_mig.add_argument("--truncate", action="store_true")
    p_mig.add_argument("--skip-alembic", action="store_true")

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--source", default=str(ROOT_DIR / "data/psx_kmi30.db"))
    p_ver.add_argument("--target", default=os.environ.get("DATABASE_URL_DIRECT") or os.environ.get("DATABASE_URL", ""))

    p_par = sub.add_parser("parity")
    p_par.add_argument("--source", default=str(ROOT_DIR / "data/psx_kmi30.db"))
    p_par.add_argument("--target", default=os.environ.get("DATABASE_URL_DIRECT") or os.environ.get("DATABASE_URL", ""))

    p_bak = sub.add_parser("backup-pg")
    p_bak.add_argument("--target", required=True)
    p_bak.add_argument("--out", required=True)
    p_bak.add_argument("--pg-bin", default=None)

    p_res = sub.add_parser("restore-pg")
    p_res.add_argument("--target", required=True)
    p_res.add_argument("--in", dest="in_file", required=True)
    p_res.add_argument("--pg-bin", default=None)

    args = parser.parse_args()
    if args.cmd == "migrate":
        if not args.target:
            parser.error("Provide --target PostgreSQL URL or set DATABASE_URL_DIRECT / DATABASE_URL")
        cmd_migrate(Path(args.source), args.target, truncate=args.truncate, run_alembic=not args.skip_alembic)
    elif args.cmd == "verify":
        rep = cmd_verify(Path(args.source), args.target)
        sys.exit(0 if rep["verified"] else 1)
    elif args.cmd == "parity":
        rep = cmd_parity(Path(args.source), args.target)
        sys.exit(0 if rep["parity_exact"] else 1)
    elif args.cmd == "backup-pg":
        cmd_backup_pg(args.target, Path(args.out), Path(args.pg_bin) if args.pg_bin else None)
    elif args.cmd == "restore-pg":
        rep = cmd_restore_pg(args.target, Path(args.in_file), Path(args.pg_bin) if args.pg_bin else None)
        sys.exit(0 if rep["restore_verified"] else 1)
