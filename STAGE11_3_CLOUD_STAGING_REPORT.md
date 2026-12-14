# STAGE 11.3: CLOUD STAGING PROVISIONING & END-TO-END VALIDATION REPORT

**Date:** 2026-12-14 (PKT / UTC+5)  
**Platform:** PSX KMI-30 Fundamental Intelligence & Equity Valuation Platform (`C:\FYP2`)  
**Git Release Branch:** `stage11.3-cloud-staging` (commit `a83cc28`; `main` preserved untouched at `3f62936`)  
**Production Impact:** **NONE** *(Production deployments, production database, production env vars, and staged WAF drafts verified 100% untouched before and after Stage 11.3)*  
**Original SQLite DB & Frozen Stage 8 Benchmarks (Verified Untouched):**
- `data/psx_kmi30.db`: `767c6e3620b6d13d7dae8a479a6f19f56fe8c0d19d21e80476e1235c01ca0773` (**MATCH**)
- `data/golden_set/independent_frozen_blind_benchmark.json`: `0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e` (**MATCH**)
- `data/golden_set/independent_frozen_ocr_extended_benchmark.json`: `a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107` (**MATCH**)

---

## FINAL VERDICT: `CONDITIONALLY READY`
*(Conditionally ready to complete cloud staging — **NOT** yet `READY FOR PRODUCTION CUTOVER` until the two external account prerequisites below are completed and live Neon + GitHub Actions staging verification is executed.)*

### Honest Separation: Actual Cloud Execution vs. Local Verification vs. External Account Blockers
- **Actual Cloud Execution Completed Today (Vercel Cloud):**
  1. Dedicated staging Git branch `stage11.3-cloud-staging` created and committed cleanly (`a83cc28`, 49 files, zero secrets, `main` untouched).
  2. **Vercel Preview Backend (`psx-kmi30-api`)** built and deployed in `29s` (`dpl_2dc7kDdnJa3tFqNSaqREbaYZdMxb`, `https://psx-kmi30-4w079ff2y-ranaayaanazam2005-1245.vercel.app`, `environment: preview`, `productionUrl: null`), proving `psycopg[binary]>=3.2.0` compiles cleanly on Vercel Linux serverless Python AND proving live via `vercel curl` that `/api/v1/health` and `/api/v1/screener` return **HTTP `503 Service Unavailable` (`DATABASE_UNCONFIGURED`, zero silent SQLite fallback)** with all 6 security headers + live sliding-window rate-limit headers (`X-Ratelimit-Remaining: 119 -> 118`).
  3. **Vercel Preview Frontend (`psx-kmi30`)** built and deployed in `22s` (`dpl_9wnoGD8nVeh3WMhAQVqhwM4esYSm`, `https://psx-kmi30-k1nr0r5z9-ranaayaanazam2005-1245.vercel.app`, `environment: preview`, `productionUrl: null`), verified live via `vercel curl` returning **HTTP `200 OK`** with all 6 security headers including strict `Content-Security-Policy`.
  4. **Production Isolation** independently proven unchanged before and after all actions (Section 10).
- **External Account Approvals Blocking Cloud Neon & GitHub Actions Completion (Zero Technical Code Bugs):**
  1. **Neon Vercel Marketplace Terms Acceptance (1 browser click by account owner):** `vercel install neon --name psx-kmi30-staging-db --billing-plan free_v3 --meta region=sin1 --meta auth=false -e preview --no-env-pull --no-claim --non-interactive` returned official `status: "action_required"`, `reason: "integration_terms_acceptance_required"` requiring browser acceptance at `https://vercel.com/ranaayaanazam2005-1245/~/integrations/accept-terms/neon?source=cli`.
  2. **GitHub Remote & Account Authentication:** `git remote -v` is empty, `gh` CLI is not installed, `~/.ssh` does not exist, and Windows Credential Manager (`cmdkey /list`) holds zero GitHub credentials. Pushing `stage11.3-cloud-staging`, setting GitHub Actions secrets (`DATABASE_URL`, `DATABASE_URL_DIRECT`), and executing `workflow_dispatch` require the owner's target GitHub repository URL and GitHub authentication.
- **Local Real PostgreSQL 17.4 Verification (Already Completed in Stage 11.2, Not Substituted for Cloud Neon):** Full `125,383`-row migration, `30/30` API parity, `psx_api_ro` RBAC, `24/24` concurrent serverless requests, `pg_dump`/`pg_restore`, live `200 -> 503 -> 200` outage recovery, cloud-worker locking/recovery, and `188/188` Pytest + `8/8` Vitest remain verified locally.

---

## 1. Actual Neon Provisioning Evidence

| Check | Live CLI Output (`vercel.cmd`, CLI `65.16.0`, user `ranaayaanazam2005-1245`) | Status |
|---|---|---|
| Existing Vercel storage/marketplace resources | `vercel.cmd storage list` → `No storage resources found in this scope.`; `vercel.cmd integration installations` → `No marketplace installations found.` | **Verified Empty** |
| Plan & region validation | `vercel.cmd install neon --help` confirmed `free_v3` (`$0/mo`, Free) and region `sin1` (Singapore) are supported. | **Verified Available** |
| Staging provisioning attempt (`-e preview` ONLY) | Executed `vercel.cmd install neon --name psx-kmi30-staging-db --billing-plan free_v3 --meta region=sin1 --meta auth=false -e preview --no-env-pull --no-claim --non-interactive` | **BLOCKED ON USER TERMS ACCEPTANCE** |
| Exact blocker returned by Vercel CLI | `reason: "integration_terms_acceptance_required"` — owner must accept Neon Marketplace EULA/privacy terms in browser at `https://vercel.com/ranaayaanazam2005-1245/~/integrations/accept-terms/neon?source=cli`. | **Action Required (Owner)** |
| Separate migration/worker & read-only API roles on Neon | **Not yet created on cloud Neon** (SQL script & verification ready; locally proven on PostgreSQL 17.4 with `psx_admin` + `psx_api_ro`). | **Pending Neon Provisioning** |

---

## 2. GitHub Repository & Workflow Status

| Item | Verified State |
|---|---|
| **Local Release Branch** | Created clean branch **`stage11.3-cloud-staging`** (`a83cc28`, `49` files committed) from `main`; `main` preserved untouched at `3f62936`, `clean-refactor` at `25fe568`, `main-archive-old` at `efddf67`. |
| **Sensitive File Exclusion** | Verified via `git check-ignore -v`: `.env.local`, `frontend/.env.local`, `data/psx_kmi30.db`, `logs/daily_sync.log`, `release_artifacts/`, and `FINANCIAL DATASET/` are all ignored and excluded from commit `a83cc28`. |
| **GitHub Remote & Auth** | **`git remote -v` = EMPTY** · `gh` CLI = **NOT INSTALLED** · `~/.ssh` = **NOT PRESENT** · Windows Credential Manager = **0 GitHub entries**. No remote or branch was overwritten. |
| **Workflow Configuration** | [`.github/workflows/daily_psx_sync.yml`](.github/workflows/daily_psx_sync.yml) is committed on `stage11.3-cloud-staging` with least-privilege `permissions: contents: read`, `concurrency` lock, `pip install ".[worker]"`, `alembic upgrade head`, and `python scripts/run_pipeline.py --mode cloud-sync --trigger-source github_actions`. |
| **GitHub Actions Secrets & Cloud `workflow_dispatch`** | **NOT YET EXECUTED IN CLOUD** — requires connecting owner's GitHub repository, adding staging `DATABASE_URL` and `DATABASE_URL_DIRECT` secrets (after Neon provisioning), and triggering `workflow_dispatch` twice. |

---

## 3. Database Migration Counts & Integrity

- **Cloud Neon Migration Status:** **NOT YET EXECUTED** (blocked on Section 1 Neon Marketplace terms acceptance).
- **Verified Migration Readiness (Local PostgreSQL 17.4 Baseline from Stage 11.2, Using Exact `scripts/migrate_to_postgres.py`):**
  - Alembic chain `166f244fc6ec -> 20261214_02_cloud_pg` applied cleanly with zero DDL errors.
  - **`15 / 15` relational tables migrated (`125,383` total rows)** with exact PK min/max bounds (`sectors: 15`, `companies: 30`, `index_memberships: 30`, `financial_statements: 3,373`, `financial_line_items: 47,480`, `fundamental_metrics: 24,754`, `shariah_screenings: 230`, `market_observations: 39,228`, `corporate_actions: 219`, `valuation_runs: 179`, `factor_scores: 30`, `ml_experiment_runs: 4`, `data_quality_issues: 5,549`, `ingestion_logs: 3,047`, `statement_audit_log: 1,215`).
  - **`8 / 8` `pipeline_artifacts` seeded** (`live_monitor_checkpoint`, `market_summary`, `risk_analytics`, `sector_intelligence`, `ml_experiment_results`, `valuation_summary`, `ingestion_summary`, `macro_rates`); **`0` FK orphans**; **`9/9` financial/market aggregates matched** (`VERIFIED/REVIEW/REJECTED = 3,021/104/248`; `SUM(close_price_pkr) = 9,052,505.67`; `SUM(intrinsic_value_pkr) = 46,157.95`; `MAX(observation_date) = 2026-12-14`).
  - Original SQLite DB (`767c6e36...0773`) and both frozen Stage 8 benchmarks (`0c4c421e...`, `a56540a3...`) confirmed **100% untouched** post-Stage 11.3 checks.

---

## 4. SQLite / PostgreSQL Calculation Parity

- **Cloud Neon 30-Company Parity:** **Pending Neon provisioning** (will be executed via `py scripts/migrate_to_postgres.py parity --target $NEON_DIRECT_URL` immediately after Neon migration).
- **Local SQLite vs. PostgreSQL 17.4 Parity (Verified):** **`30 / 30` companies exact match** across `/api/v1/valuation/{T}` and `/api/v1/ratios/{T}`, plus `/api/v1/screener`, `/api/v1/universe/dashboard`, `/api/v1/shariah`, `/api/v1/sectors`, and `/api/v1/ml/experiments` (**`0` discrepancies**; `6/30 TRADE_READY`: `DGKC`, `FFL`, `GAL`, `GHNI`, `LUCK`, `PSO`; ML strictly **`DISABLED`**).

---

## 5. Vercel Preview Deployment Details (ACTUAL CLOUD EXECUTION)

Both Preview deployments were created strictly **without `--prod`** (`productionUrl: null`, `environment: preview`), protected by `vercel_authentication`, and verified live via `vercel.cmd curl`:

| Project | Preview Deployment ID & URL | Build Time | Live Cloud Verification (`vercel.cmd curl`) |
|---|---|---|---|
| **Backend API (`psx-kmi30-api`)** | `dpl_2dc7kDdnJa3tFqNSaqREbaYZdMxb`<br>`https://psx-kmi30-4w079ff2y-ranaayaanazam2005-1245.vercel.app` | `29s` (`READY`) | - **`/api/v1/health`:** `HTTP/1.1 503 Service Unavailable`, `environment: "preview"`, `db_backend: "unconfigured"`, `db_pool_mode: "disabled"`, `"Production PostgreSQL DATABASE_URL is not configured; silent fallback to bundled SQLite is disabled."`<br>- **`/api/v1/screener`:** `HTTP/1.1 503 Service Unavailable`, `{"detail":{"error":"DATABASE_UNCONFIGURED",...}}`<br>- **Live Edge/API Headers:** `Cache-Control: no-store`, `CSP: default-src 'none'; frame-ancestors 'none'`, `HSTS`, `nosniff`, `DENY`, `Permissions-Policy`, `Referrer-Policy`, `X-Db-Backend: unconfigured`, `X-Ratelimit-Limit: 120`, `X-Ratelimit-Remaining: 119 -> 118` (`X-Vercel-Id: sin1::iad1::...`). |
| **Frontend SPA (`psx-kmi30`)** | `dpl_9wnoGD8nVeh3WMhAQVqhwM4esYSm`<br>`https://psx-kmi30-k1nr0r5z9-ranaayaanazam2005-1245.vercel.app` | `22s` (`READY`) | - **`GET /`:** `HTTP/1.1 200 OK` (`Content-Length: 875`, `X-Vercel-Id: sin1::...`)<br>- **Live Security Headers:** `Content-Security-Policy` (`connect-src 'self' https://psx-kmi30-api.vercel.app`, `frame-ancestors 'none'`, `object-src 'none'`), `HSTS`, `nosniff`, `DENY`, `Referrer-Policy`, `Permissions-Policy`. |

**Important Staging CSP Note Caught During Preview Verification:**
- `frontend/vercel.json` currently sets `connect-src 'self' https://psx-kmi30-api.vercel.app` (ideal strict production policy). Once Neon is provisioned and the Preview Staging API is given a stable staging alias (or exact Preview URL) via Preview-only `VITE_API_BASE_URL`, that exact staging API origin must be allowed in staging CSP (never wildcard `*.vercel.app`) so browser fetches from Preview Frontend → Preview API succeed without CSP blocks.
- Note also: running `vercel.cmd curl` against `psx-kmi30` automatically enabled a project-level `Protection Bypass for Automation` secret on `prj_ZUqi3HOlSA0eLtn4s6yN9n8viQzz` (used only by authenticated CLI tooling; production public access and `0` env vars remain unaffected; revocable anytime via `vercel project protection disable`).

---

## 6. Automated Pipeline Execution Evidence

| Pipeline Mode | Actual Execution Status | Evidence |
|---|---|---|
| **GitHub Actions Cloud Worker (`daily_psx_sync.yml`)** | **NOT YET EXECUTED IN CLOUD** | Blocked on GitHub remote connection + Neon staging credentials (`DATABASE_URL`, `DATABASE_URL_DIRECT`). Requires 2 cloud `workflow_dispatch` runs post-setup to prove cloud idempotency. |
| **Local PostgreSQL 17.4 Cloud Worker (`run_cloud_sync_pipeline`)** | **VERIFIED LOCALLY (Stage 11.2)** | Executed live against PSX + PostgreSQL 17.4 (`SUCCESS`, `duplicates_prevented=3`, 7 research engines refreshed into PG `pipeline_artifacts`), plus `LOCK_CONTENTION`, expired-lease crash recovery (`RUNNING -> INTERRUPTED`), and simulated outage `FAILED` honesty test. |
| **Local Windows Task Scheduler (`\PSX_KMI30_Daily_Sync`)** | **VERIFIED LOCALLY (Stage 11.1)** | 2 consecutive live runs (`Last Result: 0`, `30` `2026-12-14` prices inserted on Run 1, `30/30` duplicates prevented on Run 2, `0` pending PUCARS filings). |

---

## 7. Security, Outage & Backup Verification

- **Verified Live on Vercel Cloud Preview (`dpl_2dc7kDdnJa3tFqNSaqREbaYZdMxb` & `dpl_9wnoGD8nVeh3WMhAQVqhwM4esYSm`):**
  - `6/6` API security headers + `6/6` Frontend SPA headers (incl. strict CSP) live on Vercel Edge.
  - Live sliding-window rate limiter active (`X-Ratelimit-Limit: 120`, `X-Ratelimit-Remaining: 119 -> 118`).
  - Live zero-SQLite-fallback guard enforced (`HTTP 503 DATABASE_UNCONFIGURED`, `X-Db-Backend: unconfigured`, `environment: preview`, `Cache-Control: no-store`, zero credentials exposed).
  - Preview deployments protected by `vercel_authentication` (`X-Robots-Tag: noindex`).
- **Verified Locally on PostgreSQL 17.4 (Pending Repeat on Cloud Neon Post-Provisioning):**
  - Read-only API role `psx_api_ro` (`24/24` concurrent `VERCEL=1` `NullPool` requests OK, `DELETE` denied), TLS `sslmode=require` normalization, `pg_dump` (`4.38 MB`) + `pg_restore` into `psx_kmi30_restore_test`, and hard PostgreSQL outage + automatic `pool_pre_ping` reconnection (`200 -> 503 -> 200`, `0` credential leaks).
- **Regression Gate Status:** `188/188` Pytest passed (including Stage 11.2 tests verified again after the `VERCEL_ENV` isolation edit), `8/8` Vitest passed, `0` TS/Vite errors.

---

## 8. End-to-End Frontend / API Staging Results

- **Preview API Cold Start & Guard Test (Live Cloud):** Confirmed `psycopg[binary]` boots cleanly in Vercel Linux serverless runtime and cleanly fails closed (`503`) without Neon staging credentials.
- **Full 30-Company Live Cloud Staging E2E (Dashboard, Screener, Financials, Ratios, Valuations, Shariah, Sectors, Portfolio Risk, ML Disabled, Provenance, Timestamps):** **Pending Neon staging DB provisioning & migration.** Once Neon is accepted and populated, Preview API + Preview SPA will serve live Neon Singapore data for all 30 companies and be validated end-to-end against the local RC baseline.

---

## 9. Costs & Exact Remaining Account Requirements

### Costs Incurred in Stage 11.3: **`$0.00`**
- Vercel Hobby Preview deployments: `$0`
- Planned Neon staging/prod (`free_v3`, `sin1`, `512 MB` storage vs. `52 MB` DB): **`$0 / month`**
- Planned GitHub Actions (`~44 min/mo` vs. `2,000` free private min/mo): **`$0 / month`**
- Zero paid upgrades were accepted or triggered.

### Exact Two User Actions Required to Unblock Full Cloud Staging Completion
1. **Accept Neon Vercel Marketplace Terms (1 click, ~10 seconds):**
   - Open in browser while signed in as `ranaayaanazam2005-1245`:  
     **`https://vercel.com/ranaayaanazam2005-1245/~/integrations/accept-terms/neon?source=cli`**
   - Review the policy links and click **Accept**.
   - *(Once accepted, reply "Neon accepted" and we will immediately run `vercel.cmd install neon --name psx-kmi30-staging-db --billing-plan free_v3 --meta region=sin1 --meta auth=false -e preview --no-env-pull --no-claim --non-interactive`, create `psx_api_ro`, migrate all `125,383` rows, verify `30/30` Neon parity, redeploy Preview API + Preview SPA wired to Neon, run live `pg_dump`/restore & E2E verification across all 30 companies!)*
2. **Provide GitHub Repository & Authentication (for GitHub Actions Cloud Worker):**
   - Create an empty GitHub repository (or share the existing target repo URL) and authenticate Git on this machine (`gh auth login` or Git Credential Manager sign-in on `git push -u origin stage11.3-cloud-staging`), OR add `DATABASE_URL` and `DATABASE_URL_DIRECT` to Repository → Settings → Secrets → Actions once Neon is provisioned so we can trigger and verify two real cloud `workflow_dispatch` executions.

---

## 10. Production Isolation & Rollback Evidence

Independently captured **before** (`17:07:32 UTC`) and **after** (`17:10:35–17:11:59 UTC`) all Stage 11.3 operations:

| Production Asset | Pre-Stage-11.3 Baseline | Post-Stage-11.3 Verification | Isolated? |
|---|---|---|---|
| **Live Production API Deployment** | `o3mdp1c4v` (`1d` old) | `o3mdp1c4v` (`1d` old) — `https://psx-kmi30-api.vercel.app/api/v1/health` `200 OK`, `db_sha256: 530754a5...`, `2,333` VERIFIED, `environment: "development"` | **100% UNTOUCHED** |
| **Live Production SPA Deployment** | `30rucdx01` (`1d` old) | `30rucdx01` (`1d` old) — `https://psx-kmi30.vercel.app` `200 OK`, `len=875` | **100% UNTOUCHED** |
| **Vercel Production Env Vars (`api` & `spa`)** | `0` env vars on both projects | `0` env vars on both projects (`No Environment Variables found`) | **100% UNTOUCHED** |
| **Vercel Edge WAF Drafts (`psx-kmi30-api`)** | `3 unpublished rule changes` | `3 unpublished rule changes` (NOT published) | **100% UNTOUCHED** |
| **Local `main` Branch & SQLite DB** | `main @ 3f62936`; DB `767c6e36...` | `main @ 3f62936`; DB `767c6e36...` (`6` verified SQLite rollback backups preserved under `data/backups/`) | **100% UNTOUCHED** |

**Preview Cleanup / Rollback Commands (If Needed):**
- Delete Preview deployments without affecting Production: `vercel.cmd rm dpl_2dc7kDdnJa3tFqNSaqREbaYZdMxb --yes` and `vercel.cmd rm dpl_9wnoGD8nVeh3WMhAQVqhwM4esYSm --yes`.
- Switch back to untouched `main` anytime: `git checkout main`.
