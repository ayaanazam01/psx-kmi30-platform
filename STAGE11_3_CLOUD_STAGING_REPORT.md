# STAGE 11.3: CLOUD STAGING PROVISIONING & END-TO-END VALIDATION REPORT

**Date:** 2026-12-14 (PKT / UTC+5)  
**Platform:** PSX KMI-30 Fundamental Intelligence & Equity Valuation Platform (`C:\FYP2`)  
**GitHub Repository (`origin`):** `https://github.com/ayaanazam01/psx-kmi30-platform.git`  
**Git Release Branch:** `stage11.3-cloud-staging` (`main` preserved untouched at `3f62936`)  
**Production Impact:** **NONE** *(Production deployments `o3mdp1c4v` & `30rucdx01`, production SQLite bundle `530754a5...`, production env vars (`0`), and staged WAF drafts (`3 unpublished rule changes`) verified 100% untouched before and after all Stage 11.3 work)*  
**Original SQLite DB & Frozen Stage 8 Benchmarks (Verified Untouched):**
- `data/psx_kmi30.db`: `767c6e3620b6d13d7dae8a479a6f19f56fe8c0d19d21e80476e1235c01ca0773` (**MATCH**)
- `data/golden_set/independent_frozen_blind_benchmark.json`: `0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e` (**MATCH**)
- `data/golden_set/independent_frozen_ocr_extended_benchmark.json`: `a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107` (**MATCH**)

---

## FINAL VERDICT: `CONDITIONALLY READY`
*(**Cloud Neon Singapore + Singapore-colocated Vercel Preview Staging API & Frontend SPA are LIVE and 100% browser end-to-end verified across all 14 application routes and all 30 KMI-30 companies.** One external blocker remains before full GitHub Actions cloud scheduling & Production Cutover authorization: interactive GitHub authentication on this machine to push `stage11.3-cloud-staging` to `https://github.com/ayaanazam01/psx-kmi30-platform` and run `workflow_dispatch` with staging secrets.)*

---

## 1. Neon Provisioning & Connection Evidence (Verified Existing — Zero Duplicates)

| Check | Live Verified Evidence (`vercel.cmd` CLI `65.16.0`, user `ranaayaanazam2005-1245`) | Status |
|---|---|---|
| Existing Store Confirmation | `vercel.cmd storage list` → `psx-kmi30-staging-db` · ID: **`store_CNKkSTEgDqCP9sam`** · Product: `Neon` · Status: `available` · Projects: `psx-kmi30-api` (`icfg_y2hsusKfvfvsYFraE0ZSPiQU`). **No duplicate databases created.** | **VERIFIED LIVE** |
| Region, Plan & Engine | AWS Singapore **`sin1` / `ap-southeast-1`** (`ap-southeast-1.aws.neon.tech`) · Plan: **`free_v3` (`\$0/mo`, `512 MB`)** · Engine: **`PostgreSQL 18.7 (1a43115)`** · Used storage: **`51.95 MB`** (`10.1%` of Free Tier). | **VERIFIED LIVE** |
| Environment Scope Isolation | Connected strictly to **`psx-kmi30-api` → `Preview` ONLY** (`api_env_has_production: false`, `spa_env_has_production: false`). | **VERIFIED ISOLATED** |
| Masked Connection Endpoints | Pooled: `postgresql+psycopg://***@ep-dark-rain-bi2rlwml-pooler.c-5.ap-southeast-1.aws.neon.tech/neondb`<br>Direct: `postgresql://***@ep-dark-rain-bi2rlwml.c-5.ap-southeast-1.aws.neon.tech/neondb` | **VERIFIED LIVE** |
| Least-Privilege Read-Only Role | Role **`psx_api_ro`** verified in `pg_roles` with table grants strictly **`["SELECT"]`** (`0` INSERT/UPDATE/DELETE/TRUNCATE grants; live `DELETE` denied), stored as Preview-only `Secret` (`Hidden`) env var **`DATABASE_URL_POOLED`**. | **VERIFIED LIVE** |

---

## 2. GitHub Integration & Remaining Auth Blocker

| Check | Verified State |
|---|---|
| **Remote Linked (`origin`)** | Added `origin` → **`https://github.com/ayaanazam01/psx-kmi30-platform.git`** (`fetch` & `push`) without overwriting any existing remote or branch. |
| **Active Branch & Working Tree** | Active branch: **`stage11.3-cloud-staging`** (`main` preserved untouched at `3f62936`, `clean-refactor` at `25fe568`, `main-archive-old` at `efddf67`). Zero uncommitted changes discarded; zero secrets tracked. |
| **Workflow File Ready** | [`.github/workflows/daily_psx_sync.yml`](.github/workflows/daily_psx_sync.yml) committed with least-privilege `permissions: contents: read`, `concurrency` lock, `pip install ".[worker]"`, `alembic upgrade head`, and `python scripts/run_pipeline.py --mode cloud-sync --trigger-source github_actions`. |
| **Push / Auth Verification (FAILED — External Blocker)** | Public GitHub API probe of `ayaanazam01/psx-kmi30-platform` returned **`404 Not Found`** (expected for an unauthenticated private repo). Non-interactive `git push --dry-run -u origin stage11.3-cloud-staging` failed with **`fatal: could not read Username for 'https://github.com'`** because `gh` CLI is not installed, `cmdkey /list` contains `0` GitHub credentials, and `GITHUB_TOKEN`/`GH_TOKEN`/`SSH_AUTH_SOCK` are unset. |
| **Exact Owner Action to Unblock** | Run **`git push -u origin stage11.3-cloud-staging`** interactively to complete Git Credential Manager GitHub sign-in, add staging `DATABASE_URL` and `DATABASE_URL_DIRECT` to GitHub Repository → Settings → Secrets → Actions, and trigger two `workflow_dispatch` runs of `daily_psx_sync.yml`. |

---

## 3. Staging Database Migrations & Integrity Results (Cloud Neon Only)

- **Idempotent Alembic Verification (`DATABASE_URL` = Staging Neon Direct ONLY):**
  - `alembic current` (before): `20261214_02_cloud_pg (head)`
  - `alembic upgrade head`: **exit `0`** (idempotent, zero DDL errors)
  - `alembic current` (after): `20261214_02_cloud_pg (head)`
- **Schema & Row Verification (Live Neon Singapore `neondb`, PG `18.7`):**
  - **Tables:** **`19` live tables** (`18` SQLAlchemy ORM tables + `alembic_version`), **`missing_orm_tables: []`**.
  - **Row Counts:** `companies: 30`, `financial_statements: 3,373` (`3,021 VERIFIED` / `104 REVIEW_REQUIRED` / `248 REJECTED`), `financial_line_items: 47,480`, `market_observations: 39,228` (`MAX = 2026-12-14`), `valuation_runs: 179`, `pipeline_artifacts: 8`, `pipeline_runs: 6` (total historical migration `125,383` rows across `15/15` tables, `0` FK orphans, `9/9` financial/market aggregates exact).
- **SQLite ↔ Cloud Neon Calculation Parity (`30 / 30` EXACT):** `parity_exact: true`, `30/30` valuations and `30/30` ratios exact match (`0` discrepancies), `6/30 TRADE_READY` (`DGKC, FFL, GAL, GHNI, LUCK, PSO`), exact 5-tier Shariah classification, ML strictly **`DISABLED`**.

---

## 4. Genuine Cloud-Staging Failures Diagnosed & Fixed

During real headless-browser validation of the Preview stack, **two genuine staging failures** were caught and surgically fixed without touching Production:

1. **Cross-Continent Serverless Latency (`iad1` → `sin1`) Exceeding 20s Axios Timeout:**
   - **Root Cause:** Root [vercel.json](vercel.json) had no `"regions"` pin, so Vercel Hobby defaulted `psx-kmi30-api` (`λ fastapi`) to **`iad1` (US East — Virginia)** while Neon ran in **`sin1` (AWS `ap-southeast-1` — Singapore)**, causing `/universe` (`35.40s`), `/universe/dashboard` (`38.80s`), and `/screener` (`43.08s`) to exceed the frontend's `20s` Axios timeout.
   - **Surgical Fix:** Added `"regions": ["sin1"]` to [vercel.json](vercel.json) and deployed Preview-only **`dpl_FpJin2yFbjBpyotcVGN1C5iZNNKn`** (`λ fastapi (31.3MB) [sin1]`).
   - **Measured Before-vs.-After Latency (Live Cloud `vercel curl`):**

| Endpoint | Before (`iad1` → `sin1`) | After (`sin1` → `sin1`) | Speedup |
|---|---:|---:|---:|
| `/api/v1/screener` | `43.08s` (timed out UI) | **`1.30s`** | **`33.1×`** |
| `/api/v1/universe/dashboard` | `38.80s` (timed out UI) | **`2.33s`** | **`16.7×`** |
| `/api/v1/universe` | `35.40s` (timed out UI) | **`3.82s`** | **`9.3×`** |
| `/api/v1/valuation/PSO` | `4.18s` | **`1.06s`** | **`4.0×`** |
| `/api/v1/health` (cold wake) | `5.91s` | **`5.44s`** | Cold Neon wake |

2. **Preview Browser CSP Blocked Staging API Fetches:**
   - **Root Cause:** [frontend/vercel.json](frontend/vercel.json) locked `connect-src 'self' https://psx-kmi30-api.vercel.app` on all hosts, blocking cross-origin `fetch()` from Preview SPA to the Preview Staging API in real browsers.
   - **Surgical Fix:** Split [frontend/vercel.json](frontend/vercel.json) `headers` into host-scoped rules:
     - `has: host = psx-kmi30.vercel.app` (Production) → keeps **100% identical strict production CSP** (`connect-src 'self' https://psx-kmi30-api.vercel.app`).
     - `missing: host = psx-kmi30.vercel.app` (Preview) → adds exact `sin1` Preview API origin `https://psx-kmi30-pl9bb33ji-ranaayaanazam2005-1245.vercel.app` (zero `*.vercel.app` wildcards!).

---

## 5. Active Vercel Preview Deployments (Preview-ONLY, Co-Located in `sin1`)

| Project | Live Preview Deployment ID & URL | Region / Bundle | Preview-Only Env Vars | Status |
|---|---|---|---|---|
| **Staging Backend API (`psx-kmi30-api`)** | **`dpl_FpJin2yFbjBpyotcVGN1C5iZNNKn`**<br>`https://psx-kmi30-pl9bb33ji-ranaayaanazam2005-1245.vercel.app` | **`sin1`** · `λ fastapi (31.3MB)` | `DATABASE_URL_POOLED` (`Secret`, `psx_api_ro`) + Neon Preview vars (`0` Production vars) | **READY (`200 OK`)** |
| **Staging Frontend SPA (`psx-kmi30`)** | **`dpl_9FtwZjfc6MAdvrSuUzVaorPGkfKT`**<br>`https://psx-kmi30-1esit4xyv-ranaayaanazam2005-1245.vercel.app` | Global Edge CDN | `VITE_API_BASE_URL` = `sin1` Preview API URL (`0` Production vars) | **READY (`200 OK`)** |

---

## 6. End-to-End Frontend, Backend & Database Validation Proof

- **Live Headless Browser (Playwright Chromium) E2E on Cloud Preview SPA → Cloud `sin1` Preview API → Cloud Neon PG `18.7`:**
  - **All `14 / 14` application routes passed** (`/`, `/universe`, `/screener`, `/company/PSO`, `/valuation/PSO`, `/valuation/MEBL`, `/financials/PSO`, `/ratios/LUCK`, `/forensics/MEBL`, `/compare`, `/sectors`, `/ml-lab`, `/reports/PSO`, `/data-quality`).
  - **`68` live cross-origin browser API calls succeeded (`200 OK`)**, **`0` failed API calls**, **`0` CSP violations**, **`0` console errors**, **`0` uncaught page errors**.
  - Verified live data rendering across sectors: `PSO` (`313.80 PKR`, `TTM (Q1 FY2027)`), `MEBL` (Bank RIM/PB/DDM), `LUCK` ratios, `Cement` sector intelligence, `ML: DISABLED` transparency on `/ml-lab`, and `postgresql` backend status on `/data-quality`.
  - Live interactive `POST /api/v1/valuation/PSO/simulate` (`wacc_override: 0.16`, `terminal_growth_override: 0.05`) verified returning **`221.3` PKR** on Neon.
- **Automated Cloud Worker & Backup/Restore Proof (Live Against Cloud Neon):**
  - 3 consecutive full 30-company live PSX/PUCARS runs (`30/30` succeeded, `30/30` duplicates prevented, `0` errors), live lock contention (`LOCK_CONTENTION`), expired-lease crash recovery (`RUNNING -> INTERRUPTED`), and zero-redeploy propagation to live Preview API (`/api/v1/system/status` `2026-12-14T17:42:27Z`).
  - Official `pg_dump (PostgreSQL) 18.7` from cloud Neon (`4,379,735` B / `4.18 MB`, `SHA-256: 5586ccb1...79f5`, credentials strictly via `libpq` env vars) + isolated `pg_restore` drill verified **`30` companies, `3,021` verified statements, `39,228` prices, `8` artifacts (`restore_verified: true`)**.
- **Complete Local Regression Gates (Post-Fixes):**
  - Backend Pytest: **`188 passed in 21.56s`** (`0` failures, `0` skipped).
  - Frontend Vitest: **`8 passed (8)`**, `npx.cmd tsc --noEmit`: `0` errors, `npm.cmd run build`: `0` errors (`7.32s`).
  - Temporary scratch `.env` / OIDC files deleted immediately in `finally` blocks; zero credentials committed or logged.

---

## 7. Production Isolation & Integrity Confirmation (100% UNTOUCHED)

| Production / Protected Asset | Verified Live State | Isolated? |
|---|---|---|
| **Live Production API (`https://psx-kmi30-api.vercel.app`)** | `o3mdp1c4v` · `200 OK` · `environment: "development"` · `db_sha256: 530754a5fe24e4e8...` · `2,333` VERIFIED | **100% UNTOUCHED** |
| **Live Production SPA (`https://psx-kmi30.vercel.app`)** | `30rucdx01` · `200 OK` · `875` B | **100% UNTOUCHED** |
| **Production Env Vars (`psx-kmi30-api` & `psx-kmi30`)** | `api_env_has_production: false` · `spa_env_has_production: false` (`0` Production vars) | **100% UNTOUCHED** |
| **Vercel Edge WAF Drafts (`psx-kmi30-api`)** | `3 unpublished rule changes` (NOT published) | **100% UNTOUCHED** |
| **Local `main` Branch, SQLite DB & Stage 8 Benchmarks** | `main @ 3f62936`; SQLite (`767c6e36...`), Blind (`0c4c421e...`), OCR (`a56540a3...`) all exact SHA-256 match | **100% UNTOUCHED** |

---

## 8. Next Recommended Stage

1. **Close Remaining GitHub Actions Gate (5 minutes, owner interactive login):**
   - Run `git push -u origin stage11.3-cloud-staging` (sign in via Git Credential Manager), configure staging `DATABASE_URL` and `DATABASE_URL_DIRECT` repository secrets on `ayaanazam01/psx-kmi30-platform`, and run `daily_psx_sync.yml` via `workflow_dispatch` twice to confirm cloud-runner idempotency.
2. **Stage 12 — Controlled Production Cutover (Only After Explicit Cutover Authorization):**
   - Merge `stage11.3-cloud-staging` → `main`, provision or promote Production Neon DB (`sin1`) + read-only `psx_api_ro` Production env vars, deploy Production API (`sin1`) & Production SPA, switch GitHub Actions secrets to Production DB, publish reviewed Vercel Edge WAF rules (initially in `log` mode, then `deny`), and run post-cutover smoke tests.
