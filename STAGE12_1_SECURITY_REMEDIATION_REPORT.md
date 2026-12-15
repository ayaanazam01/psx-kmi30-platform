# STAGE 12.1: STAGING SECURITY & RELIABILITY REMEDIATION REPORT

**Date (UTC / PKT):** `2026-12-15T20:05:00Z` (`2026-12-16T01:05:00+05:00` PKT)  
**Repository:** `https://github.com/ayaanazam01/psx-kmi30-platform`  
**Working Branch:** `stage11.3-cloud-staging` (base Stage 12.0 audit commit: `0e9e33e7c2840d277de8b79241a3a3ba26431c82e`)  
**Production Impact:** **NONE** *(Zero Production deployments, zero Production env vars, zero Production DB/DNS/WAF changes, `main` preserved untouched at `3f62936670f8e70df48042a5c6ef70528324cd6c`)*

---

## Executive Summary

All three code-level blockers from the Stage 12.0 Production Readiness Audit (**B1**, **B2**, and **B5**, plus the brittle backend test) have been remediated, verified locally and against real cloud **Staging Neon PostgreSQL 18.7 (`sin1`)**, and covered with deterministic automated regression tests:

| Blocker | Status | Key Verified Evidence |
|---|---|---|
| **B1 — Frontend Dependency Security** | **CLOSED (`0` Vulnerabilities)** | Upgraded `react-router-dom` `6.30.6 → 7.18.7`, `vite` `5.4.21 → 6.4.6`, `@vitejs/plugin-react` `4.2.1 → 4.7.0`, `vitest` `1.6.1 → 4.1.12` (eliminating `tinypool`, `execa`, `cross-spawn` entirely; upgrading `esbuild` `0.21.5 → 0.25.12`). **`npm audit`: `0` vulnerabilities** (down from `8` advisories / `19` Dependabot alerts: `4` runtime + `15` dev). `9/9` Vitest, `0` `tsc` errors, `0` Vite build errors. |
| **B2 — DB Hostname Leak & Explicit CORS** | **CLOSED** | Removed `database_url` from public `/api/v1/system/status` (preserving `service_health`, `database_status`, `db_backend`, `db_server_version`, `db_pool_mode`, `db_tls_enforced`), hardened `mask_database_url()` to `<redacted>` host, replaced broad `^https://psx-kmi30(?:-[a-z0-9-]+)?\.vercel\.app$` regex with strict explicit allowlist supporting canonical Prod, deliberate legacy Prod alias `undervalued-stock-prediction.vercel.app`, and Staging Preview while rejecting third-party spoofs (`psx-kmi30-evil.vercel.app`), and extended strict Prod CSP in `frontend/vercel.json` to both Production aliases. |
| **B5 — Direct PG Advisory Lock & Test Fix** | **CLOSED** | Implemented dedicated direct non-pooled PostgreSQL advisory lock (`DirectAdvisoryLockSession` via `get_direct_database_url()`, `AUTOCOMMIT`, TCP keepalives, `30s` Neon cold-wake timeout + retry, heartbeat drop-detection/recovery, guaranteed cleanup on completion/exception/`KeyboardInterrupt`), PgBouncer-safe `pg_try_advisory_xact_lock` fallback when direct URL is absent, and fixed brittle `dual_source_matches_within_2pct` test semantics (`191/191` Pytest passing). Proven live against **real Neon PG 18.7** (`pg_locks` `0 → 1 → 0`, concurrent worker rejected). |

---

## 1. B1 Remediation: Frontend Dependency Security (`frontend/package.json`, `frontend/package-lock.json`)

### 1.1 Major-Version Compatibility Audit (Before Upgrading)
Prior to modifying `package.json`, every `react-router-dom` symbol across `frontend/src/` and every Vite/Vitest peer dependency was audited (no blind `npm audit fix --force`):
- `react-router-dom` imports audited (`7` files): `BrowserRouter`, `Routes`, `Route`, `Navigate`, `NavLink`, `Link`, `useNavigate`, `useParams` — 100% compatible with `react-router-dom@7.18.7` (`peerDependencies: react >= 18, react-dom >= 18`).
- `@vitejs/plugin-react@4.7.0` explicitly supports `vite: ^4.2.0 || ^5.0.0 || ^6.0.0 || ^7.0.0` (avoiding `@vitejs/plugin-react@6.x` which requires breaking Vite 8 Rolldown migration).
- `vitest@4.1.12` supports `vite: ^6.0.0 || ^7.0.0 || ^8.0.0` and `@types/node: ^20.0.0 || ^22.0.0 || >=24.0.0`, while completely removing legacy vulnerable transitive trees (`tinypool`, `execa`, `cross-spawn`).

### 1.2 Before vs. After Dependency Security Matrix

| Package | Scope | Before (Stage 12.0) | After (Stage 12.1) | Stage 12.0 Alerts Resolved |
|---|---|---|---|---|
| `react-router` / `react-router-dom` | **Runtime** | `6.30.6` | **`7.18.7`** | **4 alerts** (#17 HIGH ReDoS, #16/#7 MEDIUM open redirects, #6 MEDIUM SSR injection) |
| `vite` (+ `launch-editor`) | Dev/Build | `5.4.21` | **`6.4.6`** | **8 alerts** (#2, #4, #5, #10–#14) |
| `@vitejs/plugin-react` | Dev/Build | `4.2.1` | **`4.7.0`** | Peer-aligned with Vite 6 |
| `vitest` | Dev/Test | `1.6.1` | **`4.1.12`** | **1 alert** (#3 CRITICAL) |
| `esbuild` | Dev/Build | `0.21.5` | **`0.25.12`** | **1 alert** (#1 MEDIUM) |
| `tinypool` | Dev/Test | `0.8.4` | **Removed from tree** | **2 alerts** (#8, #9 CRITICAL) |
| `cross-spawn` | Dev/Test | `7.0.6` | **Removed from tree** | **3 alerts** (#15 CRITICAL, #18, #19 HIGH) |
| **Total Actionable Vulnerabilities** | **All** | **`19` Dependabot / `8` npm audit** (`3 crit, 2 high, 3 mod`) | **`0` npm audit** (`0 crit, 0 high, 0 mod, 0 low`) | **19 / 19 resolved (`0` exceptions)** |

### 1.3 Frontend Build & Test Verification
- `npm.cmd audit`: **`found 0 vulnerabilities`** (`{"info":0,"low":0,"moderate":0,"high":0,"critical":0,"total":0}`)
- `npx.cmd vitest run`: **`9 passed (9)`** (`vitest 4.1.12`, including new React Router v7 API & trailing-slash `matchPath` safety test in `frontend/src/__tests__/frontend.test.ts`)
- `npx.cmd tsc --noEmit`: **`0` errors**
- `npm.cmd run build`: **`0` errors** (`vite 6.4.6`, `6.30s–9.57s`, `dist/assets/index-ClJnO5eA.js` `867.86 kB` / `246.12 kB` gzip)

---

## 2. B2 Remediation: Public DB Redaction & Explicit CORS (`backend/app/core.py`, `backend/app/main.py`, `frontend/vercel.json`)

### 2.1 Database Information Redaction
- **`backend/app/main.py` (`GET /api/v1/system/status`):**
  - Removed `"database_url"` completely from the public JSON payload.
  - Added safe operational fields: `"service_health": "online"`, `"database_status": "healthy"`, `"db_server_version"` (`SHOW server_version` on PostgreSQL / `SELECT sqlite_version()` on SQLite), and `"db_tls_enforced"` (boolean).
  - Verified live against Staging Neon PG 18.7: `system_status_has_database_url_key: false`, `system_status_db_version: "18.7"`, `system_status_tls_enforced: true`, **`system_status_sensitive_leaks: []`** (`0` occurrences of hostname, username, URL, password, token, or query params).
- **`backend/app/core.py` (`mask_database_url`):**
  - Redacts remote PostgreSQL URLs to `postgresql+psycopg://***@<redacted>` (stripping hostname, username, password, port, database name, and query parameters).

### 2.2 Explicit CORS Allowlist & Deliberate Legacy Alias Handling
- **`backend/app/core.py` & `backend/app/main.py`:**
  - Removed broad regex `^https://psx-kmi30(?:-[a-z0-9-]+)?\.vercel\.app$` (`allow_origin_regex=None`).
  - Added `get_allowed_cors_origins()` enforcing an explicit allowlist:
    - Canonical Production SPA: `https://psx-kmi30.vercel.app`
    - Deliberate legacy Production alias: `https://undervalued-stock-prediction.vercel.app` (preserved without breaking access)
    - Configured Staging Preview SPA: `https://psx-kmi30-1esit4xyv-ranaayaanazam2005-1245.vercel.app`
    - Local dev: `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, `http://127.0.0.1:3000`
    - Optional explicit `CORS_ALLOWED_ORIGINS` env var (rejects `*`, malformed schemes, and non-local `http://`).
  - Verified live & in unit tests (`test_stage12_1_b2_system_status_redaction_and_explicit_cors`): allowed origins pass `GET` + `OPTIONS` preflight without `Access-Control-Allow-Credentials`; spoofed third-party Vercel origins (`https://psx-kmi30-evil.vercel.app`, `https://psx-kmi30-attacker-999.vercel.app`, `https://evil-attacker.vercel.app`, `https://undervalued-stock-prediction-evil.vercel.app`) are strictly rejected.
- **`frontend/vercel.json`:**
  - Extended strict Production CSP (`connect-src 'self' https://psx-kmi30-api.vercel.app`) explicitly to **both** `psx-kmi30.vercel.app` and `undervalued-stock-prediction.vercel.app` while keeping the Preview CSP isolated to non-production hosts. (Vercel Production domains/redirects were NOT modified.)

---

## 3. B5 Remediation: Dedicated Direct PostgreSQL Advisory Locking (`backend/app/services/cloud_worker.py`)

### 3.1 Technical Implementation
- Added `AdvisoryLockHandle`, `_create_direct_advisory_engine()`, `_resolve_advisory_lock_url()`, and `_open_and_acquire_direct_session_lock()` in `backend/app/services/cloud_worker.py`:
  1. **Primary Mode (`direct_session_lock`):** Resolves the non-pooled PostgreSQL URL via `get_direct_database_url()` (`DATABASE_URL_DIRECT` / `DATABASE_URL_UNPOOLED`), opens a dedicated single-connection `NullPool` `AUTOCOMMIT` connection with TCP keepalives (`keepalives=1`, `keepalives_idle=30`, `keepalives_interval=10`, `keepalives_count=3`) and a `30s` Neon cold-wake `connect_timeout` + transient `OperationalError` retry, and holds `pg_try_advisory_lock(420_301_930)` on that dedicated direct connection for the full worker lifecycle.
  2. **PgBouncer-Only Safe Fallback (`pgbouncer_xact_lock_plus_lease`):** If only a pooled PgBouncer URL is available, **refuses** to run session-level `pg_try_advisory_lock` over PgBouncer and instead executes PgBouncer-safe `pg_try_advisory_xact_lock` inside the atomic `SELECT ... FOR UPDATE` `pipeline_locks` lease transaction.
  3. **Mid-Run Connection-Loss Detection & Recovery:** `heartbeat_pipeline_lock()` pings the dedicated direct connection (`SELECT 1`). On a dropped TCP connection while the DB lease is still owned, it disposes the dead socket, reconnects cleanly on a fresh direct connection, and re-acquires `pg_try_advisory_lock` — returning `False` (aborting safely) if another worker took ownership.
  4. **Guaranteed Cleanup on Completion, Exception & Cancellation:** `run_cloud_sync_pipeline()` catches both `Exception` (`status = FAILED`) and `BaseException` (`KeyboardInterrupt`/`SystemExit` → `status = INTERRUPTED` and re-raise), with `release_pipeline_lock()` in `finally:` unconditionally deleting the `pipeline_locks` row, executing `pg_advisory_unlock`, closing the direct connection, and disposing its engine.
  5. **Zero Credential/URL Logging:** Verified via `caplog` that passwords, usernames, and hostnames never appear in any worker log.

### 3.2 Real Cloud Neon PostgreSQL 18.7 Verification (`psx-kmi30-staging-db`, `sin1`)
Tested directly against Staging Neon using an isolated probe lock (`stage12_1_lock_probe`, key `420301999`, worker session on pooled `DATABASE_URL`, direct lock on `DATABASE_URL_UNPOOLED`):
- **Cold-Wake Catch & Fix:** First probe immediately caught Neon scale-to-zero exceeding `connect_timeout=10s`; raising `connect_timeout=30s` + transient `OperationalError` retry resolved cold-wake cleanly.
- **Live PG 18.7 Probe Output:**
  - `acquire_1`: `ok: true`, `mode: "direct_session_lock"`, `direct_non_pooled: true`
  - `pg_locks` count while held (`locktype='advisory' AND objid=420301999`): **`1`**
  - `concurrent_acquire_2`: **`ok: false`** (`"Active PostgreSQL advisory lock held by concurrent worker"`)
  - `heartbeat_ok`: **`true`**
  - After release: **`pg_locks_after_release: 0`**, **`pipeline_locks_row_after_release: 0`** (zero leaked locks or rows)

---

## 4. Dual-Source Quote Validation Semantics & Failing Test Fix

- **Root Cause (`backend/app/services/market_data.py:1002-1018` & `backend/tests/test_integration_and_golden.py:1387`):** `dual_source_matches_within_2pct` only evaluates when a same-day `MarketObservation` already exists (`duplicates_prevented`). On fresh trading days (`2026-12-15`, `new_prices_inserted == 30`, `duplicates_prevented == 0`), `dual_source_matches_within_2pct` is legitimately `0`, causing the hardcoded `== 30` assertion to produce a false failure.
- **Remediation:**
  - Added explicit `dual_source_checked` and `dual_source_mismatches` telemetry counters in `backend/app/services/market_data.py` alongside `dual_source_matches_within_2pct`.
  - Updated `test_stage10_security_cors_rate_limiting_shariah_and_live_monitor_health` to enforce strict, non-weakened invariants: `tickers_succeeded == 30`, `tickers_failed == 0`, `new_prices_inserted + duplicates_prevented == 30`, `dual_source_matches_within_2pct == duplicates_prevented`, and zero `DUAL_SOURCE_PRICE_DISCREPANCY` alerts.
  - Added deterministic fixture test `test_stage12_1_dual_source_quote_validation_semantics` proving: (1) fresh day `30` inserted / `0` mismatches, (2) same-day re-sync exact **`30/30`** within-2% agreement, and (3) genuine `+15%` quote discrepancy fails (`29/30`, `dual_source_mismatches == 1`, `DUAL_SOURCE_PRICE_DISCREPANCY` alert emitted).

---

## 5. Remaining Stage 12.0 Blockers (Production-Specific — Intentionally Deferred)

No code-level blockers remain. Only the **Production-environment infrastructure & operational blockers** remain for authorized Stage 12 Production Cutover:
1. **B3 (Production Infra & CI Environments):** Provision dedicated Production Neon `psx-kmi30-prod-db` (`sin1`), configure `psx_api_ro` Production `DATABASE_URL_POOLED`, push & protect `main`, create GitHub `production` / `staging` Environments.
2. **B4 (Vercel Edge WAF):** Add 3rd Hobby custom rule (`POST /api/v1/valuation/` `30/60s`) and publish Edge WAF in `log` → `rate_limit`/`deny` phases during cutover.
3. **H1–H3 (Cutover Operational Hardening):** Scheduled off-DB `pg_dump` backup cadence (`>=30d` retention to cover Neon Free's 6h PITR), external `/api/v1/health` heartbeat monitor + off-minute cron (`37 11 * * 1-5`), add `data/psx_kmi30.db` to `.vercelignore` when deploying Neon-only Production, pin GitHub Actions to commit SHAs, and owner confirmation of classic PAT revocation.
