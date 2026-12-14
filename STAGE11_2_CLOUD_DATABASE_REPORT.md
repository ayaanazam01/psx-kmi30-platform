# STAGE 11.2: PERSISTENT CLOUD DATABASE & AUTOMATED PRODUCTION DATA PIPELINE REPORT

**Date:** 2026-12-14 (PKT / UTC+5)  
**Platform:** PSX KMI-30 Fundamental Intelligence & Equity Valuation Platform (`C:\FYP2`)  
**Production Deployment Action:** **NONE** *(Production NOT modified; cloud database NOT provisioned without credentials/authorization)*  
**Pre-Stage-11.2 SQLite Backup (Preserved):** `data/backups/psx_kmi30_pre_stage11_2_20261214_165952.db` (`SHA-256: 767c6e3620b6d13d7dae8a479a6f19f56fe8c0d19d21e80476e1235c01ca0773`)  
**Original SQLite DB Integrity:** `data/psx_kmi30.db` verified **100% bit-for-bit untouched** (`SHA-256: 767c6e3620b6d13d7dae8a479a6f19f56fe8c0d19d21e80476e1235c01ca0773`)  
**Frozen Stage 8 Benchmarks (Verified Untouched):**
- `data/golden_set/independent_frozen_blind_benchmark.json`: `0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e` (**MATCH**)
- `data/golden_set/independent_frozen_ocr_extended_benchmark.json`: `a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107` (**MATCH**)

---

## FINAL VERDICT: `READY FOR CLOUD STAGING`

Every dual-database compatibility layer, Alembic migration, SQLite-to-PostgreSQL migration pipeline, cloud-worker locking/recovery mechanism, DB-backed artifact store, zero-SQLite-fallback production guard, RBAC read-only access check, live outage/reconnection test, 30-company parity audit, and backend/frontend regression gate has been **implemented and verified locally against a real PostgreSQL 17.4 server** (`188/188` Pytest, `8/8` Vitest, `0` TS/Vite build errors, `30/30` valuation & ratio parity, `125,383/125,383` rows migrated with `0` discrepancies).

**Clear Separation of Status:**
- **Implemented & Verified Locally (Real PostgreSQL 17.4 + SQLite):** All code, Alembic schema migrations, full historical migration, 30-company parity, `pg_dump`/`pg_restore`, 24-thread concurrent `NullPool` serverless testing, least-privilege `psx_api_ro` RBAC, `VERCEL=1` `503` unconfigured/outage handling, automatic `pool_pre_ping` reconnection, and cloud-worker lease locking/crash recovery/failure honesty.
- **Requires External Cloud Setup & Credentials (NOT Yet Provisioned):** Connecting a GitHub remote, provisioning Neon Postgres via Vercel Marketplace (`vercel integration list` currently reports `No resources found`), injecting `DATABASE_URL_POOLED` / `DATABASE_URL` / `DATABASE_URL_DIRECT` secrets into Vercel & GitHub Actions, executing staging migration + a cloud `workflow_dispatch` test, and authorizing production deployment.

---

## 1. Selected Cloud Database Provider & Technical Justification

Audited live via `vercel.cmd integration list`, `vercel.cmd install neon --help`, and `vercel.cmd install supabase --help` (`No resources found` currently provisioned on account `ranaayaanazam2005-1245`):

| Criterion | **Neon Postgres (SELECTED)** | Supabase Postgres (Runner-Up) | Prisma Postgres | Railway Postgres |
|---|---|---|---|---|
| **Vercel Marketplace Native** | **Yes** (`vercel install neon`, official `@vercel/postgres` successor) | Yes (`vercel install supabase`) | Yes (`vercel install prisma`) | External |
| **Serverless Pooling** | Built-in **PgBouncer** (`*-pooler.*.aws.neon.tech`, `10k` pooled conns) + unpooled direct URL for migrations | Supavisor (`:6543` pooled) + direct | Built-in PgBouncer (`pooled.db.prisma.io`) | External / PgBouncer add-on |
| **Idle / Availability Behavior** | **Scale-to-zero with instant auto-wake (~300–500 ms)** — zero manual unpause | Free tier **hard-pauses after 7 days inactivity** (manual unpause required) | Always-on usage-billed | Always-on (credit-metered) |
| **Free Tier Storage vs Our DB** | **`512 MB`** (`free_v3`) vs our measured **`52 MB`** PG 17.4 DB (**`10.1%`** used — ~10x headroom) | `500 MB` (`free`) | Free tier with operation caps | Trial credit only (`$5/mo` Hobby) |
| **Regions Near Pakistan** | **`sin1` (Singapore)**, `fra1` (Frankfurt), `lhr1` (London) | `bom1` (Mumbai), `sin1` (Singapore), `fra1` | Multi-region | Multi-region |
| **Backups & PITR** | Instant Copy-on-Write branching + **24h PITR (Free)** / 7–30d PITR (Launch/Scale) + standard `pg_dump` | Daily logical backups (Pro `$25/mo`), `pg_dump` | Managed backups | Volume snapshots + `pg_dump` |
| **FastAPI / SQLAlchemy Fit** | Standard PostgreSQL 17 wire protocol (`postgresql+psycopg://`, **zero vendor lock-in**) | Standard PostgreSQL wire protocol | Standard PostgreSQL wire protocol | Standard PostgreSQL wire protocol |

**Decision:** **Neon Postgres (`free_v3`, region `sin1`)** is selected as the primary production database because it avoids Supabase Free's 7-day hard inactivity pause, provides built-in PgBouncer transaction pooling + separate direct migration URLs via Vercel Marketplace, supports `sin1` low-latency hosting for Pakistan/PSX traffic, fits our measured `52 MB` dataset comfortably inside `512 MB` (`~10%` utilization), and retains **100% standard PostgreSQL portability** via `psycopg` v3 (switching to Supabase or AWS RDS requires changing only `DATABASE_URL`).

---

## 2. Architecture & Data-Flow Explanation

```mermaid
flowchart LR
    PSX["Official PSX Data Portal & PUCARS"] --> Worker["Scheduled Cloud Worker<br/>(GitHub Actions cron 16:30 PKT<br/>or Local Windows Task Scheduler)"]
    Worker --> Lock["Distributed Lease Lock<br/>(pipeline_locks + pg_try_advisory_lock)"]
    Lock --> Val["Financial Validation & Circuit-Breaker Guards<br/>(Zero Fabrication · Immutability · Deduplication)"]
    Val --> PG["Persistent Cloud PostgreSQL 17<br/>(Neon Postgres — 15 Core Tables +<br/>pipeline_artifacts · pipeline_runs · pipeline_locks)"]
    PG --> Engines["Research Engines (Worker Only)<br/>Market Analytics · Fundamentals/Shariah ·<br/>Valuation · Quant · Sector · Risk"]
    Engines --> PG
    PG --> Pool["Neon PgBouncer Pooled Endpoint<br/>(TLS sslmode=require · psx_api_ro Read-Only Role)"]
    Pool --> API["Vercel Serverless FastAPI<br/>(NullPool · prepare_threshold=None ·<br/>Zero Bundled SQLite Fallback · 503 on Outage)"]
    API --> UI["Vercel React SPA<br/>(Dynamic DB Backend · Freshness & Sync Failure Alerts)"]
```

**Key Architectural Elimination of Static Production Drift:**
1. **Zero Stale Static DB in Production:** On `VERCEL=1` / `ENVIRONMENT=production`, `core.py` requires a PostgreSQL URL and refuses silent fallback to bundled SQLite (`HTTP 503 DATABASE_UNCONFIGURED`), unless an explicit emergency break-glass flag (`ALLOW_LEGACY_SQLITE_PRODUCTION=1`) is intentionally enabled.
2. **Zero Stale `data/processed/*.json` in Production:** All 8 dynamic processed snapshots (`live_monitor_checkpoint`, `market_summary`, `risk_analytics`, `sector_intelligence`, `ml_experiment_results`, `valuation_summary`, `ingestion_summary`, `macro_rates`) are stored in **`pipeline_artifacts`** inside PostgreSQL with SHA-256 version hashes and a 30-second TTL cache that invalidates automatically whenever the worker updates PostgreSQL. File fallback is automatically disabled when `DB_BACKEND == "postgresql"` or `VERCEL=1`.
3. **Heavy Work Strictly Outside API Requests:** Ordinary serverless API requests remain strictly read-only (`SELECT` only — verified with read-only PostgreSQL role `psx_api_ro`). All PSX fetching, valuation, fundamental, quant, sector, and risk refreshes run exclusively in the scheduled cloud worker (`scripts/run_pipeline.py --mode cloud-sync`).

---

## 3. Modified Files & Implementation Details

| File | Stage 11.2 Changes Implemented |
|---|---|
| [`pyproject.toml`](pyproject.toml) | Added slim `psycopg[binary]>=3.2.0` (~3 MB wheel) to base runtime dependencies; added `[project.optional-dependencies].worker` (`alembic`, `beautifulsoup4`, `lxml`, `pandas`, `numpy`, `scipy`, `scikit-learn`) so cloud workers run full analytics without OCR/PyMuPDF/XGBoost. |
| [`backend/app/core.py`](backend/app/core.py) | Added `normalize_database_url()` (`postgres://` → `postgresql+psycopg://` + automatic `sslmode=require` on remote hosts), `is_pooled_postgres_url()`, `mask_database_url()`, `resolve_runtime_database_config()` (with zero-SQLite-fallback production guard), `build_sqlalchemy_engine()` (`NullPool` + `prepare_threshold=None` for PgBouncer/Vercel; `QueuePool` + `pool_pre_ping=True` for persistent workers), dialect-safe `ensure_phase7_schema()`, 3 new ORM tables (`PipelineArtifact`, `PipelineRun`, `PipelineLock`), DB-first `upsert_pipeline_artifact()` / `load_pipeline_artifact()` cache layer, and widened 4 strict PostgreSQL `VARCHAR` columns discovered during real PG 17.4 testing (`corporate_actions.source` → `255`, `data_quality_issues.entity_id` → `255`, `ingestion_logs.status` → `60`, `statement_audit_log.action` → `80`). |
| [`backend/migrations/env.py`](backend/migrations/env.py) & [`backend/migrations/versions/20261214_02_stage11_2_cloud_postgres.py`](backend/migrations/versions/20261214_02_stage11_2_cloud_postgres.py) | Wired Alembic to `get_direct_database_url()` (non-pooled direct URL); created idempotent, dialect-safe v2 migration adding all Stage 7–11 columns, `statement_audit_log`, `pipeline_artifacts`, `pipeline_runs`, `pipeline_locks`, composite lookup indexes (`ix_mo_comp_date`, `ix_vr_comp_scen_model`), and PostgreSQL `ALTER COLUMN` widenings. |
| [`scripts/migrate_to_postgres.py`](scripts/migrate_to_postgres.py) | Reproducible CLI with 5 commands: `migrate` (read-only SQLite source, Alembic upgrade, topological FK-safe inserts preserving exact PKs, PostgreSQL `setval` sequence synchronization, artifact seeding), `verify` (row counts, PK bounds, 9 financial/market aggregates, 7 FK orphan checks, benchmark checks), `parity` (30-company FastAPI response comparator), `backup-pg` (`pg_dump --format=custom`), and `restore-pg` (`pg_restore`). |
| [`backend/app/services/cloud_worker.py`](backend/app/services/cloud_worker.py) | Implemented `acquire_pipeline_lock()` / `heartbeat_pipeline_lock()` / `release_pipeline_lock()` (`pipeline_locks` lease + PostgreSQL `pg_try_advisory_lock`), `recover_interrupted_runs()`, `seed_processed_artifacts_to_db()`, and `run_cloud_sync_pipeline()` executing `PSX/PUCARS → DB → 7 Research Engines → pipeline_artifacts → pipeline_runs` with atomic `FAILED` recording on errors. |
| [`backend/app/services/market_data.py`](backend/app/services/market_data.py) | Added optional `db_session` parameter to `sync_psx_daily_and_pucars()`, DB-first previous-checkpoint loading for ephemeral cloud runners, `pipeline_artifacts` upsert, and guarded disk checkpoint writes so PG/subset runs never clobber local workspace JSON. |
| [`backend/app/main.py`](backend/app/main.py) | Added dialect-safe PostgreSQL/SQLite `/api/v1/health` (returns HTTP **`503`** when unconfigured or unhealthy), global `SQLAlchemyError` `503` handler (zero credential leakage), DB-backed `_build_freshness_snapshot()` separating `last_successful_sync_utc` from `last_run_status`/`last_run_failed`, `X-DB-Backend` header, and `/api/v1/system/status` exposing `recent_pipeline_runs` & `db_artifacts`. |
| [`backend/app/api/market_and_research.py`](backend/app/api/market_and_research.py) & [`backend/app/api/fundamentals_and_valuation.py`](backend/app/api/fundamentals_and_valuation.py) | Switched all 6 processed JSON lookups (`market_summary`, `sector_intelligence`, `ml_experiment_results`, `risk_analytics`, `ingestion_summary`, `macro_rates`) to DB-first `load_pipeline_artifact(db, ...)` and passed `db=db` into `evaluate_trade_readiness()`. |
| [`scripts/run_pipeline.py`](scripts/run_pipeline.py) & [`.github/workflows/daily_psx_sync.yml`](.github/workflows/daily_psx_sync.yml) | Added `--mode cloud-sync [--dry-run] [--force-refresh] [--trigger-source]` and upgraded GitHub Actions workflow to install `pip install ".[worker]"`, verify `secrets.DATABASE_URL` + TLS + frozen benchmarks, run `alembic upgrade head`, execute locked `cloud-sync`, and publish DB-backed alert annotations & Step Summary. |
| [`frontend/src/components/ui.tsx`](frontend/src/components/ui.tsx) & [`frontend/src/pages/ResearchSystemPages.tsx`](frontend/src/pages/ResearchSystemPages.tsx) | Replaced hardcoded `"SQLite"` sidebar label with live `PostgreSQL` / `SQLite` / `DB Unconfigured` badge, added `Sync Status` indicator that turns red on `FAILED`/`INTERRUPTED` or DB outage (never displaying green on failures), and added recent `pipeline_runs` ledger + failure alert banner to `DataQualityPage`. |
| [`backend/tests/test_integration_and_golden.py`](backend/tests/test_integration_and_golden.py) | Added Stage 11.2 regression tests covering Neon/Supabase URL normalization, TLS enforcement, credential masking, `NullPool` serverless routing, `VERCEL=1` zero-SQLite-fallback guard, DB artifacts, distributed lease locking, and expired-lease crash recovery. |

---

## 4. Migration Results & Integrity Comparisons (Real PostgreSQL 17.4)

Executed against an isolated local **PostgreSQL 17.4** server (`127.0.0.1:55432`, `psx_kmi30_staging`) directly from read-only `C:\FYP2\data\psx_kmi30.db` (`SHA-256: 767c6e3620b6d13d7dae8a479a6f19f56fe8c0d19d21e80476e1235c01ca0773`):

### 4.1 Real Schema Defects Caught During First PostgreSQL Migration Pass
Real PostgreSQL strict type enforcement immediately caught **4 `VARCHAR` length overflows** that SQLite silently tolerated (transaction rolled back cleanly with zero partial writes):
- `corporate_actions.source`: `VARCHAR(100)` vs actual `131` chars → widened to `VARCHAR(255)`
- `data_quality_issues.entity_id`: `VARCHAR(100)` vs actual `120` chars → widened to `VARCHAR(255)`
- `ingestion_logs.status`: `VARCHAR(20)` vs actual `37` chars → widened to `VARCHAR(60)`
- `statement_audit_log.action`: `VARCHAR(40)` vs actual `42` chars → widened to `VARCHAR(80)`

### 4.2 Verified Full Historical Migration (`15 / 15` Tables · `125,383` Rows · `16s`)

| Table | SQLite Rows (Min–Max ID) | PostgreSQL 17.4 Rows (Min–Max ID) | Exact Match |
|---|---:|---:|:---:|
| `sectors` | `15` (`1–15`) | `15` (`1–15`) | **PASS** |
| `companies` | `30` (`1–30`) | `30` (`1–30`) | **PASS** |
| `index_memberships` | `30` (`1–30`) | `30` (`1–30`) | **PASS** |
| `financial_statements` | `3,373` (`65–7196`) | `3,373` (`65–7196`) | **PASS** |
| `financial_line_items` | `47,480` (`844–91467`) | `47,480` (`844–91467`) | **PASS** |
| `fundamental_metrics` | `24,754` (`1–24754`) | `24,754` (`1–24754`) | **PASS** |
| `shariah_screenings` | `230` (`1–230`) | `230` (`1–230`) | **PASS** |
| `market_observations` | `39,228` (`1–39228`) | `39,228` (`1–39228`) | **PASS** |
| `corporate_actions` | `219` (`1–219`) | `219` (`1–219`) | **PASS** |
| `valuation_runs` | `179` (`1–179`) | `179` (`1–179`) | **PASS** |
| `factor_scores` | `30` (`1–30`) | `30` (`1–30`) | **PASS** |
| `ml_experiment_runs` | `4` (`1–4`) | `4` (`1–4`) | **PASS** |
| `data_quality_issues` | `5,549` (`1–5549`) | `5,549` (`1–5549`) | **PASS** |
| `ingestion_logs` | `3,047` (`1–3047`) | `3,047` (`1–3047`) | **PASS** |
| `statement_audit_log` | `1,215` (`1–1215`) | `1,215` (`1–1215`) | **PASS** |
| **Total Migrated Relational Rows** | **`125,383`** | **`125,383`** | **`15/15 PASS`** |
| `pipeline_artifacts` (seeded) | — | **`8`** (`live_monitor_checkpoint`, `market_summary`, `risk_analytics`, `sector_intelligence`, `ml_experiment_results`, `valuation_summary`, `ingestion_summary`, `macro_rates`) | **PASS** |
| **PostgreSQL 17.4 Disk Size** | `36.61 MB` (SQLite) | **`52 MB`** (`54,226,067` B incl. indexes) | **PASS** |

### 4.3 Financial Aggregate & Foreign-Key Integrity Proof (`9 / 9` Aggregates · `0` Orphans)
- `VERIFIED` / `REVIEW_REQUIRED` / `REJECTED` statements: **`3,021 / 104 / 248`** (exact match)
- `SUM(financial_line_items.normalized_value_pkr)`: `2,706,440,814,558,874.5` vs `2,706,440,814,558,880.0` (`rel_diff = 2.03e-15`, IEEE-754 double ULP)
- `SUM(market_observations.close_price_pkr)`: **`9,052,505.67 == 9,052,505.67`** (`rel_diff = 0.0`)
- `SUM(valuation_runs.intrinsic_value_pkr)`: **`46,157.95 == 46,157.95`** (`rel_diff = 0.0`)
- `MAX(market_observations.observation_date)`: **`2026-12-14 == 2026-12-14`**
- `shariah_screenings` compliant rows: **`170 == 170`** · `ml_experiment_runs` `beats_baseline`: **`0 == 0`**
- Foreign-key orphan checks across all 7 child tables: **`0` orphans**
- Original SQLite DB untouched: **`SHA-256` identical before & after (`767c6e36...0773`)**

---

## 5. SQLite vs. PostgreSQL Calculation & API Parity (`30 / 30` Exact Match)

Executed via `py scripts/migrate_to_postgres.py parity`:

| Parity Scope | SQLite Result | PostgreSQL 17.4 Result | Discrepancies |
|---|---|---|---:|
| **All 30 Company Valuations (`/api/v1/valuation/{T}`)** | `30/30` | **`30/30` exact match** (`fair_value`, `wacc`, `cost_of_equity`, `base_period`, `basis`, `upside_pct`, `margin_of_safety`, `circular_debt_haircut_per_share`, `divergence_warning`, `trade_readiness`) | **`0`** |
| **All 30 Company Ratios (`/api/v1/ratios/{T}`)** | `30/30` | **`30/30` exact match** (`basis`, `latest_fy`, `ttm_revenue`, `ttm_pat`, `metric_count`) | **`0`** |
| **Screener & Top-5 Quant Ranks (`/api/v1/screener`)** | `30` stocks | `30` stocks, identical top-5 scores & ranks | **`0`** |
| **Dashboard & Trade-Readiness (`/api/v1/universe/dashboard`)** | `6/30 TRADE_READY` (`DGKC, FFL, GAL, GHNI, LUCK, PSO`) | Identical `6/30 TRADE_READY` & total market cap | **`0`** |
| **Shariah Provenance (`/api/v1/shariah`)** | `1` Bank / `2` Audited Note / `21` Conservative / `4` Proxy Flag / `2` Verified Fail | Identical 5-tier counts | **`0`** |
| **Sector Intelligence (`/api/v1/sectors`)** | Exact match | Exact match | **`0`** |
| **ML Honesty Gate (`/api/v1/ml/experiments`)** | `DISABLED` (`any_beats=False`) | **`DISABLED`** (`any_beats=False`) | **`0`** |

---

## 6. Scheduled Pipeline Execution Evidence

### 6.1 Locally Verified Cloud Worker Against Real PostgreSQL 17.4
Executed `run_cloud_sync_pipeline()` directly against live PostgreSQL 17.4 (`psx_kmi30_staging`):
- **Live PSX Sync + 7-Engine Refresh:** `run_status = "SUCCESS"`, `duplicates_prevented = 3` (verified against `2026-12-14` live PSX quotes), refreshed all 7 engines directly into PostgreSQL & `pipeline_artifacts`: `market_analytics`, `fundamentals_and_shariah`, `valuation_engine`, `quant_scorer`, `sector_intelligence`, `risk_analytics`, `ingestion_summary`.
- **Concurrent Overlap Protection:** Holding `acquire_pipeline_lock()` caused a concurrent worker invocation to return **`LOCK_CONTENTION`** immediately without mutating DB state.
- **Interrupted Worker Crash Recovery:** Seeding an expired `PipelineLock` + orphaned `PipelineRun(status='RUNNING')` caused the next run to cleanly reclaim the lease, transition the orphaned run to **`INTERRUPTED`** (`recovered_interrupted_runs = 1`), and finish `SUCCESS`.
- **Failure Status Honesty:** Simulating an upstream PSX `ConnectionError` persisted `PipelineRun(status='FAILED')`; `/api/v1/health` immediately reported `data_freshness.last_run_failed = true` and `last_run_status = "FAILED"`, while preserving the prior `last_successful_sync_utc` timestamp (never displaying a failed sync as successful).
- **Local Windows Task Scheduler Fallback (`\PSX_KMI30_Daily_Sync`):** Verified in Stage 11.1 across 2 live runs (`Last Result: 0`, `30` `2026-12-14` prices inserted on Run 1, `30/30` duplicates prevented on Run 2).

### 6.2 Cloud Scheduler Status (GitHub Actions — Configured, Not Yet Executed in Cloud)
- [`.github/workflows/daily_psx_sync.yml`](.github/workflows/daily_psx_sync.yml) is configured for Mon–Fri `16:30 PKT` (`cron: '30 11 * * 1-5'`) + `workflow_dispatch`, uses `pip install ".[worker]"`, enforces `secrets.DATABASE_URL` (no SQLite fallback), runs `alembic upgrade head`, and runs `python scripts/run_pipeline.py --mode cloud-sync --trigger-source github_actions`.
- **Not yet executed in GitHub Actions** because no GitHub remote is connected and `secrets.DATABASE_URL` / `secrets.DATABASE_URL_DIRECT` have not yet been configured on GitHub.

---

## 7. Security, Concurrency, Outage & Backup Verification

| Verification | Execution Result Against Real PostgreSQL 17.4 |
|---|---|
| **Least-Privilege Read-Only API Role (`psx_api_ro`)** | Granted `USAGE` + `SELECT` only (`REVOKE ALL` first). FastAPI served `/api/v1/health`, `/api/v1/screener`, `/api/v1/valuation/PSO`, `/api/v1/valuation/MEBL`, `/api/v1/ratios/LUCK`, `/api/v1/shariah` cleanly; `DELETE FROM companies` was **DENIED** by PostgreSQL (`permission denied for table companies`). |
| **Concurrent Serverless Requests (`VERCEL=1`, `NullPool`)** | Fired **`24` concurrent threaded requests** (8 workers) against FastAPI in `VERCEL=1` `nullpool_serverless` mode: **`24/24` HTTP `200`**, `0` pool errors, `0` heavy offline libs imported, `Cache-Control: no-store` on `/health`, `Cache-Control: public, max-age=60` on data routes. |
| **Zero Accidental SQLite Fallback in Production** | Booted FastAPI with `VERCEL=1` and NO `DATABASE_URL`: `/api/v1/health` returned **HTTP `503`** (`db_backend: "unconfigured"`, `database: "unconfigured"`) and `/api/v1/screener` returned **HTTP `503`** (`DATABASE_UNCONFIGURED`). |
| **Live PostgreSQL Outage & Automatic Reconnection** | Pre-outage: `/api/v1/health` **`200`** (`online`), `/api/v1/valuation/PSO` **`200`** (`313.8`). After hard `pg_ctl -m fast stop`: `/api/v1/health` **`503`** (`unhealthy`), `/api/v1/screener` **`503`** (`DATABASE_UNAVAILABLE`), **`credential_leaked: false`**. After PostgreSQL restart: automatic `pool_pre_ping` reconnection restored `/api/v1/health` **`200`** (`healthy`) and `/api/v1/valuation/PSO` **`200`** (`313.8`). |
| **TLS & Credential Security** | `normalize_database_url()` auto-appends `sslmode=require` on all non-localhost PostgreSQL URLs; `mask_database_url()` strips credentials in `/api/v1/system/status` & logs; `0` secrets committed in Git or bundled in frontend JS. |
| **PostgreSQL Backup & Restore (`pg_dump` / `pg_restore`)** | `pg_dump --format=custom` produced `4.38 MB` archive (`4,378,789` B, `SHA-256: 42c3d5d5c1714919cd387784ca0ccd8013ea991a35c1fc4308130947c7aae78f`); `pg_restore` into clean `psx_kmi30_restore_test` verified `30` companies, `3,021` verified statements, `39,228` observations, `8` DB artifacts (`restore_verified: true`). |
| **Full Regression Suites** | **Backend Pytest:** **`188 passed, 0 failed, 0 skipped`** (`22.97s`). **Frontend:** `tsc --noEmit` `0` errors, **`8/8` Vitest passed**, `vite build` `0` errors (`236.21 kB` gzip). |

---

## 8. Outstanding Cloud Configuration Requirements (Staging Onboarding Steps)

Execute these steps in order when ready to onboard cloud staging (none have been run yet because they require cloud provisioning/authorization):

1. **Commit & Push to GitHub:**
   ```powershell
   git add -A
   git commit -m "Stages 8-11.2: Data quality closure, operational gates, and cloud PostgreSQL architecture"
   git remote add origin <YOUR_GITHUB_REPO_URL>
   git push -u origin main
   ```
2. **Provision Neon Postgres via Vercel Marketplace (Staging/Prod):**
   ```powershell
   cd C:\FYP2
   vercel.cmd install neon --name psx-kmi30-db --billing-plan free_v3 --meta region=sin1 --meta auth=false -e preview -e production
   ```
   *(Inspect provisioned env vars via `vercel.cmd env ls` — Neon sets `DATABASE_URL` (pooled) and `DATABASE_URL_UNPOOLED` (direct).)*
3. **Migrate & Verify Historical Data Into Neon Postgres:**
   ```powershell
   $env:PYTHONPATH="C:\FYP2"
   py scripts/migrate_to_postgres.py migrate --source C:\FYP2\data\psx_kmi30.db --target $env:DATABASE_URL_UNPOOLED
   py scripts/migrate_to_postgres.py verify  --source C:\FYP2\data\psx_kmi30.db --target $env:DATABASE_URL_UNPOOLED
   py scripts/migrate_to_postgres.py parity  --source C:\FYP2\data\psx_kmi30.db --target $env:DATABASE_URL_UNPOOLED
   ```
4. **Create Least-Privilege Read-Only API Role on Neon (Recommended Hardening):**
   ```sql
   CREATE ROLE psx_api_ro LOGIN PASSWORD '<STRONG_GENERATED_PASSWORD>';
   REVOKE ALL ON SCHEMA public FROM psx_api_ro;
   GRANT USAGE ON SCHEMA public TO psx_api_ro;
   GRANT SELECT ON ALL TABLES IN SCHEMA public TO psx_api_ro;
   ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO psx_api_ro;
   ```
   Set the pooled `psx_api_ro` URI as `DATABASE_URL_POOLED` on Vercel `psx-kmi30-api` (`vercel.cmd env add DATABASE_URL_POOLED production`).
5. **Configure GitHub Actions Repository Secrets & Run Staging Test:**
   - Add `DATABASE_URL` (pooled write role) and `DATABASE_URL_DIRECT` (unpooled write role) in GitHub Repository → Settings → Secrets and variables → Actions.
   - Trigger **Actions → PSX Cloud PostgreSQL Sync & Research Refresh Worker → Run workflow** (`dry_run=true` first, then `dry_run=false`).
6. **Optional Post-Cutover Bundle Slimming:** Once Neon production is verified live, add `data/psx_kmi30.db` to `.vercelignore` to reduce the Vercel backend bundle from `~38.6 MB` to `< 2 MB`.

---

## 9. Estimated Operating Costs

| Component | Free / Hobby Tier (Sufficient for Current Scale) | Usage vs. Free Limit | Paid Scale-Up Tier (If Needed Later) |
|---|---|---|---|
| **Neon Postgres (`sin1`)** | **`$0 / month`** (`free_v3`: `0.5 GB` storage, `190` compute-hrs/mo, PgBouncer, 24h PITR) | Storage **`52 MB / 512 MB` (`10.1%`)**; compute ~`20–45` CU-hrs/mo | **Launch** (`~$19 / mo` base: `10 GB` storage, `300` CU-hrs, 7-day PITR) |
| **Vercel Hosting (`psx-kmi30-api` + `psx-kmi30`)** | **`$0 / month`** (Hobby: 1M edge reqs, 100 GB bandwidth, 1 Edge WAF rate-limit rule) | Well within academic/research limits | **Pro** (`$20 / seat / mo`, commercial SLA & expanded WAF rules) |
| **GitHub Actions Cloud Worker** | **`$0 / month`** (`2,000` free private Linux min/mo; unlimited public repo) | `~2 min/day × 22 trading days ≈ 44 min/mo` (**`2.2%`** of private limit) | `$0.008 / min` above 2,000 private min |
| **Total Estimated Cost** | **`$0 / month`** | Comfortable headroom across all 3 tiers | **`~$19–$39 / month`** if upgrading DB PITR / Vercel Pro |

*(Alternative: Supabase Free is also `$0/mo` for `500 MB`, but requires upgrading to Pro at `$25/mo` to eliminate the 7-day inactivity pause.)*

---

## 10. Rollback & Recovery Instructions

1. **Instant PostgreSQL Point-in-Time / Snapshot Restore:**
   - **Neon Branch PITR (<60s):** Create a Neon branch at any timestamp prior to a bad pipeline run (`neon branches create --parent main --point-in-time <ISO_UTC>`) and point `DATABASE_URL_POOLED` to the restored branch.
   - **Logical `pg_restore` from `pg_dump`:**
     ```powershell
     py scripts/migrate_to_postgres.py restore-pg --target $env:DATABASE_URL_UNPOOLED --in <backup.dump>
     ```
2. **Instant Vercel Serverless Deployment Rollback (<30s):**
   ```powershell
   cd C:\FYP2; vercel.cmd rollback <PREVIOUS_BACKEND_DEPLOY_URL> --yes
   cd C:\FYP2\frontend; vercel.cmd rollback <PREVIOUS_FRONTEND_DEPLOY_URL> --yes
   ```
3. **Emergency Break-Glass SQLite Rollback (Local Backup Preserved):**
   - If cloud PostgreSQL suffers an extended regional outage and temporary read-only service on the last bundled SQLite snapshot is explicitly desired, set `ALLOW_LEGACY_SQLITE_PRODUCTION=1` (and remove/unset `DATABASE_URL_POOLED`/`DATABASE_URL`) in Vercel env vars and redeploy.
   - Local SQLite rollback backups remain verified and untouched under `data/backups/`, including `psx_kmi30_pre_stage11_2_20261214_165952.db` (`SHA-256: 767c6e36...0773`) and all 5 pre-Stage-8/9/10/11 snapshots.
