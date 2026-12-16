# STAGE 12.2: PREVIEW VALIDATION & OPERATIONAL HARDENING REPORT

**Date (UTC / PKT):** `2026-12-16T22:55:00Z` (`2026-12-17T03:55:00+05:00` PKT)  
**Repository:** `https://github.com/ayaanazam01/psx-kmi30-platform`  
**Branch:** `stage11.3-cloud-staging` (starting commit: `a2e2cce311e1e95b80014a2d125394876ad2c5e3`)  
**Production Impact:** **NONE** *(Zero Production deployments, zero `main` changes, zero Production DB/env/domain/WAF mutations, frozen Stage 8 benchmarks 100% untouched)*

---

## 1. Deployed Preview Environment Verification (Staging ONLY)

Initial inspection confirmed prior Preview deployments (`pl9bb33ji` / `1esit4xyv`) predated Stage 12.1 commit `a2e2cce`. Fresh **Preview-only** deployments (strictly without `--prod`) were created and verified end-to-end against live **Staging Neon PostgreSQL 18.7 (`sin1`)**:

| Surface | Deployment ID & URL | Target / Region / Size | Verified Live State |
|---|---|---|---|
| **Preview Backend API (`psx-kmi30-api`)** | **`dpl_4NiqZLo49FHRHojDrpG4WMozDzH8`**<br>`https://psx-kmi30-kl29dbp9j-ranaayaanazam2005-1245.vercel.app` | `preview` (`productionUrl: null`) · **`[sin1]`** · `λ fastapi (28.4MB)` | `status: "online"`, `PostgreSQL 18.7`, `statements_verified: 3021`, `newest_price_date: "2026-12-16"` (`0d` lag, zero-redeploy update after scheduled run `49896293060`), `db_sha256: null` |
| **Preview Frontend SPA (`psx-kmi30`)** | **`dpl_3JEK6EtkTXac8yG4WvNkr9Z4KivA`**<br>`https://psx-kmi30-eecka2a7p-ranaayaanazam2005-1245.vercel.app` | `preview` (`productionUrl: null`) · Global CDN · `VITE_API_BASE_URL` = `kl29dbp9j` (`Preview` ONLY) | React Router `7.18.7` + Vite `6.4.6` bundle; **`14/14` routes HTTP 200** |

### Live Deployed Preview API & Browser E2E Checks
- **`/api/v1/system/status` Redaction:** `has_database_url: False`, `service_health: "online"`, `db_server_version: "18.7"`, `db_tls_enforced: True`, **`leaks_count: 0`**, `db_artifacts: 8`.
- **Live CORS Matrix on Deployed `kl29dbp9j`:**
  - `https://psx-kmi30.vercel.app` → **ALLOWED** (`Access-Control-Allow-Origin` echoed)
  - `https://undervalued-stock-prediction.vercel.app` → **ALLOWED** (legacy Production alias preserved)
  - `https://psx-kmi30-eecka2a7p-ranaayaanazam2005-1245.vercel.app` → **ALLOWED** (own-team Preview scope locked strictly to `VERCEL_ENV=preview` and team slug `ranaayaanazam2005-1245`; Production returns `allow_origin_regex=None`)
  - `https://psx-kmi30-evil.vercel.app` → **REJECTED** (no `Access-Control-Allow-Origin`)
  - `https://evil-attacker.vercel.app` → **REJECTED** (no `Access-Control-Allow-Origin`)
- **Live Financial & Data Integrity:** `30/30` KMI-30 companies, `30/30` screener rows with non-null fair value & composite score, `24,754` persisted fundamental metrics, `8/8` DB artifacts (`7` analytics engines), `14` active sectors, exact 5-tier Shariah (`1 VERIFIED_ISLAMIC_BANK`, `2 VERIFIED_NOTE_PASS`, `21 PASS_CONSERVATIVE_PROXY`, `4 PROXY_FLAGGED_FOOTNOTE_REQUIRED`, `2 FAIL_VERIFIED_SCREEN`), `6/30 TRADE_READY` (`DGKC, FFL, GAL, GHNI, LUCK, PSO`, `0` BUY conversions), **`ML: DISABLED`** (`any_beats: False`).
- **Live Headless Browser Playwright E2E (`eecka2a7p` → `kl29dbp9j` → Staging Neon PG 18.7):**
  - **`14 / 14` routes passed** (`/`, `/universe`, `/screener`, `/company/PSO`, `/valuation/PSO`, `/valuation/MEBL`, `/financials/PSO`, `/ratios/LUCK`, `/forensics/MEBL`, `/compare`, `/sectors`, `/ml-lab`, `/reports/PSO`, `/data-quality`).
  - **`68` live cross-origin API calls (`200 OK`)**, **`0` API failures**, **`0` console errors**, **`0` page errors**, **`0` CSP violations**.
  - Verified live DOM rendering: `/ml-lab` displays `DISABLED`, `/data-quality` displays `POSTGRESQL`, `/valuation/PSO` displays `TTM` and `TRADE READY` without `BUY`.

---

## 2. Vercel Serverless Build Hygiene (`.vercelignore`)

Updated [`.vercelignore`](.vercelignore) to explicitly exclude `data/psx_kmi30.db`, `**/*.db`, `**/*.sqlite*`, `**/*.db-wal`, `**/*.db-shm`, `**/*.dump*`, `**/*.bak`, `data/backups/**`, `data/extracted/**`, `data/processed/**`, `data/manifests/**`, `data/inbox/**`, `FINANCIAL DATASET/**`, `Reports*/**`, `frontend/**`, and report markdown files.

**Independent Proof via Vercel Deployment Files API (`GET /v6/deployments/dpl_4NiqZLo49FHRHojDrpG4WMozDzH8/files`):**
- **Total deployed source/metadata files:** **`32`** (`out/fastapi`, `api/index.py`, `backend/app/*`, `backend/migrations/*`, `pyproject.toml`, `vercel.json`, `alembic.ini`, `README.md`, `METHODOLOGY.md`, and `8` tiny static reference JSON/CSV files under `data/raw/` & `data/golden_set/ocr_golden_set.json`).
- **`forbidden_files_found: []` (`0` SQLite DBs, `0` WAL/SHM files, `0` backups, `0` processed JSONs, `0` extracted OCR caches, `0` PDFs, `0` datasets).**
- **Measured Lambda Footprint:** Reduced from `31.3 MB` (`pl9bb33ji`) → **`28.4 MB`** (`kl29dbp9j`, `[sin1]`).

---

## 3. GitHub Actions Security, SHA Pinning & Dependabot Verification

Audited all **3** repository workflows (`.github/workflows/daily_psx_sync.yml`, `.github/workflows/pg_encrypted_backup.yml`, `.github/workflows/health_heartbeat.yml`):
- **Immutable 40-Character Commit SHA Pinning:**
  - `actions/checkout@11d5960a326750d5838078e36cf38b85af677262` (`# v4`, verified via `gh api repos/actions/checkout/git/ref/tags/v4`)
  - `actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065` (`# v5`, verified via `gh api repos/actions/setup-python/git/ref/tags/v5`)
- **Minimal Permissions & Secret Hygiene:** All 3 workflows enforce `permissions: contents: read`; `0` public artifact uploads of database dumps; `0` secrets printed across all 3 genuine scheduled runs (`LOG_SECRET_OR_HOST_LEAKS=0`). Only staging secrets (`DATABASE_URL`, `DATABASE_URL_DIRECT`) exist — zero Production secrets or environments touched.
- **Dependabot Rescan Result (Live GitHub API):**
  - **`OPEN_ALERTS = 0`** · **`FIXED_ALERTS = 19`** (all 19 Stage 12.0 frontend alerts — 4 runtime + 15 dev — automatically closed by GitHub after `a2e2cce`).
  - Only 1 non-security Dependabot version PR (`#7: Bump vite from 6.4.6 to 8.4.4`, breaking Vite 8 Rolldown jump — intentionally not merged).
- **Python Dependency Vulnerability Audit (`https://api.osv.dev/v1/querybatch`):** Audited **`20`** installed runtime/worker Python packages (`fastapi`, `starlette`, `uvicorn`, `pydantic`, `sqlalchemy`, `psycopg`, `cryptography`, `alembic`, `requests`, `httpx`, `pandas`, `numpy`, `scipy`, `scikit-learn`, etc.) → **`0` known vulnerabilities**.
- **Earlier Classic GitHub PAT Exposure (Manual Owner Action):** Its revocation cannot be verified independently via CLI; owner must manually verify deletion at `https://github.com/settings/tokens` (value never requested or displayed).

---

## 4. Full Regression & Production Isolation Matrix

| Verification Gate | Live Result | Status |
|---|---|---|
| **Backend Pytest** (`py -m pytest -q backend/tests/`) | **`194 passed, 0 failed`** (`+3` new Stage 12.2 suites) | **PASS** |
| **Frontend Vitest** (`npx.cmd vitest run`) | **`9 passed, 0 failed`** (`vitest 4.1.12`) | **PASS** |
| **Frontend TypeScript & Build** (`tsc --noEmit`, `npm run build`) | **`0` errors** (`vite 6.4.6`, `10.39s`) | **PASS** |
| **Frontend `npm audit` & GitHub Dependabot** | **`0` npm audit vulns · `0` open Dependabot alerts (`19` fixed)** | **PASS** |
| **Python OSV Security Audit** (`api.osv.dev`, 20 packages) | **`0` vulnerabilities** | **PASS** |
| **Staging Neon Alembic Schema** (`alembic current`) | **`20261214_02_cloud_pg (head)`** | **PASS** |
| **Encrypted Backup & Isolated PG 18.7 Restore Drill** | **`restore_verified: true`** (`30` companies, `3,021 VERIFIED`, `39,288` obs through `2026-12-16`, `8` artifacts, `0` FK orphans) | **PASS** |
| **Live Staging Health Heartbeat** (`health_heartbeat.py --mode db`) | **`exit 0` · `state: "OK"`** (`2026-12-16`, `0d` lag) | **PASS** |
| **Frozen Stage 8 Benchmarks** | Blind (`0c4c421e...ded6e`) & OCR (`a56540a3...f107`) — **exact match** | **PASS** |
| **Production Isolation (`o3mdp1c4v`, `30rucdx01`, `main`, WAF)** | Prod API (`530754a5fe24e4e8...`, `2,333 VERIFIED`, `2026-12-11`), Prod SPA (`200`), `main` (`3f629366...`), `0` Prod env vars, WAF drafts untouched | **100% UNTOUCHED** |

---

## 5. Remaining Issues & Production Cutover Blockers (Classified by Severity)

| Severity | Item | Impact & Exact Remaining Action |
|---|---|---|
| **HIGH** | **Production Infrastructure & CI Environments (Stage 12.0 B3)** | Dedicated Production Neon (`psx-kmi30-prod-db`, `sin1`), `psx_api_ro` Production `DATABASE_URL_POOLED`, remote `main` + branch protection, and GitHub `production`/`staging` Environments are intentionally deferred until Stage 12 cutover authorization. |
| **HIGH** | **Vercel Edge WAF Unpublished (`active: null`, Stage 12.0 B4)** | Publish the 3 Edge WAF rules (`Rate limit API (Edge)`, `Block exploit probes`, plus `POST /api/v1/valuation/` `30/60s`) in `log` → `rate_limit`/`deny` phases during authorized cutover. |
| **HIGH** | **Off-Site Private Object Storage Credentials Not Configured Yet** | Encrypted backup & restore code is proven end-to-end locally (`LocalEncryptedVaultStorage` + `S3CompatiblePrivateStorage` SigV4), but no external private S3/R2/B2 bucket secrets (`BACKUP_S3_BUCKET`, `BACKUP_S3_ENDPOINT_URL`, `BACKUP_S3_ACCESS_KEY_ID`, `BACKUP_S3_SECRET_ACCESS_KEY`, `BACKUP_ENCRYPTION_KEY`) are configured in GitHub Actions yet. Configure before claiming off-site Production DR readiness. |
| **HIGH** | **Owner Confirmation of Classic GitHub PAT Revocation** | Owner must confirm the previously screenshot classic PAT is deleted at `https://github.com/settings/tokens`. |
| **MEDIUM** | **External Monitoring Webhook / Dead-Man's-Switch Destination Not Configured Yet** | `health_heartbeat.py` and `.github/workflows/health_heartbeat.yml` run on GitHub Actions, but no external webhook (`HEARTBEAT_WEBHOOK_URL`) or Healthchecks.io ping URL (`HEALTHCHECKS_PING_URL`) is configured yet to alert independently if GitHub Actions itself drops a cron. |
| **MEDIUM** | **GitHub Actions Cron Best-Effort Jitter (`+4h05m` to `+8h53m` Observed)** | Moved staging cron from `:30` to off-minute `37 11 * * 1-5`; observe next genuine scheduled run on Thursday `2026-12-17`. If strict `16:30–16:45 PKT` wall-clock SLA is ever required, trigger `workflow_dispatch` from an external deterministic scheduler. |
| **LOW** | **Frontend Single-Chunk Bundle Warning (`867.86 kB` / `246.12 kB` gzip)** | Non-blocking Vite chunk-size warning; optional route-level code splitting via `React.lazy()` in a future polish pass. |
