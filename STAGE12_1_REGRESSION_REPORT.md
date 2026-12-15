# STAGE 12.1: REGRESSION, DATA INTEGRITY & STAGING VERIFICATION REPORT

**Date (UTC / PKT):** `2026-12-15T20:05:00Z` (`2026-12-16T01:05:00+05:00` PKT)  
**Branch:** `stage11.3-cloud-staging`  
**Production Impact:** **NONE** *(Production deployments, DB, env vars, WAF drafts, and `main` verified 100% untouched)*

---

## 1. Automated Test Suite Results (Zero Failures)

| Suite | Command | Result | Coverage Notes |
|---|---|---|---|
| **Backend Pytest** | `py -m pytest -q backend/tests/` | **`191 passed, 0 failed` (`18.34s`)** | Up from `187/188` (`+3` new Stage 12.1 suites: B2 redaction/CORS, B5 PG direct advisory lock/PgBouncer/recovery/cancellation, deterministic dual-source quote validation; Stage 10 test fixed cleanly). |
| **Frontend Vitest** | `npx.cmd vitest run` | **`9 passed, 0 failed` (`2.74s`)** | Up from `8/8` (`+1` React Router v7 API & trailing-slash `matchPath` regression test). |
| **Frontend TypeScript** | `npx.cmd tsc --noEmit` | **`0 errors`** | Clean strict TS compilation against React Router v7 + Vite 6. |
| **Frontend Production Build** | `npm.cmd run build` | **`0 errors` (`9.57s`)** | `vite 6.4.6` → `dist/assets/index-ClJnO5eA.js` (`867.86 kB` / `246.12 kB` gzip). |
| **Frontend Security Audit** | `npm.cmd audit --json` | **`0 vulnerabilities`** (`0 crit / 0 high / 0 mod / 0 low`) | All `19` Stage 12.0 Dependabot advisories remediated in lockfile. |

---

## 2. Live Staging Neon PG 18.7 & Existing Preview Environment Verification

### 2.1 Remediated Stage 12.1 FastAPI App Against Real Staging Neon PG 18.7 (`VERCEL=1 NullPool`)

| Check | Live Verified Output (Staging Neon `sin1`) | Status |
|---|---|---|
| **Health Endpoint (`/api/v1/health`)** | `HTTP 200`, `db_backend: "postgresql"`, `db_pool_mode: "nullpool_serverless"`, `db_server_version: "18.7"`, `statements_verified: 3021`, `newest_price_date: "2026-12-15"` | **PASS** |
| **System Status Redaction (`/api/v1/system/status`)** | `HTTP 200`, `has_database_url_key: false`, `service_health: "online"`, `database_status: "healthy"`, `db_server_version: "18.7"`, `db_tls_enforced: true`, **`sensitive_leaks: []`** | **PASS** |
| **Explicit CORS Enforcement** | Allowed: `psx-kmi30.vercel.app`, `undervalued-stock-prediction.vercel.app`, `psx-kmi30-1esit4xyv-ranaayaanazam2005-1245.vercel.app`. Rejected (`null`): `psx-kmi30-evil.vercel.app`, `evil-attacker.vercel.app`. | **PASS** |
| **All 30 KMI-30 Companies Accessible** | `companies_30_accessible: 30`, `valuations_valid_30: 30` (`30/30` non-null fair values & screener rows) | **PASS** |
| **All 7 Cloud Analytics Engines / Artifacts** | All **`8/8`** `pipeline_artifacts` persisted in Neon (`ingestion_summary`, `live_monitor_checkpoint`, `macro_rates`, `market_summary`, `ml_experiment_results`, `risk_analytics`, `sector_intelligence`, `valuation_summary`); `14` active PSX sectors | **PASS** |
| **Shariah 5-Tier Provenance** | `1 VERIFIED_ISLAMIC_BANK`, `2 VERIFIED_NOTE_PASS`, `21 PASS_CONSERVATIVE_PROXY`, `4 PROXY_FLAGGED_FOOTNOTE_REQUIRED`, `2 FAIL_VERIFIED_SCREEN` (`30/30` exact) | **PASS** |
| **TRADE_READY vs. BUY Separation** | `6/30 TRADE_READY` (`DGKC, FFL, GAL, GHNI, LUCK, PSO`); **`buy_label_violations: 0`** (`investment_recommendation: "NONE_DECISION_SUPPORT_ONLY"`) | **PASS** |
| **ML Promotion Gate** | **`ml_promotion_status: "DISABLED"`**, `any_model_beats_baseline: false` | **PASS** |
| **Real Neon Direct Advisory Lock** | `mode: "direct_session_lock"`, `direct_non_pooled: true`, `pg_locks_while_held: 1`, concurrent worker rejected (`ok: false`), `heartbeat_ok: true`, `pg_locks_after_release: 0`, `pipeline_locks_row_after_release: 0` | **PASS** |

### 2.2 Existing Live Preview Environment & Production Isolation

| Surface | Verified State (`2026-12-15T20:00Z`) | Status |
|---|---|---|
| **Existing Staging Preview API (`pl9bb33ji`, `sin1`)** | `status: "online"`, `db_backend: "postgresql"`, `db_server_version: "18.7"`, `statements_verified: 3021`, `newest_price_date: "2026-12-15"` | **HEALTHY** |
| **Live Production API (`o3mdp1c4v`)** | `200 OK`, `db_sha256: 530754a5fe24e4e8...`, `statements_verified: 2333`, `newest_price_date: "2026-12-11"` | **100% UNTOUCHED** |
| **Live Production SPA (`30rucdx01`)** | `HTTP 200` | **100% UNTOUCHED** |
| **Local `main` Branch** | `3f62936670f8e70df48042a5c6ef70528324cd6c` | **100% UNTOUCHED** |
| **Frozen Stage 8 Blind Benchmark** | `0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e` (`EXACT MATCH`) | **100% UNTOUCHED** |
| **Frozen Stage 8 Extended OCR Benchmark** | `a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107` (`EXACT MATCH`) | **100% UNTOUCHED** |

---

## 3. Modified Files Summary (Stage 12.1)

| File | Remediation Scope |
|---|---|
| `frontend/package.json` & `frontend/package-lock.json` | **B1:** Patched `react-router-dom` (`7.18.7`), `vite` (`6.4.6`), `@vitejs/plugin-react` (`4.7.0`), `vitest` (`4.1.12`); removed vulnerable `tinypool`/`cross-spawn`; updated `esbuild` (`0.25.12`). |
| `frontend/vercel.json` | **B2:** Applied strict Production CSP explicitly to both `psx-kmi30.vercel.app` and `undervalued-stock-prediction.vercel.app`. |
| `frontend/src/__tests__/frontend.test.ts` | **B1:** Added React Router v7 API compatibility & trailing-slash `matchPath` safety test (`9/9` Vitest). |
| `backend/app/core.py` | **B2:** Replaced broad CORS regex with explicit `get_allowed_cors_origins()` allowlist (supporting canonical Prod, legacy alias, Staging Preview, and optional `CORS_ALLOWED_ORIGINS`); hardened `mask_database_url()` to never expose remote hostnames/users/params. |
| `backend/app/main.py` | **B2:** Wired `CORSMiddleware` to `get_allowed_cors_origins()` (`allow_origin_regex=None`); removed `database_url` from `/api/v1/system/status` and exposed `service_health`, `database_status`, `db_server_version`, `db_tls_enforced`. |
| `backend/app/services/cloud_worker.py` | **B5:** Dedicated direct non-pooled PostgreSQL advisory lock (`DirectAdvisoryLockSession` via `get_direct_database_url()`, `AUTOCOMMIT`, TCP keepalives, `30s` cold-wake timeout/retry, heartbeat connection-drop recovery, `BaseException` cancellation cleanup, PgBouncer-safe `pg_try_advisory_xact_lock` fallback). |
| `backend/app/services/market_data.py` | **Test Semantics:** Added explicit `dual_source_checked` and `dual_source_mismatches` summary telemetry alongside `dual_source_matches_within_2pct`. |
| `backend/tests/test_integration_and_golden.py` | **B2, B5 & Test Fix:** Fixed brittle `dual_source_matches_within_2pct == 30` assertion on fresh trading days; updated masking assertion to enforce host redaction; added 3 comprehensive Stage 12.1 suites (`191/191` Pytest). |
| `STAGE12_1_SECURITY_REMEDIATION_REPORT.md`, `STAGE12_1_REGRESSION_REPORT.md`, `PROGRESS.md` | Documentation & progress tracking. |
