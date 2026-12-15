# STAGE 12.0: PRODUCTION READINESS AUDIT REPORT (READ-ONLY)

**Audit Timestamp (UTC / PKT):** `2026-12-15T19:35:00Z` (`2026-12-16T00:35:00+05:00` PKT)  
**Repository:** `https://github.com/ayaanazam01/psx-kmi30-platform` (`PUBLIC`)  
**Audited Release Candidate Branch:** `stage11.3-cloud-staging` (`bb2342ca9b912b22050e702b370aeff55c3c092a`)  
**Live Production Frontend (Audited Read-Only):** `https://psx-kmi30.vercel.app/` (`dpl_9qHt1vDBwcg1EU32P384dmYxuevZ`)  
**Live Production Backend (Audited Read-Only):** `https://psx-kmi30-api.vercel.app/` (`dpl_HGG39nVLhRGUEiv6iuG8QUTp35cC`)  
**Production Changes Executed During Stage 12.0:** **NONE (100% READ-ONLY AUDIT)**  
*(Zero deployments, zero DB writes, zero env-var changes, zero WAF publications, zero merges to `main`, zero workflow dispatches, zero benchmark edits.)*

---

## FINAL AUDIT VERDICT: `CONDITIONALLY READY`

The PSX KMI-30 platform's **core financial data, accounting gates, valuation/Shariah/ML integrity, PostgreSQL 18.7 schema/parity, and automated cloud sync pipeline are production-grade and proven live on Singapore cloud staging**. Upgrading Production from its current static `iad1` SQLite snapshot (`2,333 VERIFIED`, `2026-12-11` stale prices, zero security headers, zero WAF rules, ML labeled `EXPLORATORY`) to the Stage 11.5.1 Neon PostgreSQL release candidate (`3,021 VERIFIED`, `2026-12-15` live prices, `sin1` co-location, `ML: DISABLED`, `6/30 TRADE_READY` strictly separated from `BUY`) is strongly warranted.

However, this independent read-only audit identified **5 concrete pre-cutover blockers** (4 High, 1 Medium) and **5 operational hardening items** that **must be remediated before authorizing Stage 12 Production Cutover**:
1. **4 runtime Dependabot vulnerabilities in `react-router` (`6.30.6`)** + 15 dev/build alerts in `frontend/package-lock.json`.
2. **Public Neon hostname exposure on `GET /api/v1/system/status`** (`mask_database_url` preserves host) + **overly broad CORS regex (`psx-kmi30-*.vercel.app`) that simultaneously breaks the live secondary Production alias `undervalued-stock-prediction.vercel.app`**.
3. **Unprovisioned Production infrastructure & missing CI environment separation** (no Production Neon DB, `0` Production env vars, no remote `main` branch, no branch protection, and `0` GitHub Actions Environments — `daily_psx_sync.yml` uses shared repo-level secrets).
4. **Unpublished, log-only Vercel Edge WAF rules** (`active: null`; FastAPI in-memory rate limiting resets per Lambda container).
5. **PgBouncer-incompatible session advisory lock in `cloud_worker.py`** (`pg_try_advisory_lock` called over pooled `NullPool` session) + **1 brittle Pytest assertion (`187/188`)** that fails on brand-new trading days (`dual_source_matches_within_2pct == 0` when `new_prices_inserted == 30`).

---

## 1. Production Infrastructure Audit

Audited live via `vercel.cmd project ls`, `vercel.cmd ls`, `vercel.cmd inspect`, `vercel.cmd env ls`, `vercel.cmd integration list`, `vercel.cmd domains ls`, and live HTTP header probes:

### 1.1 Current Live Production vs. Staging Release Candidate

| Dimension | Current Live Production (Untouched) | Staging Release Candidate (`stage11.3-cloud-staging`) | Gap / Action |
|---|---|---|---|
| **Backend Project & Deployment** | `psx-kmi30-api` · `dpl_HGG39nVLhRGUEiv6iuG8QUTp35cC` (`o3mdp1c4v`, `2026-12-13`) | `dpl_FpJin2yFbjBpyotcVGN1C5iZNNKn` (`pl9bb33ji`, `2026-12-14`) | Ready to promote after blockers fixed |
| **Backend Serverless Region** | **`iad1` (US East)** (`x-vercel-id: sin1::iad1::...`, `24.28 MB`) | **`sin1` (Singapore)** (`vercel.json: "regions": ["sin1"]`, `31.3 MB`) | `sin1` proven `33.1×` faster with Neon `sin1` |
| **Backend Bundle Hygiene** | Static SQLite (`29.09 MB`) bundled | **`data/psx_kmi30.db` (`36.61 MB`) NOT in `.vercelignore`** (inflates Lambda to `31.3 MB` unnecessarily) | **Add `data/psx_kmi30.db` to `.vercelignore`** before Prod deploy (drops Lambda to ~15 MB) |
| **Backend Database** | Static bundled SQLite (`530754a5...`, `2,333 VERIFIED`, stale `2026-12-11` prices) | Live Neon PostgreSQL `18.7` (`sin1`, `3,021 VERIFIED`, `2026-12-15` live prices) | Provision dedicated Production Neon (`sin1`) |
| **Frontend Project & Deployment** | `psx-kmi30` · `dpl_9qHt1vDBwcg1EU32P384dmYxuevZ` (`30rucdx01`, `2026-12-13`) | `dpl_9FtwZjfc6MAdvrSuUzVaorPGkfKT` (`1esit4xyv`, `2026-12-14`) | Vite bundle `838.50 kB` (`236.21 kB` gzip) |
| **Production Aliases & Domains** | Backend: `psx-kmi30-api.vercel.app`, `psx-kmi30-api-ranaayaanazam2005-1245.vercel.app`<br>Frontend: `psx-kmi30.vercel.app`, **`undervalued-stock-prediction.vercel.app`**, `psx-kmi30-ranaayaanazam2005-1245.vercel.app`<br>Custom domains: **`0`** (`vercel domains ls`) | `frontend/vercel.json` strict CSP matches only `psx-kmi30.vercel.app`; `core.py` CORS does **not** allow `undervalued-stock-prediction.vercel.app` | **BLOCKER B2:** Redirect/retire legacy alias or explicitly handle in CORS + CSP |
| **Environment Separation** | **`0` Production env vars** on both `psx-kmi30-api` and `psx-kmi30` | `24` Preview-only vars on `psx-kmi30-api` (`DATABASE_URL_POOLED` Secret + Neon vars); `1` Preview-only var (`VITE_API_BASE_URL`) on `psx-kmi30` | Strict environment separation preserved; Production vars must be added in Stage 12 |
| **Vercel Plan Constraints** | Hobby (`ranaayaanazam2005-1245`, basic 2 vCPU / 8 GiB build, 3 custom WAF rules max, no IP Bypass) | Same team | Document Hobby WAF 3-rule cap & cold-start limits |

### 1.2 Exact Infrastructure Required for Dedicated Production Neon PostgreSQL

| Resource / Parameter | Exact Production Requirement | Quota / Cost Basis |
|---|---|---|
| **Neon Project Name** | `psx-kmi30-prod-db` (separate Neon project from `psx-kmi30-staging-db` `store_CNKkSTEgDqCP9sam`) | Neon Free (`free_v3`) allows up to `100` projects/account — **`$0/mo`** |
| **Region** | **AWS Singapore (`sin1` / `ap-southeast-1`)** — co-located with `vercel.json` `"regions": ["sin1"]` | Sub-20ms DB RTT; avoids `43s` cross-continent timeout |
| **Storage vs. Measured Footprint** | `~52 MB` migrated PostgreSQL 18.7 footprint vs. `512 MB–1 GB` Neon Free per-project cap | `~5–10%` utilization (~10–19× headroom) |
| **Compute Budget** | `100 CU-hours/month` dedicated per-project bucket (autoscaling `0.25–2 CU`, scale-to-zero after `5m` idle) | ~400 active hrs/mo @ 0.25 CU (`$0/mo`; monitor monthly usage — if traffic exceeds 100 CU-hr/mo, upgrade to Neon Launch usage-based plan) |
| **Database Roles** | (1) `neondb_owner` (migrations & cloud worker via `DATABASE_URL_DIRECT` ONLY — never served to API)<br>(2) `psx_api_ro` (`CONNECT`, `USAGE`, `SELECT` ONLY on all tables — bound via Production Secret `DATABASE_URL_POOLED`) | **CRITICAL:** `core.py:190` prioritizes `DATABASE_URL_POOLED` over Neon auto-injected `POSTGRES_URL`/`DATABASE_URL`. Failing to set `DATABASE_URL_POOLED` would expose `neondb_owner` to the API! |
| **Off-DB Backup Storage** | Neon Free PITR is **only `6 hours` (`1 GB` WAL)** — must pair with automated daily/weekly `pg_dump --format=custom` (`~4.2 MB`) stored in encrypted off-DB backup vault (`>=30d` retention) | Required because 6h PITR cannot recover from next-day logical errors |

---

## 2. Database Migration & Integrity Audit

Audited via read-only inspection of `alembic.ini`, `backend/migrations/env.py`, `backend/migrations/versions/20261214_02_stage11_2_cloud_postgres.py`, `backend/app/core.py`, `scripts/migrate_to_postgres.py`, `data/psx_kmi30.db`, and `data/backups/`:

### 2.1 Schema, Alembic Chain & Compatibility

| Check | Verified Evidence | Status |
|---|---|---|
| **Alembic Migration Chain** | 2 linear revisions: `166f244fc6ec` (`canonical_schema_v1`) → `20261214_02_cloud_pg` (`stage11_2_cloud_postgres_pipeline`, idempotent table/column/index guards + 4 PostgreSQL `VARCHAR` widenings). Wired to `get_direct_database_url()` with `NullPool`. | **PASS** |
| **ORM & Dialect Parity** | `18` SQLAlchemy ORM tables (`15` core + `pipeline_artifacts`, `pipeline_runs`, `pipeline_locks`) + `alembic_version` = `19` PostgreSQL tables. `core.py` enforces `postgresql+psycopg://` (`psycopg 3.3.10`), auto-appends `sslmode=require` on remote hosts, sets `NullPool` + `prepare_threshold=None` for PgBouncer/Vercel, and applies SQLite PRAGMAs strictly when `"sqlite" in mod_name`. | **PASS** |
| **Zero-SQLite-Fallback Guard** | On `VERCEL=1` or `ENVIRONMENT in ("production","preview","staging")`, missing Postgres URL returns `HTTP 503 DATABASE_UNCONFIGURED` (`core.py:207-213`). Unhandled `SQLAlchemyError` returns `HTTP 503 DATABASE_UNAVAILABLE` with zero credential leakage (`main.py:184-198`). | **PASS** |
| **Local SQLite Source Integrity** | `data/psx_kmi30.db` (`36.61 MB`, base file `SHA-256: 767c6e3620b6d13d7dae8a479a6f19f56fe8c0d19d21e80476e1235c01ca0773`): `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = []` (`0` orphans), `16` tables, `125,415` total rows (`39,258` `market_observations`, including `+30` Tuesday `2026-12-15` closes currently held in `data/psx_kmi30.db-wal`, `197,792` bytes, written by Windows Task Scheduler `\PSX_KMI30_Daily_Sync` at `2026-12-15 16:30 PKT`). | **PASS (Note WAL)** |
| **Migration Tooling (`scripts/migrate_to_postgres.py`)** | Opens SQLite strictly read-only (`?mode=ro`), enforces topological FK insert order across all `15` core tables, coerces booleans/dates/floats, resets all PostgreSQL `SERIAL` sequences via `setval(pg_get_serial_sequence(...))`, seeds `8` `pipeline_artifacts`, verifies SHA-256 of source SQLite unchanged post-migration, and supports `verify`, `parity` (`30/30`), `backup-pg`, and `restore-pg` using libpq env vars (zero CLI password exposure). | **PASS** |
| **Migration Source Choice for Prod** | **Recommended:** Migrate directly from the verified Staging Neon snapshot (`pg_dump --format=custom` of Staging Neon PG 18.7) OR checkpointed `data/psx_kmi30.db` (after running `PRAGMA wal_checkpoint(TRUNCATE)` on a copy) + `scripts/migrate_to_postgres.py verify` + `parity`. Migrating from `data/psx_kmi30.db` (or clean backup `psx_kmi30_pre_stage11_2_20261214_165952.db`) followed by a Production sync avoids copying any staging `pipeline_runs` history into Production! | **PASS (Clean Seed Strategy)** |
| **Local Backup Vault** | `12` timestamped SQLite backups in `data/backups/` (`pre_stage11_2` exact `767c6e36...`) + Staging Neon PG 18.7 `pg_dump`/`pg_restore` drill verified (`4.18 MB`, `restore_verified: true`). | **PASS** |
| **Neon PITR / Retention Risk** | Neon Free (`free_v3`) PITR history is **capped at `6 hours` / `1 GB` WAL**. Production cannot rely solely on Neon PITR for multi-day disaster recovery. | **MEDIUM (B6)** |

---

## 3. Application & Financial Integrity Validation

Audited against both local SQLite (`data/psx_kmi30.db`) and live Staging Neon Preview API (`dpl_FpJin2yFbjBpyotcVGN1C5iZNNKn`), plus full backend/frontend test suites:

### 3.1 Financial Data, Valuation, Shariah, Readiness & ML Gates

| Integrity Gate | Live Verified Evidence | Status |
|---|---|---|
| **30 KMI-30 Companies & Sectors** | `30/30` active KMI-30 tickers (`AIRLINK..TREET`) mapped across `14` active PSX sectors (`15` canonical sectors registered); `0` missing constituents. | **PASS** |
| **Financial Statement & Line-Item Provenance** | `3,373` statements (`3,021 VERIFIED`, `104 REVIEW_REQUIRED`, `248 REJECTED`); **`0` missing `source_doc_sha256`**, **`0` missing `publication_date`**; `47,480` line items tagged (`42,321 REPORTED`, `1,014 DERIVED`, `78 REPAIRED`, `4,067 UNVERIFIED`). | **PASS** |
| **Frozen Stage 8 Benchmarks** | Blind (`0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e`) and Extended OCR (`a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107`): exact SHA-256 match. | **PASS** |
| **Zero Fabricated / Rejected Fundamentals** | Checked `fundamental_metrics`: only `2` historical 2017 company-FY pairs (`FCCL 2017`, `GHNI 2017`) have non-null ratios without a `VERIFIED` statement, and both derive exclusively from `REVIEW_REQUIRED` PL/CF statements (`5` and `7` PL/CF margin metrics; all BS-dependent ratios remain `null`). **`0` metrics from `REJECTED` statements.** | **PASS** |
| **WACC Sovereign Floor & Macro Provenance** | `0` base-case valuations with `wacc < 13.85%` (`0 < 12.85%`). Live `/api/v1/market/macro`: `Rf = 12.85%` (`obs: 2026-11-04`), `Policy = 12.00%` (SBP Oct 27, 2026). | **PASS** |
| **Valuation & Multi-Model Consistency** | Spot-checked live Preview Neon valuations: `MEBL` (Bank RIM/PB/DDM, `FV 261.65` vs `540.88`, `RESEARCH_ONLY`), `PSO` (`TTM Q1 FY2027`, `FV 313.85` vs `353.08`, `WACC 13.85%`, `TRADE_READY`), `FFL` (`FV 4.76` vs `14.20`, **`Potentially Overvalued`** yet **`TRADE_READY`**), `DGKC` (`FV 265.40` vs `200.39`, `TRADE_READY`), `LUCK` (`FV 413.19` vs `419.30`, `TRADE_READY`), `OGDC` (`FY2026`, `FV 174.44` vs `283.85`, `RESEARCH_ONLY`). `30/30` screener populated with composite scores, ROE, and fair values. | **PASS** |
| **Shariah Screening Provenance** | Live Preview `/api/v1/shariah` exact 5-tier breakdown (`30/30`): `1 VERIFIED_ISLAMIC_BANK` (`MEBL`), `2 VERIFIED_NOTE_PASS` (`AIRLINK`, `PSO`), `21 PASS_CONSERVATIVE_PROXY`, `4 PROXY_FLAGGED_FOOTNOTE_REQUIRED` (`DGKC`, `HUBC`, `NML`, `OGDC`), `2 FAIL_VERIFIED_SCREEN`. | **PASS** |
| **TRADE_READY vs. BUY Separation** | `6/30 TRADE_READY` (`DGKC, FFL, GAL, GHNI, LUCK, PSO`), `24/30 RESEARCH_ONLY`, `0 INSUFFICIENT_VERIFIED_DATA`. Every single sampled valuation returns `investment_recommendation: "NONE_DECISION_SUPPORT_ONLY"`. Full backend+frontend source scan confirms **`0` code paths map `TRADE_READY` to `BUY`** (4 hits are explicit disclaimers and Vitest assertion verifying `FFL` overvalued `TRADE_READY` never shows `BUY`). | **PASS** |
| **ML Promotion Honesty Gate** | Live Preview `/api/v1/ml/experiments` & `/api/v1/universe/dashboard`: **`ml_promotion_status: "DISABLED"`**, `any_model_beats_baseline: false`, `ml_experiment_runs` with `beats_baseline=1`: **`0`**. (By contrast, legacy live Production still shows `status: "EXPLORATORY"`.) | **PASS** |

### 3.2 Automated Regression Suite Execution (Live Run During Stage 12.0)

| Suite | Command | Live Result | Finding |
|---|---|---|---|
| **Backend Pytest** | `py -m pytest -q backend/tests/` | **`187 passed, 1 failed` (`18.18s`)** | **BLOCKER B5 (Test Brittleness):** `test_stage10_security_cors_rate_limiting_shariah_and_live_monitor_health` (`backend/tests/test_integration_and_golden.py:1387`) failed `assert 0 == 30` on `dual_source_matches_within_2pct`. Root cause verified in `backend/app/services/market_data.py:1002-1008`: `dual_source_matches` only increments inside `if existing_same_day is not None:` (duplicate runs). On brand-new trading days (`2026-12-15`, synced locally by `\PSX_KMI30_Daily_Sync` at `11:30:59Z`), `new_prices_inserted == 30` and `duplicates_prevented == 0`, so `dual_source_matches_within_2pct` is legitimately `0`. Fix test to assert `new_prices_inserted + duplicates_prevented == 30` and `dual_source_matches_within_2pct == duplicates_prevented`. |
| **Frontend Vitest** | `npx.cmd vitest run` | **`8 passed (8)` (`4.03s`)** | **PASS** |
| **Frontend TypeScript** | `npx.cmd tsc --noEmit` | **`0 errors`** | **PASS** |
| **Frontend Production Build** | `npm.cmd run build` | **`0 errors`** (`12.11s`, `dist/assets/index-CgiUowRh.js` `838.50 kB` / `236.21 kB` gzip) | **PASS** *(chunk size >500 kB warning — non-blocking optimization)* |

---

## 4. Cloud Automation Audit & Forensic Investigation of Run `49577760825`

### 4.1 Forensic Root-Cause Analysis: Why Scheduled Run `49577760825` Started at `15:34:53 UTC` Instead of `11:30:00 UTC`

Independently inspected via `git log --format=fuller`, `git show b5fe481`, `gh api .../actions/runs/49577760825`, and `gh api .../actions/runs/49577760825/jobs`:

1. **Exact Timeline Reconstruction:**
   - `2026-12-14T18:58:57Z` (`977f66e`): First registration of `.github/workflows/daily_psx_sync.yml` (`cron: '30 11 * * 1-5'`) on brand-new public repository (`workflow_id: 454076166`).
   - `2026-12-14T20:29:12Z` (`6b75ea8`), `21:02:48Z` (`e10118f`), `21:22:36Z` (`b5fe481`): Three rapid staging cron edits testing temporary crons (`*/5`, `7,17,...`, `33 21 * * *`) alongside `30 11 * * 1-5`.
   - **`2026-12-15T15:34:53Z` (`49577760825`, `event: schedule`, `head_sha: b5fe481`):**
     - `run.created_at`: **`2026-12-15T15:34:53Z`**
     - `run.run_started_at`: **`2026-12-15T15:34:53Z`** (**`+0s`**)
     - `job.created_at`: **`2026-12-15T15:34:54Z`** (**`+1s`**)
     - `job.started_at`: **`2026-12-15T15:34:56Z`** (**`+3s`**)
     - `job.completed_at`: **`2026-12-15T15:42:06Z`** (`7m 10s`)
   - `2026-12-15T19:11:53Z` (`fcd521c`): Temporary `33 21 * * *` removed; workflow restored strictly to `cron: '30 11 * * 1-5'`.
2. **Definitive Proof of Cause (`created_at === run_started_at`):**
   - The `0s` delta between `run.created_at` and `run.run_started_at` and `3s` runner provisioning prove **there was ZERO runner queue delay, ZERO concurrency block, and ZERO workflow misconfiguration**.
   - The entire **`+4h 04m 53s` delay (`11:30:00Z → 15:34:53Z`)** occurred **upstream inside GitHub's central cron-dispatch service** due to:
     1. **New-repository schedule indexing warmup** (<24h after initial workflow creation and 3 cron rewrites within 1 hour), compounded by
     2. **GitHub Actions best-effort cron scheduling at peak `:30` slots** — official GitHub Actions documentation explicitly warns that `schedule` events are delayed during peak `:00`/`:30` UTC windows, may be **silently dropped with zero error or audit trail** under high load, and are **auto-disabled after 60 days of repository inactivity**.
3. **Data & Operational Impact:** Zero data loss or corruption occurred because PSX closes at `10:30 UTC` (`15:30 PKT`), so `15:34 UTC` (`20:34 PKT`) cleanly fetched all `30/30` official `2026-12-15` closes.
4. **Recommendation (Do Not Apply Until Cutover Prep):**
   - Shift cron off the `:30` mark to an off-minute such as **`37 11 * * 1-5`** (`16:37 PKT`),
   - Observe a second consecutive scheduled run at `11:30`/`11:37 UTC`, AND
   - Pair GitHub Actions with an **external dead-man's-switch / freshness monitor** (e.g., Healthchecks.io / UptimeRobot polling `GET /api/v1/health` for `stale_warning: false` & `price_lag_calendar_days <= 3`) so any silently dropped GitHub cron or 60-day inactivity disable alerts the operator immediately.

### 4.2 Cloud Worker Architecture & Locking Audit

| Component | Verified Implementation | Audit Finding |
|---|---|---|
| **Distributed Row Lease (`pipeline_locks`)** | `SELECT ... FOR UPDATE` + `expires_at` lease (`20m` TTL) + heartbeats between engines + automatic `recover_interrupted_runs()` (`RUNNING → INTERRUPTED`, proven live in `49577760825`). | **PASS** |
| **PostgreSQL Advisory Lock (`cloud_worker.py:79`)** | Calls `pg_try_advisory_lock(420301930)` on `db = SessionLocal()`. However, in GitHub Actions `DATABASE_URL` is a **Neon PgBouncer pooled URL**, so `SessionLocal` uses **`NullPool`**! **Session-level advisory locks are unsafe under PgBouncer transaction pooling** because connections detach/close on commit. | **BLOCKER B5 (Fix: bind `cloud_worker.py` to `get_direct_database_url()` OR replace session lock with `pg_try_advisory_xact_lock` inside the `pipeline_locks` lock acquisition transaction)** |
| **Idempotency & Duplicate Prevention** | `market_data.py` checks `(company_id, observation_date)` before insert; proven `30/30` duplicates prevented on repeated same-day runs (`49368122540`, `49381513219`) and `30/30` clean inserts on fresh trading day (`49577760825`). | **PASS** |
| **All 7 Downstream Analytics Refreshes** | Atomic batch-prefetched `fundamentals`, `valuation`, `quant_scorer`, `sector_intelligence`, `risk_analytics`, `market_analytics`, `ingestion_summary` completed in `5m 44s`–`7m 10s` (`timeout-minutes: 20`). | **PASS** |
| **Failure Handling & Alerts** | Durable `PipelineRun` ledger (`FAILED`/`INTERRUPTED` recorded on exceptions); GitHub Actions Step Summary + `::error::`/`::warning::` annotations; non-zero exit when `status in ("FAILED","INTERRUPTED")` or `tickers_failed > 3`. However, there is **no external email/Slack/webhook alert** beyond GitHub's default workflow-failure email. | **MEDIUM (Add webhook/uptime alert)** |
| **Staging vs. Production Workflow Secret Isolation** | Repository has **`0` GitHub Environments** (`environments: []`); `daily_psx_sync.yml` reads repo-level `secrets.DATABASE_URL` and `secrets.DATABASE_URL_DIRECT` (currently Staging Neon). | **BLOCKER B3 (Create GitHub `production` & `staging` Environments before cutover)** |
| **Local Windows Scheduler Coexistence** | `\PSX_KMI30_Daily_Sync` (`Ready`, `Last Run: 2026-12-15 4:30 PM`, `Last Result: 0`) writes only to local SQLite (`data/psx_kmi30.db-wal`), isolated from cloud Neon, but mutates local `live_monitor_checkpoint.json`. | **LOW (Document/disable or isolate after cloud prod cutover)** |

---

## 5. Security & Reliability Audit

### 5.1 Public Repository History, Secrets & GitHub Security Posture

| Security Control | Live Verified Evidence | Severity / Status |
|---|---|---|
| **GitHub Secret Scanning & Push Protection** | `secret_scanning: enabled`, `secret_scanning_push_protection: enabled`, **`0` Secret Scanning alerts**. | **PASS** |
| **Full Git History Secret Scan (`26` commits / `440` blobs)** | **`0` real passwords, DB URLs, API keys, or tokens** in any commit or blob. `HEAD` tracks `85` files with **`0` restricted files** (`.db`, `.pdf`, `.env`, `.bak`, `.dump`, `.zip`). Two benign/historical artifacts remain in pre-`b4d73cd` Git history only: (a) staging Neon endpoint hostname (no credentials) in `STAGE11_3_CLOUD_STAGING_REPORT.md` blobs `9bb50593`/`bf04e973` (redacted in `b4d73cd`), and (b) removed PDF `docs/PSX_KMI30_Complete_Project_Documentation.pdf` (`173c5942`, `<2 MB`). A synthetic unit-test fixture (`test_integration_and_golden.py:1448`) matched a URL pattern check and contains no real credentials. | **LOW (Use clean squash-merge or release commit onto `main` if desired; Production gets a brand-new Neon hostname)** |
| **Branch Protection & `main` Branch** | Remote `main` branch **does not exist yet** on GitHub; `stage11.3-cloud-staging` has **`protected: false`**. | **BLOCKER B3 (Push `main` & enable branch protection: PR required, no force push, no deletion)** |
| **GitHub Actions Permissions** | `default_workflow_permissions: "read"`, workflow pins `permissions: contents: read`, `can_approve_pull_request_reviews: false`. However, `allowed_actions: "all"` and `sha_pinning_required: false` (`actions/checkout@v4`, `setup-python@v5` use mutable tags rather than commit SHAs). | **LOW (Pin third-party actions to full commit SHAs)** |
| **Earlier User Classic PAT Exposure Reminder** | User previously uploaded a screenshot showing a classic GitHub PAT (`ghp_...`). Owner must confirm deletion at `github.com/settings/tokens` (`gh` OAuth keyring handles all CLI operations). | **HIGH (Owner Verification Required)** |

### 5.2 Application, Network, Headers, CORS, Rate Limiting & WAF Audit

| Layer | Live Verified Evidence | Severity / Status |
|---|---|---|
| **Authentication & Authorization** | Public stateless decision-support research API (`GET` + stateless `POST /valuation/{ticker}/simulate` — zero user accounts, zero write endpoints, `allow_credentials=False`). Database layer enforces least-privilege read-only `psx_api_ro` (`SELECT` only). | **PASS** |
| **Neon Hostname Exposure on Public `/api/v1/system/status`** | Live probe of Preview `/api/v1/system/status`: **`database_url` exposes the real Neon endpoint hostname** (`backend/app/main.py:422` → `mask_database_url` in `core.py:132`). | **BLOCKER B2 (Redact hostname to `***` or omit `database_url` in non-debug mode)** |
| **CORS Origin Regex & Legacy Alias Conflict** | `core.py:70`: `^https://psx-kmi30(?:-[a-z0-9-]+)?\.vercel\.app$` allows any external Vercel user's project named `psx-kmi30-*.vercel.app`, while **blocking** the live Production alias `https://undervalued-stock-prediction.vercel.app`. `frontend/vercel.json:6` also only applies strict CSP to `psx-kmi30.vercel.app`. | **BLOCKER B2 (Lock Production CORS to exact canonical host(s) & team-scoped preview pattern; 301-redirect or retire `undervalued-stock-prediction.vercel.app`)** |
| **Security Headers (Preview vs. Prod)** | **Live Prod (`o3mdp1c4v`):** missing CSP, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `X-RateLimit-*`.<br>**Staging (`pl9bb33ji` + `1esit4xyv`):** all 6 headers present (`HSTS max-age=31536000; includeSubDomains`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, strict API & SPA `Content-Security-Policy`). | **PASS on Staging** *(Note: disable `/docs` & `/redoc` when `DEBUG=False` since `CSP: default-src 'none'` blocks Swagger CDN scripts anyway)* |
| **API Rate Limiting & Vercel Edge WAF** | FastAPI in-memory `_RATE_BUCKETS` (`120 GET/min`, `30 POST/min`) works per instance (`429 + Retry-After`) but **resets across Vercel serverless instances/cold starts**. Meanwhile, `psx-kmi30-api` Edge WAF has **`active: null`** and `3` unpublished draft changes all in **`action: "log"`** (`Rate limit API (Edge)` `240/60s`, `Block exploit probes`, OWASP CRS `gen/rce/sqli/xss`). `psx-kmi30` frontend has `active: null, draft: null` (automatic Vercel L3/L4/L7 DDoS active). | **BLOCKER B4 (Publish Edge WAF during cutover: validate in `log` mode, add 3rd Hobby rule for `POST /api/v1/valuation/` at `30/60s`, then switch to `rate_limit`/`deny`)** |

### 5.3 Dependency Vulnerability Audit (Frontend & Backend)

- **Python Backend (`pyproject.toml` runtime & worker):** **`0` Dependabot alerts**. Installed versions are current (`fastapi 0.162.5`, `starlette 1.10.0`, `uvicorn 0.54.0`, `pydantic 2.14.3`, `sqlalchemy 2.1.8`, `psycopg 3.3.10`, `requests 2.34.2`, `httpx 0.28.1`, `alembic 1.20.1`, `python-multipart 0.0.33`).
- **Frontend (`frontend/package-lock.json`):** **`19` open GitHub Dependabot alerts** (`4 critical, 4 high, 10 moderate, 1 low`; `npm audit`: `3 critical, 2 high, 3 moderate = 8` advisories):

| Scope | Package (Installed) | Alerts | Highest Severity | Summary & Patched Target |
|---|---|---:|---|---|
| **RUNTIME (Shipped to Browser!)** | `react-router` / `react-router-dom` (`6.30.6`) | **4** (#6, #7, #16, #17) | **HIGH** | ReDoS in `matchPath`/`matchRoutes` (#17), tab & backslash open redirects (#16, #7), SSR `deserializeErrors` constructor injection (#6). **Patched:** `>= 7.18.3` |
| **Development (Build/Test Only)** | `tinypool` (`0.8.4`) | 2 (#8, #9) | **CRITICAL** | Prototype pollution to RCE in worker/run options. **Patched:** `>= 2.1.2` |
| **Development (Build/Test Only)** | `vitest` (`1.6.1`) | 1 (#3) | **CRITICAL** | Arbitrary file read/exec if Vitest UI server listening. **Patched:** `>= 3.2.6` |
| **Development (Build/Test Only)** | `cross-spawn` (`7.0.6`) | 3 (#15, #18, #19) | **CRITICAL** | Windows command/argument injection. **Patched:** `>= 7.1.1` |
| **Development (Build/Test Only)** | `vite` (`5.4.21`) & `launch-editor` | 8 (#2, #4, #5, #10–#14) | **HIGH** | Dev-server path traversal, `fs.deny` bypass, `launch-editor` escapes. **Patched:** `vite >= 6.4.4` |
| **Development (Build/Test Only)** | `esbuild` (`0.21.5`) | 1 (#1) | **MEDIUM** | Dev-server cross-origin request exposure. **Patched:** `>= 0.25.0` |

**Impact:** The **4 `runtime` `react-router` alerts (BLOCKER B1)** ship directly inside the Production SPA bundle (`dist/assets/index-*.js`) and MUST be resolved before Production cutover (upgrading `react-router-dom` to `7.18.3+`, plus upgrading `vite`, `vitest`, `esbuild`, `tinypool`, and `cross-spawn` in the same PR — Dependabot has already staged 5 branches on GitHub).

---

## 6. Consolidated Blocker & Remediation Register

| ID | Severity | Domain | Confirmed Blocker / Finding | Impact if Unresolved | Exact Remediation Before Stage 12 Cutover |
|---|---|---|---|---|---|
| **B1** | **HIGH (Blocker)** | Security (Frontend Deps) | **4 runtime CVEs in `react-router 6.30.6`** (`#17 HIGH` ReDoS, `#16`/`#7 MEDIUM` open redirects, `#6 MEDIUM`) + 15 dev CVEs (`vite`, `vitest`, `tinypool`, `cross-spawn`, `esbuild`). | Vulnerable routing library ships directly into public Production SPA bundle. | Upgrade `react-router-dom` (`>=7.18.3`), `vite` (`>=6.4.4`), `vitest` (`>=3.2.6`), `cross-spawn` (`>=7.1.1`); re-run `vitest`, `tsc`, `npm run build`, and live Playwright E2E. |
| **B2** | **HIGH (Blocker)** | Security (API Exposure & CORS/Alias) | (a) `GET /api/v1/system/status` exposes Neon DB hostname via `mask_database_url` (`core.py:132`); (b) CORS regex `^https://psx-kmi30(?:-[a-z0-9-]+)?\.vercel\.app$` matches rogue third-party Vercel apps while blocking live alias `undervalued-stock-prediction.vercel.app`. | Leaks managed DB endpoint identity; allows rogue-origin CORS reads; breaks visitors on legacy Production alias. | Mask host in `mask_database_url` (or omit `database_url` when `not DEBUG`); tighten CORS to exact canonical host + team-scoped preview regex (`-ranaayaanazam2005-1245`); 301-redirect or retire `undervalued-stock-prediction.vercel.app`. |
| **B3** | **HIGH (Blocker)** | Infra & CI Isolation | No dedicated Production Neon DB (`0` Prod env vars), no remote `main` branch, `0` branch protection rules, `0` GitHub Actions Environments (repo-level DB secrets point to Staging). | Cannot deploy Production DB without risking Staging/Prod cross-contamination or unreviewed pushes to `main`. | Provision `psx-kmi30-prod-db` (`sin1`), configure `DATABASE_URL_POOLED` (`psx_api_ro`) in Vercel Production ONLY, push & protect `main`, create GitHub `production` & `staging` Environments in `daily_psx_sync.yml`. |
| **B4** | **HIGH (Blocker)** | Edge Security (WAF) | Vercel Edge WAF on `psx-kmi30-api` has **`active: null`** (`3` unpublished drafts in `log` mode); no dedicated Edge limit for `POST /valuation/*/simulate`. | In-memory FastAPI rate limiter resets across serverless containers, leaving API exposed to distributed abuse. | Add 3rd Hobby WAF rule for `POST /api/v1/valuation/` (`30 req/60s`), publish all 3 rules in `log` mode during cutover smoke test, then enforce `rate_limit`/`deny`. |
| **B5** | **MEDIUM (Blocker)** | DB Locking & Test Gate | (a) `cloud_worker.py:79` calls session-level `pg_try_advisory_lock` on pooled `NullPool` session (PgBouncer-unsafe); (b) `test_integration_and_golden.py:1387` fails (`187/188`) on brand-new trading days (`dual_source_matches_within_2pct == 0`). | Advisory lock does not persist across pooled transactions; regression CI gate breaks every day after fresh close. | Bind `cloud_worker.py` to `get_direct_database_url()` (or `pg_try_advisory_xact_lock`); fix test assertion to check `new_prices_inserted + duplicates_prevented == 30` and restore `188/188` Pytest pass. |
| **H1** | **MEDIUM (Hardening)** | Backup & DR | Neon Free (`free_v3`) PITR window is **only `6 hours` (`1 GB` WAL)**. | Multi-day logical corruption or accidental data wipe cannot be recovered from Neon PITR alone. | Add scheduled off-DB logical backup (`pg_dump --format=custom`, `>=30d` retention) + monthly restore drill. |
| **H2** | **MEDIUM (Hardening)** | Scheduler Reliability | GitHub `schedule` had `+4h 04m` dispatch delay on `49577760825` (`:30` peak slot + new-repo warmup) and can silently drop runs or disable after 60d idle. | Silent missed daily sync without alert. | Shift cron to off-minute (`37 11 * * 1-5`) and add external uptime/freshness heartbeat checking `/api/v1/health` (`stale_warning`, `price_lag_calendar_days`). |
| **H3** | **LOW (Hardening)** | Bundle & Attack Surface | (a) `data/psx_kmi30.db` (`36.61 MB`) missing from `.vercelignore`; (b) `/docs` & `/redoc` active under `CSP: default-src 'none'`; (c) GitHub Actions use mutable `@v4`/`@v5` tags; (d) owner must confirm deletion of previously screenshot classic PAT. | Larger Lambda cold starts; broken Swagger UI exposed; supply-chain best-practice gap. | Add `data/psx_kmi30.db` to `.vercelignore`; disable `/docs` & `/redoc` when `DEBUG=False`; pin GitHub Actions to commit SHAs; confirm PAT revocation. |

---

## 7. Audit Conclusion

Production remains **100% untouched** (`o3mdp1c4v` & `30rucdx01`). Once Blockers **B1–B5** are closed on `stage11.3-cloud-staging` (re-verifying `188/188` Pytest, `8/8` Vitest, `0` runtime Dependabot alerts, and Staging Preview E2E), the platform is ready to execute the step-by-step zero-downtime procedure in [`STAGE12_0_PRODUCTION_CUTOVER_PLAN.md`](STAGE12_0_PRODUCTION_CUTOVER_PLAN.md) upon explicit Production Cutover authorization.
