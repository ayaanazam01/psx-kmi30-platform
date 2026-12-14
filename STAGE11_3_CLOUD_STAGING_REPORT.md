# STAGE 11.3: CLOUD STAGING PROVISIONING & END-TO-END VALIDATION REPORT

**Date:** 2026-12-14 (PKT / UTC+5)  
**Platform:** PSX KMI-30 Fundamental Intelligence & Equity Valuation Platform (`C:\FYP2`)  
**Git Release Branch:** `stage11.3-cloud-staging` (`main` preserved untouched at `3f62936`)  
**Production Impact:** **NONE** *(Production deployments `o3mdp1c4v` & `30rucdx01`, production SQLite bundle `530754a5...`, production env vars (`0`), and staged WAF drafts (`3 unpublished rule changes`) verified 100% untouched before and after all Stage 11.3 work)*  
**Original SQLite DB & Frozen Stage 8 Benchmarks (Verified Untouched):**
- `data/psx_kmi30.db`: `767c6e3620b6d13d7dae8a479a6f19f56fe8c0d19d21e80476e1235c01ca0773` (**MATCH**)
- `data/golden_set/independent_frozen_blind_benchmark.json`: `0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e` (**MATCH**)
- `data/golden_set/independent_frozen_ocr_extended_benchmark.json`: `a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107` (**MATCH**)

---

## FINAL VERDICT: `CONDITIONALLY READY`
*(**Cloud Neon Singapore + Vercel Preview Staging is LIVE and 100% end-to-end verified across all 30 KMI-30 companies.** One external prerequisite remains before full cloud scheduling & production cutover: GitHub authentication on `ayaanazam01` + owner authorization to create/connect a dedicated private repository so `.github/workflows/daily_psx_sync.yml` can execute `workflow_dispatch` from GitHub Actions runners.)*

### Clear Separation: Live Cloud Execution vs. Remaining External Requirement
- **Live Cloud Infrastructure Provisioned & Verified Today (Zero Production Changes, `$0.00` Cost):**
  1. **Neon PostgreSQL 18.7 Provisioned in Singapore (`sin1` / `ap-southeast-1`, Free `free_v3`, Preview-ONLY):** Store `store_CNKkSTEgDqCP9sam` (`psx-kmi30-staging-db`), `52 MB` (`10.1%` of `512 MB` free tier), attached strictly to `Preview` on `psx-kmi30-api` (`0` Production env vars).
  2. **Complete `125,383`-Row Historical Migration to Cloud Neon:** Alembic `166f244fc6ec -> 20261214_02_cloud_pg` applied live on Neon PG `18.7`; **`15/15` tables matched**, **`8/8` `pipeline_artifacts` seeded**, **`9/9` financial/market aggregates matched**, **`0` FK orphans**.
  3. **Least-Privilege Read-Only Role (`psx_api_ro`) & TLS 1.3 Verified on Neon Pooler:** `DELETE` denied (`ro_write_denied = true`), client-side TLS active (`ssl_in_use = true`), stored as Preview-only Secret `DATABASE_URL_POOLED`.
  4. **`30 / 30` SQLite ↔ Cloud Neon Parity Verified:** `0` discrepancies across all 30 valuations, ratios, screener, dashboard, Shariah 5-tier classification, sectors, portfolio risk, and ML `DISABLED` gate.
  5. **Vercel Preview API (`dpl_C4qsQhPHYNyWG5TgnCQ2KuzZdgX9`) & Preview SPA (`dpl_BjnTQBjZsGUq4yxgMXwsgL3yNPhL`) Live on Neon:** Preview SPA JS bundle embeds the Preview Staging API URL (`VITE_API_BASE_URL` Preview-only), Preview API serves `X-Db-Backend: postgresql` / `nullpool_serverless` / `PostgreSQL 18.7` with `30/30` live cloud E2E parity (`0` mismatches), strict CORS rejection of `evil-attacker.vercel.app`, and `6/6` security headers + rate limiting.
  6. **Automated Cloud Worker & Backup/Restore Verified Live Against Cloud Neon:** Executed **3 full 30-company PSX/PUCARS runs** directly against live `dps.psx.com.pk` + cloud Neon Singapore (`30/30` succeeded, `30/30` duplicates prevented, `0` errors), proven live lock contention (`LOCK_CONTENTION`), expired-lease crash recovery (`RUNNING -> INTERRUPTED`), **zero-redeploy live propagation** to the Preview API, and a real **PostgreSQL 18.7 `pg_dump` (`4.18 MB`) + isolated `pg_restore` drill** (`30` companies, `3,021` verified statements, `39,228` market observations, `8` artifacts).
  7. **Security Hardening Applied & Verified (`188/188` Pytest):** Hardened `scripts/migrate_to_postgres.py` (`cmd_backup_pg` / `cmd_restore_pg`) to pass `libpq` credentials strictly via environment variables (`PGHOST`/`PGUSER`/`PGPASSWORD`/`PGSSLMODE`) instead of CLI arguments so error traces can never expose a DSN, and deleted all temporary scratch credential files.
- **Sole Remaining External Prerequisite (Requires User Authorization):**
  - **GitHub Authentication & Private Repository Authorization (`github.com/ayaanazam01`):** Public GitHub API inspection confirmed `ayaanazam01` has only 2 unrelated public repositories (`DSA-Project`, `HyperspectralAnalysisIntroduction` — untouched). Because `gh` CLI is not installed and Windows Credential Manager holds zero GitHub credentials, private repositories cannot be inspected and code cannot be pushed or run on GitHub Actions until the owner authenticates GitHub and authorizes either an existing private repo URL or creation of a new private repository (e.g., `ayaanazam01/psx-kmi30-platform`).

---

## 1. Actual Neon Provisioning Evidence (LIVE CLOUD)

| Check | Live Verified Output (`vercel.cmd`, CLI `65.16.0`, user `ranaayaanazam2005-1245`) | Status |
|---|---|---|
| Marketplace Installation Command | `vercel.cmd install neon --name psx-kmi30-staging-db --billing-plan free_v3 --meta region=sin1 --meta auth=false -e preview --no-env-pull --no-claim --non-interactive` (`exit 0`) | **PROVISIONED LIVE** |
| Store & Installation IDs | Store ID: **`store_CNKkSTEgDqCP9sam`** · Config ID: `icfg_y2hsusKfvfvsYFraE0ZSPiQU` · Status: `available` | **VERIFIED LIVE** |
| Region, Engine & Plan | AWS Singapore **`sin1` / `ap-southeast-1`** · **`PostgreSQL 18.7 (1a43115)`** · Plan: **`free_v3` (`$0/mo`, `512 MB` storage)** | **VERIFIED LIVE** |
| Environment Scope Isolation | Connected strictly to **`psx-kmi30-api` → `Preview` ONLY** (`vercel.cmd env ls`: `0` Production env vars) | **VERIFIED ISOLATED** |
| Masked Connection Endpoints | Pooled: `postgresql+psycopg://***@ep-dark-rain-bi2rlwml-pooler.c-5.ap-southeast-1.aws.neon.tech/neondb`<br>Direct: `postgresql+psycopg://***@ep-dark-rain-bi2rlwml.c-5.ap-southeast-1.aws.neon.tech/neondb` | **VERIFIED LIVE** |
| Separate Least-Privilege Roles | Owner/Worker role (`neondb_owner`, direct URL) used strictly for Alembic/migrations/cloud-worker writes; dedicated **`psx_api_ro`** role created (`REVOKE ALL`, `GRANT USAGE`, `GRANT SELECT`, `ALTER DEFAULT PRIVILEGES`) and stored as Preview-only Secret **`DATABASE_URL_POOLED`** (`Hidden`). Live test confirmed `cur_user = psx_api_ro`, `tls_ssl_in_use = true`, `DELETE FROM companies` denied (`ro_write_denied = true`). | **VERIFIED LIVE** |
| Live Neon Database Size | **`52 MB`** (`54,452,224` bytes = **`10.1%`** of `512 MB` Free Tier) | **VERIFIED LIVE** |

---

## 2. GitHub Repository & Workflow Status

| Item | Verified State |
|---|---|
| **GitHub Profile Inspected** | `https://github.com/ayaanazam01` — public API confirmed 2 unrelated public repositories: `ayaanazam01/DSA-Project` and `ayaanazam01/HyperspectralAnalysisIntroduction`. Neither was touched or pushed to. |
| **Authentication & Private Repos** | `gh` CLI = **NOT INSTALLED** · `~/.ssh` = **NOT PRESENT** · Windows Credential Manager = **0 GitHub entries** (`git credential-manager get` prompted interactive browser login and was aborted). Private repos on `ayaanazam01` cannot be inspected without owner login. Per policy, no new GitHub repository was created without explicit authorization. |
| **Local Release Branch** | **`stage11.3-cloud-staging`** preserved cleanly with all Stage 11.2 + 11.3 commits (`main` untouched at `3f62936`, `clean-refactor` at `25fe568`, `main-archive-old` at `efddf67`). No remote or branch was overwritten. |
| **Sensitive File Exclusion** | `.env.local`, `frontend/.env.local`, `data/psx_kmi30.db`, `logs/daily_sync.log`, `release_artifacts/`, and `FINANCIAL DATASET/` remain gitignored; zero credentials committed. |
| **Workflow Configuration** | [`.github/workflows/daily_psx_sync.yml`](.github/workflows/daily_psx_sync.yml) is committed with least-privilege `permissions: contents: read`, `concurrency` lock, `pip install ".[worker]"`, `alembic upgrade head`, and `python scripts/run_pipeline.py --mode cloud-sync --trigger-source github_actions`. |
| **GitHub Actions Cloud `workflow_dispatch`** | **PENDING OWNER GITHUB AUTH & REPO AUTHORIZATION** — once authenticated and pushed to an authorized private repository with staging `DATABASE_URL` and `DATABASE_URL_DIRECT` secrets, `workflow_dispatch` can be executed twice immediately on GitHub runners. |

---

## 3. Database Migration Counts & Integrity (LIVE CLOUD NEON)

Executed `scripts/migrate_to_postgres.py` (`cmd_migrate` + `cmd_verify`) directly from `data/psx_kmi30.db` (`767c6e36...0773`) into cloud Neon Singapore (`PostgreSQL 18.7`, duration `2m3s`, exit `0`):

| Verification Dimension | SQLite Source (`data/psx_kmi30.db`) | Cloud Neon Singapore (`neondb`, PG 18.7) | Status |
|---|---|---|---|
| **Alembic Schema Revision** | `20261214_02_cloud_pg` | `166f244fc6ec -> 20261214_02_cloud_pg` (HEAD) | **EXACT MATCH** |
| **Relational Tables Migrated** | `15` tables · **`125,383` rows** | `15` tables · **`125,383` rows** (all PK min/max identical) | **15/15 MATCH** |
| **Core Table Counts** | `sectors: 15`, `companies: 30`, `index_memberships: 30`, `financial_statements: 3,373`, `financial_line_items: 47,480`, `fundamental_metrics: 24,754`, `shariah_screenings: 230`, `market_observations: 39,228`, `corporate_actions: 219`, `valuation_runs: 179`, `factor_scores: 30`, `ml_experiment_runs: 4`, `data_quality_issues: 5,549`, `ingestion_logs: 3,047`, `statement_audit_log: 1,215` | Identical across all 15 tables | **EXACT MATCH** |
| **Cloud Research Artifacts (`pipeline_artifacts`)** | `8` processed/raw JSON files | **`8 / 8` rows seeded** (`live_monitor_checkpoint`, `market_summary`, `risk_analytics`, `sector_intelligence`, `ml_experiment_results`, `valuation_summary`, `ingestion_summary`, `macro_rates`) | **8/8 SEEDED** |
| **Financial & Market Aggregates** | `VERIFIED/REVIEW/REJECTED = 3,021 / 104 / 248`<br>`SUM(close_price_pkr) = 9,052,505.67`<br>`SUM(intrinsic_value_pkr) = 46,157.95`<br>`MAX(observation_date) = 2026-12-14` | Exact match (`0.0` diff on prices & valuations; `SUM(normalized_value_pkr)` float rel-diff `2.03e-15`) | **9/9 MATCH** |
| **Referential Integrity (7 FK Orphan Checks)** | `0` orphans | **`0` orphans** | **PASS** |
| **Original SQLite & Frozen Benchmarks** | Untouched | SQLite `767c6e36...`, Blind `0c4c421e...`, OCR `a56540a3...` verified bit-for-bit unchanged | **PASS** |

---

## 4. SQLite / Cloud Neon Calculation Parity (`30 / 30` EXACT)

Executed `cmd_parity` comparing local SQLite RC vs. live cloud Neon Singapore via the **`psx_api_ro` pooled URL**:
- **`parity_exact`:** **`true`**
- **Companies Compared:** **`30 / 30`**
- **`/api/v1/valuation/{T}` Exact Match:** **`30 / 30`** (`0` discrepancies across `fair_value`, `wacc`, `base_period`, `upside_pct`, `margin_of_safety`, `confidence`, `trade_readiness`, `circular_debt_haircut_per_share`)
- **`/api/v1/ratios/{T}` Exact Match:** **`30 / 30`** (`0` discrepancies)
- **Trade-Readiness Partition:** **`6 / 30 TRADE_READY`** (`DGKC, FFL, GAL, GHNI, LUCK, PSO`), `24 / 30 RESEARCH_ONLY` (never equated to `BUY`)
- **Shariah 5-Tier Classification:** Exact match across all 30 stocks
- **ML Promotion Gate:** Strictly **`DISABLED`** (`any_model_beats_baseline: false`)

---

## 5. Vercel Preview Deployment Details (LIVE CLOUD, PREVIEW-ONLY)

Both Preview deployments were built strictly **without `--prod`** (`productionUrl: null`, `environment: preview`), protected by `vercel_authentication`, and verified live via `vercel.cmd curl`:

| Project | Live Preview Deployment ID & URL | Build | Preview-Only Env Vars | Live Cloud Verification (`vercel.cmd curl`) |
|---|---|---|---|---|
| **Staging Backend API (`psx-kmi30-api`)** | **`dpl_C4qsQhPHYNyWG5TgnCQ2KuzZdgX9`**<br>`https://psx-kmi30-cyanm00jp-ranaayaanazam2005-1245.vercel.app` | `19s` (`READY`) | `DATABASE_URL_POOLED` (`Secret`, `psx_api_ro` pooled URL) + Neon Preview vars (`0` Production vars) | - **`/api/v1/health`:** `HTTP/1.1 200 OK`, `environment: "preview"`, `db_backend: "postgresql"`, `db_pool_mode: "nullpool_serverless"`, `db_server_version: "18.7"`, `database: "healthy"`, `db_integrity: "ok"`, `statements_verified: 3021`, `newest_price_date: "2026-12-14"`, `price_lag_calendar_days: 0`.<br>- **`/api/v1/system/status`:** All `8/8` `db_artifacts` live from Neon; masked URL `postgresql+psycopg://***@ep-dark-rain-bi2rlwml-pooler.c-5.ap-southeast-1.aws.neon.tech/neondb`; reflects live cloud-worker runs with **zero redeploy**.<br>- **Headers & CORS:** `X-Db-Backend: postgresql`, `HSTS`, `DENY`, `nosniff`, `Referrer-Policy`, `X-Ratelimit-Limit: 120`; rejects `https://evil-attacker.vercel.app` (`acao: null`), allows Preview SPA & Production SPA origins. |
| **Staging Frontend SPA (`psx-kmi30`)** | **`dpl_BjnTQBjZsGUq4yxgMXwsgL3yNPhL`**<br>`https://psx-kmi30-6fo87xzdt-ranaayaanazam2005-1245.vercel.app` | `24s` (`READY`) | `VITE_API_BASE_URL` = Preview API URL (`0` Production vars) | - **`GET /`:** `HTTP/1.1 200 OK` + `6/6` security headers.<br>- **Compiled JS Asset (`/assets/index-ChFWXsIV.js`):** Verified directly that the deployed bundle embeds `https://psx-kmi30-cyanm00jp-ranaayaanazam2005-1245.vercel.app` (never production API). |

*(Note: `frontend/vercel.json` retains strict production `Content-Security-Policy` `connect-src 'self' https://psx-kmi30-api.vercel.app` so production security is never loosened with wildcard `*.vercel.app`; for interactive browser testing against Preview URLs, add an exact staging custom domain alias in a future staging-specific config rather than opening wildcards.)*

---

## 6. Automated Cloud-Worker Execution Evidence (LIVE AGAINST CLOUD NEON)

Executed `backend.app.services.cloud_worker.run_cloud_sync_pipeline` live against **`dps.psx.com.pk` + cloud Neon Singapore (`PostgreSQL 18.7`)**:

| Execution | Trigger Source & Run ID | Result & Live Evidence |
|---|---|---|
| **Live 30-Stock Run #1** | `stage11_3_neon_cloud_run1` (`sync_20261214_173252_d207b0`, `1m24s`) | **`SUCCESS`** · `30/30` tickers succeeded (`0` failed), `0` new prices inserted, **`30/30` duplicates prevented**, `0` pending PUCARS filings, `0` alerts, `latest_price_date: 2026-12-14`. |
| **Live 30-Stock Run #2 (Idempotency)** | `stage11_3_neon_cloud_run2` (`sync_20261214_173420_dcbfc6`, `1m23s`) | **`SUCCESS`** · **`30/30` duplicates prevented**, identical row counts (`39,228` `market_observations`), proving full cloud idempotency. |
| **Live Lock Contention** | `stage11_3_neon_lock_test` (while active lease held on Neon) | **`LOCK_CONTENTION`** — cleanly blocked overlapping job via Neon `pipeline_locks` + PostgreSQL advisory lock. |
| **Live Expired-Lease Crash Recovery** | `crash_sim` (`neon_orphan_recovery_1797269752`) → `stage11_3_neon_recovery` (`sync_20261214_173554_a51b2b`) | Orphaned `RUNNING` row automatically recovered to **`INTERRUPTED`** (`"Recovered after interrupted worker execution (lock lease expired)."`), followed by clean `SUCCESS`. |
| **Clean 30-Stock Baseline & Zero-Redeploy Check** | `stage11_3_neon_clean_baseline` (`sync_20261214_174117_a3fa23`, `1m20s`) | **`SUCCESS`** (`30/30` tickers, `30/30` dual-source matches `<=2%`, `30/30` duplicates prevented). Immediately visible on live Vercel Preview API `/api/v1/system/status` with **zero Vercel redeployment**. |
| **GitHub Actions Cloud Runner** | `.github/workflows/daily_psx_sync.yml` | **PENDING** GitHub auth & private repo authorization (Section 2). |

---

## 7. Security, Backup & Restoration Verification

- **Database Security & RBAC (Live Cloud Neon):**
  - Least-privilege `psx_api_ro` read-only role verified on Neon pooler (`DELETE FROM companies` denied); TLS active (`ssl_in_use = true`).
  - Zero credentials committed to Git or present in any report; all temporary scratch `.env` and dump files deleted after testing (`neon_preview.env`, `neon_ro.env`, `neon_staging_backup.dump`).
  - **Security Bug Caught & Fixed in Stage 11.3:** `scripts/migrate_to_postgres.py` (`cmd_backup_pg`, `cmd_restore_pg`) previously passed the DSN as a CLI argument to `pg_dump`/`pg_restore`; refactored to `_libpq_env()` passing `PGHOST`/`PGPORT`/`PGUSER`/`PGPASSWORD`/`PGDATABASE`/`PGSSLMODE` via process environment with masked error reporting.
- **Live Cloud Neon `pg_dump` & `pg_restore` Drill (PostgreSQL `18.7`):**
  - Client: official EnterpriseDB `pg_dump (PostgreSQL) 18.7` matching Neon server `18.7`.
  - Cloud Dump: **`4,379,735 bytes` (`4.18 MB`)**, `SHA-256: 5586ccb155d0feeef2fe7a7575cceae74ec329aea9516c8b4b4bd9cb17f479f5`.
  - Isolated `pg_restore` into local PG `18.7` (`psx_kmi30_restore_test`): **`companies = 30`**, **`verified_statements = 3,021`**, **`market_observations = 39,228`**, **`pipeline_artifacts = 8`**, **`restore_verified = true`**.
- **Outage / Fail-Closed & Reconnection Proof:**
  - Verified live on Vercel Preview (`dpl_2dc7kDdnJa3tFqNSaqREbaYZdMxb`) that missing cloud DB returns **HTTP `503 DATABASE_UNCONFIGURED`** (zero silent SQLite fallback) with `Cache-Control: no-store`.
  - Verified live PostgreSQL outage → `503` → automatic `pool_pre_ping` reconnection (`200 -> 503 -> 200`, `0` credential leaks) in Stage 11.2.
- **Post-Hardening Regression Gate:** **`188 / 188` Pytest passed** (`21.32s`, `0` failures, `0` skipped); Frontend **`8 / 8` Vitest**, `tsc --noEmit`, and Vite production build (`0` errors).

---

## 8. End-to-End Frontend / API Staging Results (LIVE CLOUD)

Verified live against **`https://psx-kmi30-cyanm00jp-ranaayaanazam2005-1245.vercel.app`** (backed by cloud Neon Singapore `psx_api_ro`) vs. local SQLite Release Candidate:

| Endpoint / Surface | Live Cloud Staging Result | Parity vs. Local RC |
|---|---|---|
| Preview SPA (`/`, `/assets/index-ChFWXsIV.js`) | `200 OK`, embeds Staging Preview API URL (`spa_preview_targets_staging_api: true`) | **PASS** |
| `GET /api/v1/universe/dashboard` | `30` constituents, `market_data_as_of: 2026-12-14`, `trade_ready_tickers: [DGKC, FFL, GAL, GHNI, LUCK, PSO]` | **EXACT MATCH** |
| `GET /api/v1/screener` (all 30 stocks × 9 metrics) | `30` rows (`price_pkr`, `fair_value`, `upside_pct`, `margin_of_safety`, `composite_score`, `kmi30_rank`, `trade_readiness_status`, `base_period`, `shariah_compliant`) | **`0` MISMATCHES (`30/30`)** |
| `GET /api/v1/shariah` | Full 5-tier classification summary (`1` Islamic Bank, `2` Verified Note Pass, `19` Pass Conservative Proxy, `6` Proxy Flagged, `2` Verified Fail) | **EXACT MATCH** |
| `GET /api/v1/sectors` | All sectors & aggregates live from Neon `pipeline_artifacts` | **EXACT MATCH** |
| `GET /api/v1/ml/experiments` | `ml_promotion_status: "DISABLED"`, `any_model_beats_baseline: false`, `risk_analytics` live from Neon | **EXACT MATCH** |
| Deep Sector Spot Checks (`MEBL, PSO, LUCK, SSGC, SYS, OGDC`) | `/valuation`, `/ratios`, `/financials` (`3` statements each), `/companies/{T}/provenance` (`200` paginated records each) — exact `fair_value`, `wacc`, and `trade_readiness` match (`PSO` `313.8 PKR`, `TTM (Q1 FY2027)`) | **6/6 EXACT MATCH** |

---

## 9. Costs & Remaining Account Requirements

### Costs Incurred in Stage 11.3: **`$0.00`**
- Neon Postgres Staging (`store_CNKkSTEgDqCP9sam`, `free_v3`, `sin1`, `52 MB / 512 MB`): **`$0 / month`**
- Vercel Hobby Preview deployments (`psx-kmi30-api` + `psx-kmi30`): **`$0 / month`**
- Planned GitHub Actions (`~44 min/mo` vs. `2,000` free private min/mo): **`$0 / month`**
- Zero paid upgrades accepted or triggered.

### Exact Remaining Requirement to Unlock GitHub Actions Cloud Scheduling
1. **GitHub Authentication & Private Repository Authorization (`ayaanazam01`):**
   - Authorize creating a new **private** repository (e.g., `https://github.com/ayaanazam01/psx-kmi30-platform`) — or share the URL of an existing private repo — and sign in via Git Credential Manager / `gh auth login`.
   - Once authorized and pushed on `stage11.3-cloud-staging`, add staging `DATABASE_URL` and `DATABASE_URL_DIRECT` to Repository → Settings → Secrets → Actions and run two real cloud `workflow_dispatch` jobs to close the final automation gate before requesting Production Cutover authorization.

---

## 10. Production Isolation & Rollback Evidence

Independently captured **before** (`17:07 UTC`) and **after** (`17:41 UTC`) all Stage 11.3 Neon provisioning, migrations, Preview deployments, and live worker runs:

| Production Asset | Pre-Stage-11.3 Baseline | Post-Stage-11.3 Live Verification | Isolated? |
|---|---|---|---|
| **Live Production API (`psx-kmi30-api.vercel.app`)** | `o3mdp1c4v` (`db_sha256: 530754a5...`, `2,333` VERIFIED, `environment: "development"`) | `o3mdp1c4v` — **`200 OK`**, `db_sha256: 530754a5fe24e4e8...`, `2,333` VERIFIED, `environment: "development"` | **100% UNTOUCHED** |
| **Live Production SPA (`psx-kmi30.vercel.app`)** | `30rucdx01` (`200 OK`, `875` B) | `30rucdx01` — **`200 OK`**, `875` B | **100% UNTOUCHED** |
| **Production Env Vars (`api` & `spa`)** | `0` Production env vars | **`api_env_has_production: false`**, **`spa_env_has_production: false`** (every new var is `Preview` ONLY) | **100% UNTOUCHED** |
| **Vercel Edge WAF Drafts (`psx-kmi30-api`)** | `3 unpublished rule changes` | **`3 unpublished rule changes`** (NOT published) | **100% UNTOUCHED** |
| **Local `main`, SQLite DB & Stage 8 Benchmarks** | `main @ 3f62936`; DB `767c6e36...`; Blind `0c4c421e...`; OCR `a56540a3...` | **`main @ 3f62936`**; all 3 SHA-256 hashes **MATCH** (`6` rollback SQLite backups intact under `data/backups/`) | **100% UNTOUCHED** |

**Staging Cleanup / Rollback Commands (Zero Production Impact):**
- Remove Preview deployments: `vercel.cmd rm dpl_C4qsQhPHYNyWG5TgnCQ2KuzZdgX9 --yes` and `vercel.cmd rm dpl_BjnTQBjZsGUq4yxgMXwsgL3yNPhL --yes`.
- Remove Neon staging store if ever retiring staging: `vercel.cmd integration remove psx-kmi30-staging-db`.
- Return local workspace to untouched `main`: `git checkout main`.
