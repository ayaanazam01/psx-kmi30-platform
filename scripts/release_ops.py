"""
Stage 11 Operational Release Utility:
- package          : Build deterministic, reproducible backend & frontend release archives + SHA-256 manifest
- verify-backups   : Independently verify integrity, FK cleanliness, and hashes of rollback SQLite backups
- compare-prod     : Compare local Release Candidate against live Vercel production endpoints
- post-deploy-check: Execute automated post-deployment verification suite against target API & SPA URLs
"""

from __future__ import annotations

import argparse
import fnmatch
import gzip
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

FROZEN_BENCHMARKS = {
    "data/golden_set/independent_frozen_blind_benchmark.json": "0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e",
    "data/golden_set/independent_frozen_ocr_extended_benchmark.json": "a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107",
}

RELEASE_DIR = ROOT_DIR / "release_artifacts" / "stage11_rc"


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_vercelignore() -> List[str]:
    ign = ROOT_DIR / ".vercelignore"
    if not ign.exists():
        return []
    return [
        ln.strip().replace("\\", "/")
        for ln in ign.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]


def _is_ignored(rel_posix: str, patterns: List[str]) -> bool:
    parts = rel_posix.split("/")
    for pat in patterns:
        if pat.endswith("/**"):
            prefix = pat[:-3].rstrip("/")
            if rel_posix == prefix or rel_posix.startswith(prefix + "/"):
                return True
        if fnmatch.fnmatch(rel_posix, pat):
            return True
        if any(fnmatch.fnmatch(p, pat) for p in parts):
            return True
        if rel_posix == pat or rel_posix.startswith(pat.rstrip("/") + "/"):
            return True
    return False


def _build_deterministic_targz(base_dir: Path, rel_files: List[Path], out_path: Path) -> Tuple[str, int, int]:
    """Create a bit-for-bit reproducible .tar.gz (sorted entries, zero mtime, fixed uid/gid)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw_bytes = 0
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0, compresslevel=6) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for rel in sorted(rel_files, key=lambda p: p.as_posix()):
                full = base_dir / rel
                data = full.read_bytes()
                raw_bytes += len(data)
                ti = tarfile.TarInfo(name=rel.as_posix())
                ti.size = len(data)
                ti.mtime = 0
                ti.uid = 0
                ti.gid = 0
                ti.uname = "root"
                ti.gname = "root"
                ti.mode = 0o644
                tar.addfile(ti, io.BytesIO(data))
    archive_bytes = buf.getvalue()
    out_path.write_bytes(archive_bytes)
    return hashlib.sha256(archive_bytes).hexdigest(), raw_bytes, len(archive_bytes)


def cmd_package() -> Dict[str, Any]:
    db_path = ROOT_DIR / "data" / "psx_kmi30.db"
    conn = sqlite3.connect(str(db_path))
    wal_res = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
    integrity = conn.execute("PRAGMA integrity_check").fetchall()
    fk_errors = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    stmt_counts = dict(
        conn.execute("SELECT validation_status, COUNT(*) FROM financial_statements GROUP BY validation_status").fetchall()
    )
    conn.close()
    assert integrity == [("ok",)], f"DB integrity failed: {integrity}"
    assert fk_errors == 0, f"DB FK errors: {fk_errors}"

    # Verify frozen Stage 8 benchmarks untouched
    bench_status = {}
    for rel, expected in FROZEN_BENCHMARKS.items():
        actual = file_sha256(ROOT_DIR / rel)
        assert actual == expected, f"Frozen benchmark drift in {rel}: {actual} != {expected}"
        bench_status[rel] = {"sha256": actual, "verified_unchanged": True}

    # Collect backend deployable files strictly honoring .vercelignore + excluding .vercel & *.md reports
    patterns = _load_vercelignore() + [
        ".vercel",
        ".vercel/**",
        "*.md",
        ".gitignore",
        ".vercelignore",
        "package.json",
        "package-lock.json",
    ]
    backend_files: List[Path] = []
    for p in ROOT_DIR.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT_DIR)
        rel_posix = rel.as_posix()
        if _is_ignored(rel_posix, patterns):
            continue
        backend_files.append(rel)

    backend_tar = RELEASE_DIR / "psx-kmi30-api-rc.tar.gz"
    b_sha1, b_raw, b_gz = _build_deterministic_targz(ROOT_DIR, backend_files, backend_tar)
    # Reproducibility check: second pass must yield identical SHA-256
    b_sha2, _, _ = _build_deterministic_targz(ROOT_DIR, backend_files, backend_tar)
    assert b_sha1 == b_sha2, "Backend archive is non-deterministic!"

    # Collect frontend dist + vercel.json
    fe_dir = ROOT_DIR / "frontend"
    dist_dir = fe_dir / "dist"
    assert dist_dir.exists() and (dist_dir / "index.html").exists(), "Run npm run build in frontend/ first!"
    fe_files = [p.relative_to(fe_dir) for p in dist_dir.rglob("*") if p.is_file()]
    if (fe_dir / "vercel.json").exists():
        fe_files.append(Path("vercel.json"))

    fe_tar = RELEASE_DIR / "psx-kmi30-frontend-rc.tar.gz"
    f_sha1, f_raw, f_gz = _build_deterministic_targz(fe_dir, fe_files, fe_tar)
    f_sha2, _, _ = _build_deterministic_targz(fe_dir, fe_files, fe_tar)
    assert f_sha1 == f_sha2, "Frontend archive is non-deterministic!"

    try:
        git_head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(ROOT_DIR), text=True).strip()
    except Exception:
        git_head = "unknown"

    key_assets = {}
    for rel in [
        "data/psx_kmi30.db",
        "data/raw/market/macro_rates.json",
        "data/raw/metadata/verified_corporate_actions.json",
        "data/raw/metadata/verified_shariah_disclosures.json",
        "data/processed/live_monitor_checkpoint.json",
        "data/processed/ml_experiment_results.json",
        "data/processed/valuation_summary.json",
        "frontend/vercel.json",
        "pyproject.toml",
        ".github/workflows/daily_psx_sync.yml",
    ]:
        fp = ROOT_DIR / rel
        if fp.exists():
            key_assets[rel] = {"bytes": fp.stat().st_size, "sha256": file_sha256(fp)}

    manifest = {
        "schema_version": "1.0.0",
        "release_candidate": "stage11-rc",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "git_head_sha": git_head,
        "db_wal_checkpoint": wal_res,
        "db_integrity": "ok",
        "db_fk_errors": fk_errors,
        "db_statement_counts": stmt_counts,
        "frozen_stage8_benchmarks": bench_status,
        "artifacts": {
            "backend": {
                "path": backend_tar.relative_to(ROOT_DIR).as_posix(),
                "file_count": len(backend_files),
                "uncompressed_bytes": b_raw,
                "uncompressed_mb": round(b_raw / 1048576, 2),
                "compressed_bytes": b_gz,
                "compressed_mb": round(b_gz / 1048576, 2),
                "sha256": b_sha1,
                "deterministic_reproducible": True,
            },
            "frontend": {
                "path": fe_tar.relative_to(ROOT_DIR).as_posix(),
                "file_count": len(fe_files),
                "uncompressed_bytes": f_raw,
                "uncompressed_mb": round(f_raw / 1048576, 2),
                "compressed_bytes": f_gz,
                "compressed_mb": round(f_gz / 1048576, 2),
                "sha256": f_sha1,
                "deterministic_reproducible": True,
            },
        },
        "key_assets": key_assets,
        "backend_manifest_files": sorted(p.as_posix() for p in backend_files),
        "frontend_manifest_files": sorted(p.as_posix() for p in fe_files),
    }
    m_path = RELEASE_DIR / "RELEASE_MANIFEST.json"
    m_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("release_candidate", "db_statement_counts", "artifacts", "frozen_stage8_benchmarks")}, indent=2))
    return manifest


def cmd_verify_backups() -> Dict[str, Any]:
    bak_dir = ROOT_DIR / "data" / "backups"
    targets = sorted(bak_dir.glob("psx_kmi30_pre_stage*.db"))
    results = []
    for p in targets:
        conn = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
        integ = conn.execute("PRAGMA integrity_check").fetchone()[0]
        fks = len(conn.execute("PRAGMA foreign_key_check").fetchall())
        ver = conn.execute("SELECT COUNT(*) FROM financial_statements WHERE validation_status='VERIFIED'").fetchone()[0]
        tot = conn.execute("SELECT COUNT(*) FROM financial_statements").fetchone()[0]
        obs = conn.execute("SELECT COUNT(*) FROM market_observations").fetchone()[0]
        conn.close()
        results.append(
            {
                "file": p.name,
                "bytes": p.stat().st_size,
                "mb": round(p.stat().st_size / 1048576, 2),
                "sha256": file_sha256(p),
                "integrity": integ,
                "fk_errors": fks,
                "statements_verified": ver,
                "statements_total": tot,
                "market_observations": obs,
                "rollback_ready": integ == "ok" and fks == 0 and ver > 0,
            }
        )
    out = {"backups_verified": len(results), "all_rollback_ready": all(r["rollback_ready"] for r in results), "backups": results}
    print(json.dumps(out, indent=2))
    return out


def _http_get_json(url: str, extra_headers: Dict[str, str] | None = None) -> Tuple[int, Dict[str, str], Any]:
    hdrs = {"User-Agent": "PSX-KMI30-ReleaseOps/1.0"}
    if extra_headers:
        hdrs.update(extra_headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=25) as r:
        body = r.read().decode("utf-8", errors="replace")
        res_hdrs = {k.lower(): v for k, v in r.headers.items()}
        try:
            return r.status, res_hdrs, json.loads(body)
        except Exception:
            return r.status, res_hdrs, body


def cmd_compare_prod() -> Dict[str, Any]:
    from fastapi.testclient import TestClient
    from backend.app.main import app

    client = TestClient(app)
    prod_api = "https://psx-kmi30-api.vercel.app"
    prod_spa = "https://psx-kmi30.vercel.app"

    _, prod_h_hdrs, prod_health = _http_get_json(f"{prod_api}/api/v1/health")
    rc_h_resp = client.get("/api/v1/health")
    rc_health = rc_h_resp.json()
    rc_h_hdrs = {k.lower(): v for k, v in rc_h_resp.headers.items()}

    _, _, prod_ml = _http_get_json(f"{prod_api}/api/v1/ml/experiments")
    rc_ml = client.get("/api/v1/ml/experiments").json()

    _, _, prod_sh = _http_get_json(f"{prod_api}/api/v1/shariah")
    rc_sh = client.get("/api/v1/shariah").json()

    _, prod_spa_hdrs, _ = _http_get_json(prod_spa)

    tickers = ["AIRLINK", "DGKC", "FCCL", "FFL", "GAL", "GHNI", "LUCK", "NRL", "OGDC", "PSO", "SSGC"]
    val_diffs = []
    for t in tickers:
        _, _, pv = _http_get_json(f"{prod_api}/api/v1/valuation/{t}")
        rv = client.get(f"/api/v1/valuation/{t}").json()
        val_diffs.append(
            {
                "ticker": t,
                "prod_period": pv.get("base_period"),
                "rc_period": rv.get("base_period"),
                "prod_fv": pv.get("fair_value"),
                "rc_fv": rv.get("fair_value"),
                "prod_wacc": pv.get("wacc"),
                "rc_wacc": rv.get("wacc"),
                "prod_readiness": (pv.get("trade_readiness") or {}).get("status"),
                "rc_readiness": (rv.get("trade_readiness") or {}).get("status"),
                "prod_rf_provenance": bool(pv.get("macro_provenance")),
                "rc_rf_provenance": bool(rv.get("macro_provenance")),
            }
        )

    sec_keys = [
        "x-content-type-options",
        "x-frame-options",
        "content-security-policy",
        "strict-transport-security",
        "referrer-policy",
        "permissions-policy",
        "x-ratelimit-limit",
    ]
    comp = {
        "compared_at_utc": datetime.now(timezone.utc).isoformat(),
        "health": {
            "prod_db_sha256": prod_health.get("db_sha256"),
            "rc_db_sha256": rc_health.get("db_sha256"),
            "prod_db_size_mb": prod_health.get("db_size_mb"),
            "rc_db_size_mb": rc_health.get("db_size_mb"),
            "prod_verified": prod_health.get("statements_verified"),
            "rc_verified": rc_health.get("statements_verified"),
            "prod_review_required": prod_health.get("statements_review_required"),
            "rc_review_required": rc_health.get("statements_review_required"),
            "prod_rejected": prod_health.get("statements_rejected"),
            "rc_rejected": rc_health.get("statements_rejected"),
            "prod_environment": prod_health.get("environment"),
            "rc_environment_on_vercel": "production",
            "prod_has_live_monitor": "live_monitor" in prod_health,
            "rc_has_live_monitor": "live_monitor" in rc_health,
        },
        "security_headers_api": {k: {"prod": prod_h_hdrs.get(k), "rc": rc_h_hdrs.get(k)} for k in sec_keys},
        "security_headers_spa_prod": {k: prod_spa_hdrs.get(k) for k in sec_keys},
        "ml_status": {
            "prod": prod_ml.get("ml_promotion_status"),
            "rc": rc_ml.get("ml_promotion_status"),
        },
        "shariah_classification_summary": {
            "prod": prod_sh.get("classification_summary"),
            "rc": rc_sh.get("classification_summary"),
        },
        "valuations": val_diffs,
    }
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    (RELEASE_DIR / "prod_vs_rc_comparison.json").write_text(json.dumps(comp, indent=2), encoding="utf-8")
    print(json.dumps(comp, indent=2))
    return comp


def cmd_post_deploy_check(api_url: str, spa_url: str, expected_db_sha: str | None = None) -> int:
    api_url = api_url.rstrip("/")
    spa_url = spa_url.rstrip("/")
    checks: List[Tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str) -> None:
        checks.append((name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

    # 1. Health + DB SHA + Security Headers
    st, hdrs, health = _http_get_json(f"{api_url}/api/v1/health")
    rec("API Health 200", st == 200 and health.get("database") == "healthy", f"status={st}, db={health.get('database')}, env={health.get('environment')}")
    if expected_db_sha:
        rec("DB SHA-256 Parity", health.get("db_sha256") == expected_db_sha, f"got={health.get('db_sha256')} expected={expected_db_sha}")
    rec("API Security & Rate-Limit Headers", all(k in hdrs for k in ("x-content-type-options", "x-frame-options", "content-security-policy", "x-ratelimit-limit")), f"present={[k for k in ('x-content-type-options','x-frame-options','content-security-policy','x-ratelimit-limit') if k in hdrs]}")

    # 2. CORS blocks unauthorized origin
    _, bad_cors_hdrs, _ = _http_get_json(f"{api_url}/api/v1/health", {"Origin": "https://evil-attacker.vercel.app"})
    rec("CORS Rejects Evil Origin", "access-control-allow-origin" not in bad_cors_hdrs, f"acao={bad_cors_hdrs.get('access-control-allow-origin')}")

    # 3. Screener 30 stocks + PSO WACC >= 13.85% + ML DISABLED
    _, _, scr = _http_get_json(f"{api_url}/api/v1/screener")
    rec("Screener 30 Constituents", len(scr.get("results", [])) == 30, f"count={len(scr.get('results', []))}")

    _, _, pso = _http_get_json(f"{api_url}/api/v1/valuation/PSO")
    rec("PSO Sovereign WACC Floor & Rf Provenance", (pso.get("wacc") or 0) >= 0.1384 and bool(pso.get("macro_provenance")), f"wacc={pso.get('wacc')}, fv={pso.get('fair_value')}, rf_prov={bool(pso.get('macro_provenance'))}")

    _, _, ml = _http_get_json(f"{api_url}/api/v1/ml/experiments")
    rec("ML Honesty Gate DISABLED", ml.get("ml_promotion_status") == "DISABLED", f"status={ml.get('ml_promotion_status')}")

    _, _, sh = _http_get_json(f"{api_url}/api/v1/shariah")
    rec("Shariah Provenance Classification", bool(sh.get("classification_summary")), f"summary={sh.get('classification_summary')}")

    # 4. Frontend SPA 200 + CSP
    st_spa, spa_hdrs, _ = _http_get_json(spa_url)
    rec("Frontend SPA 200 + Security Headers", st_spa == 200 and "x-frame-options" in spa_hdrs and "content-security-policy" in spa_hdrs, f"status={st_spa}, csp={'content-security-policy' in spa_hdrs}")

    failed = [c for c in checks if not c[1]]
    print(f"\nPOST-DEPLOY CHECK SUMMARY: {len(checks) - len(failed)}/{len(checks)} PASSED")
    return 0 if not failed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PSX KMI-30 Stage 11 Release Operations")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("package")
    sub.add_parser("verify-backups")
    sub.add_parser("compare-prod")
    p_chk = sub.add_parser("post-deploy-check")
    p_chk.add_argument("--api-url", required=True)
    p_chk.add_argument("--spa-url", required=True)
    p_chk.add_argument("--expected-db-sha", default=None)
    args = parser.parse_args()

    if args.cmd == "package":
        cmd_package()
    elif args.cmd == "verify-backups":
        cmd_verify_backups()
    elif args.cmd == "compare-prod":
        cmd_compare_prod()
    elif args.cmd == "post-deploy-check":
        sys.exit(cmd_post_deploy_check(args.api_url, args.spa_url, args.expected_db_sha))
