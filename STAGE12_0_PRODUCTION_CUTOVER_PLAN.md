# STAGE 12.0: CONTROLLED PRODUCTION CUTOVER & ROLLBACK PLAN

**Prepared:** `2026-12-16 (UTC+5)`  
**Target Production Frontend:** `https://psx-kmi30.vercel.app/` (`psx-kmi30`, current live rollback anchor: `dpl_9qHt1vDBwcg1EU32P384dmYxuevZ` / `30rucdx01`)  
**Target Production Backend:** `https://psx-kmi30-api.vercel.app/` (`psx-kmi30-api`, current live rollback anchor: `dpl_HGG39nVLhRGUEiv6iuG8QUTp35cC` / `o3mdp1c4v`)  
**Target Production Database:** Dedicated Neon PostgreSQL `18.7` (`psx-kmi30-prod-db`, region `sin1` / `ap-southeast-1`, `free_v3`)  
**Execution Status:** **PLAN ONLY — DO NOT EXECUTE WITHOUT EXPLICIT PRODUCTION AUTHORIZATION**

---

## Pre-Cutover Gate (Mandatory Closure of Stage 12.0 Blockers B1–B5)

Before Step 1 begins, close all 5 audit blockers on `stage11.3-cloud-staging` and verify `0` regressions on Preview Staging:
- [ ] **B1:** Upgrade `react-router-dom` (`>=7.18.3`), `vite` (`>=6.4.4`), `vitest` (`>=3.2.6`), `cross-spawn` (`>=7.1.1`) → `0` runtime Dependabot alerts, `8/8` Vitest, `0` `tsc`/Vite errors, `14/14` Preview Playwright E2E routes passing.
- [ ] **B2:** Mask Neon host in `mask_database_url()` (or omit `database_url` from `/api/v1/system/status` when `not DEBUG`); restrict CORS regex to exact team slug + decide fate of legacy alias `undervalued-stock-prediction.vercel.app` (recommended: HTTP 301 redirect to `https://psx-kmi30.vercel.app`); disable `/docs` & `/redoc` when `not DEBUG`.
- [ ] **B5:** Fix `cloud_worker.py` advisory lock to use direct non-pooled URL (`get_direct_database_url()`) or `pg_try_advisory_xact_lock`; fix `test_integration_and_golden.py:1387` (`new_prices_inserted + duplicates_prevented == 30`) → **`188/188` Pytest passing**.
- [ ] **H3:** Add `data/psx_kmi30.db` to `.vercelignore` (keeps Production Lambda ~15 MB and guarantees zero SQLite bundle exposure); pin GitHub Actions to commit SHAs; confirm previously screenshot classic PAT is revoked at `github.com/settings/tokens`.
- [ ] **Frozen Assets Check:** Re-verify exact SHA-256 hashes of both frozen Stage 8 benchmarks (`0c4c421e...ded6e`, `a56540a3...f107`) and preserve untouched local SQLite backup `data/backups/psx_kmi30_pre_stage11_2_20261214_165952.db` (`767c6e36...0773`).

---

## Reversibility Legend

- **`REVERSIBLE`**: Can be cleanly undone in seconds–minutes with zero data loss or production downtime.
- **`POTENTIALLY DESTRUCTIVE`**: Mutates live production routing, persistent data, or public Git history — requires pre-snapshot and explicit verification gate before proceeding.

---

## Ordered 11-Step Production Cutover Procedure

### Step 1 — Provision Dedicated Production Neon PostgreSQL (`REVERSIBLE`)
1. Verify existing stores via `vercel.cmd integration list` (confirm `psx-kmi30-staging-db` stays untouched on `Preview` ONLY).
2. Provision a **separate** Neon project `psx-kmi30-prod-db` via Vercel Marketplace (`plan: free_v3`, `region: sin1` / `ap-southeast-1`), linked strictly to project `psx-kmi30-api` and environment **`Production` ONLY** (never `Preview`).
3. Verify `vercel.cmd env ls` shows Neon vars scoped strictly to `Production` (new store) and `Preview` (existing staging store), with zero overlap.
4. Confirm Neon engine version (`PostgreSQL 18.7`), `sslmode=require`, and `0` impact on live Production deployment `o3mdp1c4v` (which does not read env vars until redeployed).
- **Reversibility:** Fully reversible — unlink & remove `psx-kmi30-prod-db` without affecting live Production `o3mdp1c4v` or Staging `psx-kmi30-staging-db`.

### Step 2 — Configure Least-Privilege Production DB Roles & Vercel Production Env Vars (`REVERSIBLE`)
1. Connect via direct owner URL (`DATABASE_URL_UNPOOLED` pulled to a temporary encrypted scratch file deleted in a `finally` block — NEVER printed or committed).
2. Create dedicated read-only API role `psx_api_ro` with a strong random 32-byte password:
   - Grant ONLY `CONNECT ON DATABASE neondb`, `USAGE ON SCHEMA public`, `SELECT ON ALL TABLES IN SCHEMA public`, and `ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO psx_api_ro`.
   - Explicitly revoke/verify `0` `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `CREATE`, `DROP` grants.
3. Add **`DATABASE_URL_POOLED`** (using `psx_api_ro` + Neon `-pooler` host + `?sslmode=require`) as a Vercel **`Secret` (Hidden)** scoped strictly to **`Production`** on `psx-kmi30-api`.
   - **CRITICAL CHECK:** Confirm `DATABASE_URL_POOLED` is present in `Production` so `core.py:190` NEVER falls back to Neon's auto-injected `POSTGRES_URL` (`neondb_owner`).
4. Verify `psx-kmi30` (frontend) has **NO** `VITE_API_BASE_URL` Production override (default `https://psx-kmi30-api.vercel.app` in `frontend/src/api/client.ts:208`) or explicitly sets `VITE_API_BASE_URL=https://psx-kmi30-api.vercel.app` on `Production` ONLY.
- **Reversibility:** Fully reversible — remove/rotate Production env vars; live `o3mdp1c4v` remains unaffected until Step 5.

### Step 3 — Initial Production Database Schema Migration & Historical Data Load (`POTENTIALLY DESTRUCTIVE` on new Prod DB; `REVERSIBLE` via empty DB reset)
1. Prepare clean, checkpointed migration source: copy `data/psx_kmi30.db` to an isolated temporary copy and run `PRAGMA wal_checkpoint(TRUNCATE)` on the copy (leaving original `data/psx_kmi30.db` and `data/backups/` untouched), OR use verified `data/backups/psx_kmi30_pre_stage11_2_20261214_165952.db` (`767c6e36...0773`) + immediate post-migration cloud sync to pull latest PSX closes cleanly without staging `pipeline_runs` history.
2. Run Alembic against Production direct URL ONLY:
   ```powershell
   alembic upgrade head
   ```
   Verify `alembic current` == `20261214_02_cloud_pg (head)` (`19` tables).
3. Run reproducible migration:
   ```powershell
   py scripts/migrate_to_postgres.py migrate --source <CLEAN_SQLITE_COPY> --target <PROD_DIRECT_URL>
   ```
4. Re-apply `GRANT SELECT ON ALL TABLES IN SCHEMA public TO psx_api_ro` after schema/table creation and test that `psx_api_ro` `DELETE FROM companies WHERE id = -1` fails with `InsufficientPrivilege`.
5. Immediately take Baseline Production Backup #0 via `scripts/migrate_to_postgres.py backup-pg` (`pg_dump --format=custom`, `~4.2 MB`) and store SHA-256 in the offline backup vault.
- **Reversibility:** Reversible before Step 5 (`TRUNCATE` or re-provision empty `psx-kmi30-prod-db`; live Production `o3mdp1c4v` is still serving unchanged traffic).

### Step 4 — Independent Data-Integrity & 30-Company Calculation Parity Validation (`REVERSIBLE` / Read-Only)
1. Execute automated verification against Production Neon:
   ```powershell
   py scripts/migrate_to_postgres.py verify --source <CLEAN_SQLITE_COPY> --target <PROD_DIRECT_URL>
   py scripts/migrate_to_postgres.py parity --source <CLEAN_SQLITE_COPY> --target <PROD_POOLED_RO_URL>
   ```
2. **Mandatory Go/No-Go Gate (All Must Pass — Zero Exceptions):**
   - `15/15` migrated tables exact row count & PK bounds (`MIN/MAX id`), `0` FK orphans across all 7 FK checks.
   - `9/9` financial & market aggregates exact (`3,021 VERIFIED`, `104 REVIEW_REQUIRED`, `248 REJECTED`, `rel_diff <= 1e-9`).
   - `8/8` `pipeline_artifacts` persisted (`ml_experiment_results` confirms `ml_promotion_status: "DISABLED"`).
   - **`30/30` exact valuation & ratio parity** (`parity_exact: true`, `0` discrepancies, `6/30 TRADE_READY` strictly separated from `BUY`, exact 5-tier Shariah breakdown).
   - Both frozen Stage 8 benchmarks exact SHA-256 match.
- **Reversibility:** 100% read-only. Abort immediately if any check fails.

### Step 5 — Merge Release Candidate to `main` & Deploy Production Backend (`POTENTIALLY DESTRUCTIVE` — Live Traffic Cutover)
1. **Git Release Promotion (`POTENTIALLY DESTRUCTIVE` — mutates `main`):**
   - Merge validated `stage11.3-cloud-staging` into local `main` (recommended: clean `--no-ff` merge or clean squash commit if omitting pre-`b4d73cd` staging report blobs), tag `v2.0.0-cloud-postgres`, and push `main` to `origin`.
   - Switch GitHub `default_branch` to `main` and enable **Branch Protection** on `main` (require PR, disallow force push & branch deletion).
2. **Backend Production Deploy (`POTENTIALLY DESTRUCTIVE` — switches `https://psx-kmi30-api.vercel.app`):**
   - Run `vercel.cmd --prod --yes` from `C:\FYP2` (on `main`).
   - Verify `vercel.cmd inspect <NEW_PROD_API_URL>` confirms:
     - Region: **`[sin1]`**
     - Bundle size: slim (`~15–20 MB`, no `data/psx_kmi30.db`)
     - Alias: `https://psx-kmi30-api.vercel.app`
3. Immediately test `GET https://psx-kmi30-api.vercel.app/api/v1/health`:
   - `HTTP 200`, `environment: "production"`, `db_backend: "postgresql"`, `db_pool_mode: "nullpool_serverless"`, `db_server_version: "18.7"`, `statements_verified: 3021`, `db_integrity: "ok"`.
   - Confirm `GET /api/v1/system/status` masks DB hostname (`0` raw Neon hostnames), confirms `rate_limiting.enabled: true`, and `6/6` security headers (`HSTS`, `CSP`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`) are present.
- **Reversibility:** **Instantaneous (<5s)** via `vercel.cmd rollback dpl_HGG39nVLhRGUEiv6iuG8QUTp35cC` (`o3mdp1c4v`).

### Step 6 — Deploy Production Frontend SPA (`POTENTIALLY DESTRUCTIVE` — Live Traffic Cutover)
1. From `C:\FYP2\frontend` (on `main`), verify `npx.cmd tsc --noEmit`, `npx.cmd vitest run`, and `npm.cmd run build` pass with `0` errors.
2. Run `vercel.cmd --prod --yes` from `C:\FYP2\frontend`.
3. Verify `https://psx-kmi30.vercel.app/` serves `HTTP 200` with strict Production CSP (`connect-src 'self' https://psx-kmi30-api.vercel.app` ONLY — zero Preview origins!).
- **Reversibility:** **Instantaneous (<5s)** via `vercel.cmd rollback dpl_9qHt1vDBwcg1EU32P384dmYxuevZ` (`30rucdx01`) from `C:\FYP2\frontend`.

### Step 7 — Domain/Alias Hygiene & Vercel Edge WAF Activation (`POTENTIALLY DESTRUCTIVE` — Edge Security Rules)
1. **Legacy Alias Resolution:** Decide and apply clean handling for `https://undervalued-stock-prediction.vercel.app` (recommended: configure Vercel domain redirect `301` → `https://psx-kmi30.vercel.app` so all users hit the canonical CSP & CORS host).
2. **Staged Vercel Edge WAF Publication on `psx-kmi30-api` (Two-Phase Safe Rollout):**
   - **Phase 7A (Log-Only Observation — 24h):** Add 3rd custom rule (`POST` path prefix `/api/v1/valuation/` → `rate_limit` `30/60s` per IP in `log` mode) alongside existing 2 drafts (`Rate limit API (Edge)` `240/60s` and `Block exploit probes`), verify `vercel.cmd firewall diff --json`, and publish in **`log` mode first** (`vercel.cmd firewall publish`).
   - **Phase 7B (Active Enforcement — After 24h Clean Logs):** Verify `0` false positives on legitimate SPA traffic via `vercel.cmd firewall overview`, then update actions from `log` → **`rate_limit` / `deny`** and publish.
- **Reversibility:** Fully reversible in seconds via `vercel.cmd firewall rules disable` + `vercel.cmd firewall publish` (or toggling back to `log` mode).

### Step 8 — Activate Isolated Production Scheduled Automation (`POTENTIALLY DESTRUCTIVE` — Automated Prod Writes)
1. Create two **GitHub Environments** in repository Settings:
   - **`production`** (restricted to `main` branch ONLY): secrets `DATABASE_URL` (Production Neon pooled writer) and `DATABASE_URL_DIRECT` (Production Neon direct writer).
   - **`staging`** (restricted to `stage11.3-cloud-staging`): existing Staging Neon secrets.
2. Update `.github/workflows/daily_psx_sync.yml` on `main` to target `environment: production` and off-minute cron **`37 11 * * 1-5`** (`16:37 PKT`, Mon–Fri) + optional weekly scheduled `pg_dump` backup artifact/vault job.
3. Run one controlled `workflow_dispatch` (`dry_run: true`) on `main`, then one live `workflow_dispatch` (`dry_run: false, force_refresh: false`) on `main` to sync latest trading-day PSX closes into Production Neon and verify `30/30` sync + `0` secret leaks in public logs.
4. Observe the first genuine `event: schedule` execution on `main` (next trading day post-close) and verify zero-redeploy propagation to `https://psx-kmi30-api.vercel.app`.
5. Disable or pause local Windows Task Scheduler `\PSX_KMI30_Daily_Sync` (or keep strictly local-dev-only) to avoid local `live_monitor_checkpoint.json` drift.
- **Reversibility:** Reversible immediately by disabling the workflow (`gh workflow disable daily_psx_sync.yml`) without affecting serving API/SPA.

### Step 9 — Post-Deploy Smoke Tests & Full Headless Browser E2E Validation (`REVERSIBLE` / Read-Only)
Run full live verification against **`https://psx-kmi30.vercel.app`** → **`https://psx-kmi30-api.vercel.app`** → **Production Neon**:
1. **API Smoke Checks:**
   - `GET /api/v1/health` (`200`, `postgresql`, `18.7`, `3021 VERIFIED`, `0d` lag).
   - `GET /api/v1/universe/dashboard` (`30` constituents, `6` `TRADE_READY`, `ml_promotion_status: "DISABLED"`).
   - `GET /api/v1/screener` (`30/30` populated).
   - `GET /api/v1/shariah` (`1 / 2 / 21 / 4 / 2` exact breakdown).
   - `GET /api/v1/valuation/PSO` & `POST /api/v1/valuation/PSO/simulate` (`200 OK`, deterministic output).
   - CORS negative test (`Origin: https://psx-kmi30-evil.vercel.app` → NO `Access-Control-Allow-Origin` header).
   - Rate-limit test (confirm `X-RateLimit-*` headers and `429` beyond limit).
2. **Playwright Chromium Live E2E (`14 / 14` Routes):**
   - `/`, `/universe`, `/screener`, `/company/PSO`, `/valuation/PSO`, `/valuation/MEBL`, `/financials/PSO`, `/ratios/LUCK`, `/forensics/MEBL`, `/compare`, `/sectors`, `/ml-lab`, `/reports/PSO`, `/data-quality`.
   - Assert **`0` failed API calls, `0` CSP violations, `0` console errors, `0` page errors**, sidebar displays `PostgreSQL`, `/ml-lab` displays `DISABLED`, and `TRADE_READY` stocks never display `BUY`.
3. **Cold-Start & Latency Benchmark:** Confirm `/api/v1/screener` `< 3s` warm (`sin1 → sin1`) and `/api/v1/health` cold Neon wake `< 6s`.

### Step 10 — Continuous Monitoring, Backup Cadence & Post-Deployment Acceptance (`REVERSIBLE`)
1. **External Uptime & Freshness Heartbeat (Dead-Man's Switch):** Configure external free monitor (e.g., Healthchecks.io / UptimeRobot / BetterStack) polling `GET https://psx-kmi30-api.vercel.app/api/v1/health` every 15–60 min, alerting on:
   - HTTP status `!= 200` (catches `503` DB outage),
   - `data_freshness.stale_warning == true` (`price_lag_calendar_days > 5`, catches silently dropped GitHub Actions cron or 60-day inactivity disable),
   - `data_freshness.consecutive_failures >= 2`.
2. **Off-DB Backup Schedule (Mitigates Neon Free 6-Hour PITR Cap):** Run weekly automated `pg_dump --format=custom` (`~4.2 MB`) to encrypted off-DB storage (`>=30d` retention) + quarterly `pg_restore` verification drill.
3. **Quota Monitoring:** Track Neon monthly CU-hours (`100 CU-hr/mo` cap) and storage (`~52 MB` / `512 MB–1 GB`) weekly during the first month.
4. **7-Day Post-Cutover Acceptance Criteria:** 5 consecutive trading days of automated `event: schedule` runs (`30/30` synced, `0` ticker failures, `0` log leaks), `0` `5xx` errors on Vercel logs, `0` WAF false positives, and successful enforcement switch (Phase 7B).

---

## Step 11 — Complete Rollback Matrix (Every Critical Step)

| Failure Scenario / Cutover Step | Immediate Rollback Command / Action | Expected Recovery Time (RTO) | Data Loss Risk |
|---|---|---|---|
| **Backend API regression, `503`, or latency spike (Step 5)** | `cd C:\FYP2; vercel.cmd rollback dpl_HGG39nVLhRGUEiv6iuG8QUTp35cC --yes` (restores live `o3mdp1c4v` instantly) | **< 5 seconds** | **Zero** (read-only API; `o3mdp1c4v` carries its own immutable static SQLite) |
| **Frontend SPA rendering, routing, or CSP break (Step 6)** | `cd C:\FYP2\frontend; vercel.cmd rollback dpl_9qHt1vDBwcg1EU32P384dmYxuevZ --yes` (restores live `30rucdx01` instantly) | **< 5 seconds** | **Zero** |
| **WAF false positives blocking legitimate users (Step 7)** | `vercel.cmd firewall rules disable "<Rule Name>"; vercel.cmd firewall publish` (or revert rule action to `log`) | **< 30 seconds** | **Zero** |
| **Production Neon corruption or bad sync write (Step 3 or 8)** | 1. Disable scheduler: `gh workflow disable daily_psx_sync.yml`<br>2. If within **6 hours**: use Neon Instant PITR Branch Restore in Neon Console to pre-incident timestamp.<br>3. If **> 6 hours**: restore from off-DB `pg_dump` archive via `py scripts/migrate_to_postgres.py restore-pg --target <PROD_DIRECT_URL> --in <BACKUP.dump>` + re-grant `psx_api_ro` `SELECT`.<br>4. During restore window, optionally roll back backend to `o3mdp1c4v` if maintenance banner is undesired. | **2–10 minutes** | **At most 1 trading day of EOD closes** (re-fetchable idempotently from PSX Data Portal) |
| **Production Neon prolonged outage / quota exhaustion (Post-Cutover)** | Emergency break-glass: roll back backend to `o3mdp1c4v` (instant) OR provision replacement PostgreSQL (Neon Launch / Supabase / RDS), restore latest `pg_dump`, update Production `DATABASE_URL_POOLED`, redeploy. | **< 5s (rollback) / 15m (new PG host)** | **Zero** (portable standard PostgreSQL wire protocol) |
| **Bad merge onto `main` (Step 5)** | `git revert -m 1 <MERGE_SHA>` on `main` (never force-push protected `main`) + `vercel.cmd rollback` on both projects. | **< 2 minutes** | **Zero** |
| **Staging isolation guarantee** | Throughout any Production incident or rollback, `psx-kmi30-staging-db` (`Preview` only) and `stage11.3-cloud-staging` remain completely isolated for root-cause reproduction before retrying cutover. | N/A | **Zero** |
