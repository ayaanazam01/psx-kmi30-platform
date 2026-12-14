# STAGE 11: OPERATIONAL CLOSURE & PRODUCTION RELEASE PREPARATION REPORT

**Preparation Date:** 2026-12-14 (PKT / UTC+5)  
**Platform:** PSX KMI-30 Fundamental Intelligence & Equity Valuation Platform (`C:\FYP2`)  
**Production Deployment Action:** **NONE** *(Production NOT modified; awaiting explicit deployment authorization)*  
**Pre-Stage-11 Rollback Backup (Preserved):** `data/backups/psx_kmi30_pre_stage11_20261214_062937.db` (`37,969,920` B, `SHA-256: c3f1d958c848c9a1b9c10bea0677111bc803f41f2da2c2f574c90346c1156156`)  
**Final Stage 11.1 Release Candidate DB:** `data/psx_kmi30.db` (`38,387,712` B / `36.61 MB`, `WAL checkpoint = (0,0,0)`, `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = 0`, latest price date `2026-12-14`, `0d` lag)  
**Final Release Candidate DB SHA-256:** `767c6e3620b6d13d7dae8a479a6f19f56fe8c0d19d21e80476e1235c01ca0773`  
**Protected Stage 8 Frozen Benchmarks (Verified Untouched):**
- `data/golden_set/independent_frozen_blind_benchmark.json`: `0c4c421ead394c73320be375861b59129568317fce6b62dba6c12649bb0ded6e` (**MATCH**)
- `data/golden_set/independent_frozen_ocr_extended_benchmark.json`: `a56540a3ae45a53fffde85426e56005b28456c5707ab7c9f3e51a3a3da0ff107` (**MATCH**)

---

## FINAL RELEASE VERDICT (STAGE 11.1 GATE): `CONDITIONALLY READY`

Every application, accounting, valuation, Shariah, security, backup-restoration, artifact-parity, local Windows scheduler, and automated regression check is **100% verified and green** (`186/186` Pytest, `8/8` Vitest, `0` TS/Vite build errors, `2026-12-14` `0d`-lag official PSX prices, `0` pending PUCARS filings, `5/5` verified rollback backups, ML strictly `DISABLED`, both Stage 8 frozen benchmarks untouched).

However, the **Stage 11.1 Final Release Gate** strictly holds the verdict at **`CONDITIONALLY READY`** (rather than unconditional) due to **two concrete operational release conditions** documented in Section 9.3:
1. **Uncommitted Git Working Tree & Disconnected GitHub Remote:** Stages 8–11 code, `.github/workflows/daily_psx_sync.yml`, and `scripts/run_daily_sync.cmd` are uncommitted locally on `main` (`HEAD` remains `3f62936`), `git remote -v` is empty, `secrets.PSX_DB_ARTIFACT_URL` is unconfigured, and zero GitHub Actions runs have occurred.
2. **Serverless SQLite Sync-to-Production Gap:** The local Windows Task Scheduler job (`\PSX_KMI30_Daily_Sync`) is now **verified and operational locally** (2 consecutive `Last Result: 0` live runs), **but** it runs interactively on this Windows host and updates only local `C:\FYP2\data\psx_kmi30.db` — Vercel's bundled read-only SQLite snapshot will not auto-refresh post-cutover until a controlled redeploy step (or external DB / deploy hook) is accepted or wired.

*(Production remains untouched until explicit authorization is given and the conditions in Section 9.3 are closed/accepted.)*

---

## 1. Automated Post-Close Daily PSX Market Sync & PUCARS Filing Monitor

### 1.1 Scheduler Configuration
- **GitHub Actions Workflow:** [`.github/workflows/daily_psx_sync.yml`](.github/workflows/daily_psx_sync.yml)
  - **Schedule:** `cron: '30 11 * * 1-5'` (**Monday–Friday 16:30 PKT / 11:30 UTC**, 1 hour after PSX 15:30 PKT close) + manual `workflow_dispatch` with `dry_run` selector.
  - **Dependencies:** Installs slim runtime directly from `pyproject.toml` (`pip install .` — zero OCR/ML/browser bloat).
  - **Guards & Alerts:** Verifies `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = 0`, and both frozen Stage 8 benchmark SHA-256s pre-sync; supports `secrets.PSX_DB_ARTIFACT_URL` fallback when `data/psx_kmi30.db` is not committed to Git; publishes Markdown Job Summary; emits GitHub `::error::` / `::warning::` / `::notice::` annotations; fails build if `run_status == FAILED` or `tickers_failed > 3`; uploads `live_monitor_checkpoint.json` (`30`-day retention).
- **Local Windows Task Scheduler Option (No GitHub Remote Required):**
  *(Note: `git remote -v` currently has no GitHub remote configured; until pushed to GitHub, operators can activate the identical post-close job locally on Windows:)*
  ```powershell
  schtasks /Create /TN "PSX_KMI30_Daily_Sync" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 16:30 `
    /TR "cmd /c cd /d C:\FYP2 && set PYTHONPATH=C:\FYP2 && py scripts\run_pipeline.py --mode daily-sync >> logs\daily_sync.log 2>&1" /F
  ```

### 1.2 Live Scheduler Execution Evidence (`2026-12-14 09:09–09:10 PKT`)
Executed both live persistence mode and `--dry-run` against official `https://dps.psx.com.pk/company/<TICKER>`:

| Run Mode | Tickers Targeted / Succeeded / Failed | New Prices Inserted | Duplicates Prevented | Dual-Source Match (`<=2%`) | Latest DB Price Date | Pending PUCARS Filings | Alerts |
|---|---:|---:|---:|---:|---|---:|---:|
| **`--mode daily-sync` (Live)** | **`30 / 30 / 0`** | `0` | **`30`** | **`30 / 30` (`0.00%` diff)** | `2026-12-11` (`3d` lag) | **`0`** *(down from `3`)* | **`0`** |
| **`--mode daily-sync --dry-run`** | **`30 / 30 / 0`** | `0` | **`30`** | **`30 / 30` (`0.00%` diff)** | `2026-12-11` (`3d` lag) | **`0`** | **`0`** |

Checkpoint persisted cleanly at `data/processed/live_monitor_checkpoint.json` (`SHA-256: d6ff274524b62e12d280d181cf901cdf40f20df49795a29c826881efe809709e`).

---

## 2. Closure of Pending Filings (`AIRLINK`, `FCCL`, `SSGC`)

All three pending filings were genuinely present in official PSX source PDFs inside `C:\FYP2\FINANCIAL DATASET` and failed extraction previously due to three specific, general-purpose parser edge cases — fixed cleanly in `backend/app/services/pdf_extractor.py` without weakening any accounting gate or fabricating any figure:

| Ticker | Source PDF | Root Cause Fixed in `pdf_extractor.py` | Statements Persisted / Upgraded | Accounting Closure | Platform Impact |
|---|---|---|---|---|---|
| **`AIRLINK`** | `AIRLINK_Quarterly_Transmission_of_Quarterly_Report_for_the_Period_Ended_September_30_2026_287305.pdf` (`pub 2026-10-28`) | `_SHORT_DATE_COL_RE` matched 3-letter `Sep` but not 4-letter **`30-Sept-26`** / **`30-Sept-25`** headers. Added `sept?` / `june?` / `july?`. | **`+11` new `VERIFIED`** (`Q1 FY2027` + `Q1 FY2026` CONS & UNCO BS/PL/CF + `FY2026` CONS BS; `PYMUPDF_COORDS`, `0` errors) | **0.00% error** (all BS/PL/CF gates passed) | **`TTM (Q1 FY2027)` unlocked** (`FV 118.54 PKR`, `RESEARCH_ONLY / MODEL_DIVERGENCE`); PUCARS pending `2 -> 0` |
| **`FCCL`** | `FCCL_Quarterly_Transmission_of_Quarterly_Financial_Statements_for_the_Period_Ended_2026-09-30_287906.pdf` (`pub 2026-10-30`) | Statement pages `p.9–13` had native header-only text (`140–173` chars, double spaces `"of  Financial Position"` & `ﬁ` ligature) + embedded raster table images (`images=4`), plus printed typo `"Decrase in cash"`. Added whitespace/ligature normalization, 400-DPI image-backed statement OCR trigger, and typo alias. | **`+3` new `VERIFIED`** (`Q1 FY2027` UNCO BS/PL/CF; `TESSERACT_OCR_V5`, `0` errors) | **0.00% error** (`BS 176.527B == 176.527B`, `PL 7.698B - 2.740B == 4.958B`, `CF 3.008B - 1.347B == 1.661B`) | **`TTM (Q1 FY2027)` unlocked** (`FV 42.69 PKR`, `RESEARCH_ONLY / MODEL_DIVERGENCE`); **`29/30` KMI-30 TTM coverage**; PUCARS pending `1 -> 0` |
| **`SSGC`** | `SSGC_AnnualReport_FY2026.pdf` (`pub 2026-11-05`) | Adobe's embedded OCR layer on `p.8` & `p.13` contained numeric corruptions (`(81,6t9,299)`, `(103,731,61!L`) beyond token 300, singular `"cash equivalent"`, and an unlabelled net-change subtotal on `p.13`. Expanded `_is_garbled_text` window to `600` tokens + digit-letter pattern, added singular alias, and added arithmetic-proven labelless CF subtotal binding. | **`+2` `REVIEW_REQUIRED -> VERIFIED`** (`FY2026` CONS & UNCO CF; `TESSERACT_OCR_V5`, `0` errors) | **0.00% error** (CONS `28.577B - 39.322B - 13.112B == -23.857B`, `-79.881B - 23.857B == -103.738B`) | **`INCOMPLETE_VERIFIED_STATEMENTS` eliminated** (**`30/30`** companies now have `100%` `VERIFIED` latest-FY BS+PL+CF); remains `RESEARCH_ONLY (SINGLE_MODEL_FALLBACK)` |

**Database Statement Totals:** `VERIFIED` rose **`3,005 -> 3,021` (`+16`)**, `REVIEW_REQUIRED` fell **`106 -> 104` (`-2`)**, `REJECTED` unchanged (`248`), with `6` existing comparative `VERIFIED` statements preserved untouched (`immutability = 100%`).

---

## 3. Investigation of Six Shariah Proxy Flags via Audited SECP Fourth Schedule Notes

Every one of the six Stage 10 `PROXY_FLAGGED_FOOTNOTE_REQUIRED` companies was audited directly against its **SECP S.R.O. 1278(I)/2024 — Fourth Schedule (Clause VII) Mandatory Shariah Disclosures** inside its FY2026 Annual Report PDF. Findings are persisted with full page citations in [`data/raw/metadata/verified_shariah_disclosures.json`](data/raw/metadata/verified_shariah_disclosures.json):

| Ticker | Basis / FY | Stage 10 Proxy Flag | Audited Fourth Schedule Evidence (Verbatim PDF Source) | Stage 11 Classification | Rationale |
|---|---|---|---|---|---|
| **`AIRLINK`** | `UNCO` FY26 | Debt `57.75%` (`>37%`) | `AIRLINK_AnnualReport_FY2026.pdf` Note 25 (p.194) & Note 46 (p.208): `PKR 12.000B` Sukuk + `PKR 4.405B` Islamic ST + `PKR 0.273B` Diminishing Musharakah leases = **`PKR 16.678B` Islamic**. Conventional debt = `PKR 9.736B` banks + `PKR 1.253B` LT loans + `PKR 0.211B` leases = **`PKR 11.201B` (`23.27% < 37.0%`)**; Non-Shariah income = **`PKR 0.240B` (`0.40% < 5.0%`)**. | **`VERIFIED_NOTE_PASS`** *(Upgraded)* | Unambiguous audited PASS with `13.73 pp` debt margin & `4.60 pp` income margin. |
| **`PSO`** | `CONS` FY26 | Debt `38.60%` (`>37%`) | `PSO_AnnualReport_FY2026.pdf` Note 31 (p.301) & Note 45 (pp.312–313): `PKR 117.016B` ST Islamic + `PKR 2.700B` LT Islamic = **`PKR 119.716B` Islamic** (`LT 6.0B + 3.2B = 9.2B = 2.7B Islamic + 6.5B Conv` exact). Even conservatively adding `100%` of `PKR 23.233B` IFRS 16 leases: conventional debt = **`PKR 301.222B` (`27.62% < 37.0%`; `25.49%` ex-leases)**; Non-Shariah income = **`PKR 18.334B` (`0.57% < 5.0%`)**. | **`VERIFIED_NOTE_PASS`** *(Upgraded)* | Unambiguous audited PASS (`9.38 pp` worst-case debt margin); **`PSO` now `TRADE_READY` with `0` risk flags**. |
| **`DGKC`** | `CONS` FY26 | Inc `5.36%` (`>5%`) | `DGKC_AnnualReport_FY2026.pdf` Note 34 (p.297) & Note 50 (pp.319–320): Debt is verified compliant (`5.42%` conv), but audited non-Shariah income = **`PKR 4.600B`** (`PKR 3.987B` MCB Bank dividend + `PKR 0.529B` mutual funds + `PKR 0.083B` bank deposits) = **`4.97%`** of Net Rev + OI (`PKR 92.567B`, `0.03 pp` razor-thin margin; `<4.2%` on gross turnover). | **`PROXY_FLAGGED_FOOTNOTE_REQUIRED`** *(Preserved)* | Razor-thin `0.03 pp` net-rev buffer dominated by conventional bank dividend — conservative flag preserved with Note 50 citation. |
| **`HUBC`** | `CONS` FY26 | Inc `9.40%` (`>5%`) | `HUBC_AnnualReport_FY2026.pdf` Note 8 (p.298) & Note 47 (p.372): Conventional other income = `PKR 4.042B` (`PKR 3.011B` bank/TDR interest + `PKR 1.031B` mutual funds) + `PKR 1.722B` conventional LPI revenue = **`PKR 5.764B`** (`5.15%–7.34%` of Net Rev + OI `PKR 78.510B`; drops to `4.65%` only if equity-accounted Shariah associate profits `PKR 45.316B` are added to denominator). | **`PROXY_FLAGGED_FOOTNOTE_REQUIRED`** *(Preserved)* | Denominator-sensitive (>5% without associate profit) — conservative flag preserved with Note 47 citation. |
| **`NML`** | `CONS` FY26 | Inc `5.58%` (`>5%`) | `NML_AnnualReport_FY2026.pdf` Note 38 (p.235) & Note 56 (pp.259–260): Gross Note 56 non-Shariah income = **`PKR 11.370B` (`5.03%`)**, including `PKR 5.933B` one-off non-cash IFRS 3 bargain-purchase gains + `PKR 3.428B` MCB Bank/Adamjee dividends + `PKR 1.634B` disposal gains (`2.40%` excluding bargain-purchase gains). | **`PROXY_FLAGGED_FOOTNOTE_REQUIRED`** *(Preserved)* | Gross Note 56 total exceeds `5.0%` (`5.03%`) — conservative flag preserved with Note 56 citation. |
| **`OGDC`** | `CONS` FY26 | Inc `10.80%` (`>5%`) | `OGDC_AnnualReport_FY2026.pdf` Note 30 (p.186) & Note 46 (pp.197–198): `PKR 17.212B` lease finance income is Shariah-compliant, but non-Shariah income totals **`PKR 33.122B`** (`PKR 19.253B` bank/investment interest + `PKR 8.613B` TFC unwind + `PKR 3.211B` FVTPL + `PKR 1.157B` emp loan + `PKR 0.803B` LD) = **`6.58%`** of Net Sales + OI (`4.87%` ex-TFC unwind). | **`PROXY_FLAGGED_FOOTNOTE_REQUIRED`** *(Preserved)* | Gross Note 46 non-Shariah income exceeds `5.0%` (`6.58%`) — conservative flag preserved with Note 46 citation. |

**Updated 30-Company Shariah Universe Summary (`/api/v1/shariah`):** `1` `VERIFIED_ISLAMIC_BANK` (`MEBL`) · `2` `VERIFIED_NOTE_PASS` (`AIRLINK`, `PSO`) · `21` `PASS_CONSERVATIVE_PROXY` · `4` `PROXY_FLAGGED_FOOTNOTE_REQUIRED` (`DGKC`, `HUBC`, `NML`, `OGDC`) · `2` `FAIL_VERIFIED_SCREEN` (`SNGP` `23.72%`, `SSGC` `24.82%`).

---

## 4. Vercel Edge Rate Limiting & Production Security Checklist

### 4.1 Staged Vercel Edge WAF Rules (`psx-kmi30-api` — Draft Only, Not Yet Published)
Discovered and respected Vercel Hobby plan quota (**1 active Edge rate-limit rule** per project):
1. **`Rate limit API (Edge)`** (`id: rule_rate_limit_api_get_xE3swO`, **STAGED DRAFT**):
   - **Condition:** `path starts with /api` (protects ALL `GET` and `POST` endpoints globally at Vercel Edge)
   - **Limit:** `240 req / 60s` (`fixed_window`, key `ip`) · **Initial Action:** `log` (safe zero-false-positive rollout per Vercel Firewall best practices; complements FastAPI's tighter per-method limiter of `120 GET/min`, `30 POST/min` returning HTTP `429`)
2. **`Block exploit probes`** (**STAGED DRAFT**):
   - **Condition:** `path in ["/wp-admin", "/.env", "/.git/config", "/phpmyadmin"]` · **Initial Action:** `log`
- **Live Prod Status:** `"active": null` (unchanged until operator runs `vercel firewall publish --project psx-kmi30-api --confirm-name psx-kmi30-api`).

### 4.2 Complete Security & Serverless Configuration Checklist

| Control | Verified Configuration | Status |
|---|---|---|
| **Production Env Vars** | Backend auto-sets `ENVIRONMENT="production"` and `DEBUG=False` when `VERCEL` env is present (tested under `VERCEL=1` simulation; `0` secrets required on Vercel). Frontend defaults `API_BASE_URL` to `https://psx-kmi30-api.vercel.app/api/v1` in production build (`VITE_API_BASE_URL` optional override). | **PASS** |
| **CORS Policy** | Exact origin `https://psx-kmi30.vercel.app` + project-scoped preview regex `^https://psx-kmi30(?:-[a-z0-9-]+)?\.vercel\.app$`, `allow_credentials=False`, `GET/POST/OPTIONS` only. Rogue `*.vercel.app` origins rejected (verified by Pytest). | **PASS** |
| **CSP & HTTP Security Headers** | **Backend:** `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `HSTS`. **Frontend (`frontend/vercel.json`):** Added strict Vite/Google-Fonts-compatible `Content-Security-Policy` (`connect-src 'self' https://psx-kmi30-api.vercel.app`, `frame-ancestors 'none'`, `object-src 'none'`) + `X-Frame-Options: DENY`, `HSTS`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`. | **PASS** |
| **Rate Limiting (Layered)** | **Layer 1 (Edge):** Staged Vercel WAF `240 req / 60s` per IP on `/api/*`. **Layer 2 (FastAPI):** Sliding-window `120 GET/min` & `30 POST/min` per client IP returning HTTP `429` + `Retry-After` (verified by Pytest). | **PASS** |
| **Serverless DB Cold Start** | `backend/app/core.py` copies `data/psx_kmi30.db` to `/tmp` on `VERCEL=1` (checking both `st_size` and `st_mtime`, unlinking stale `-wal`/`-shm` sidecars, with `tempfile.gettempdir()` fallback on Windows). Simulated `VERCEL=1` returned `HEALTH: online production healthy 3021`. | **PASS** |
| **Slim Dependencies & Secrets** | `pyproject.toml` isolates 9 slim runtime packages from `[optional-dependencies].pipeline`; `from api.index import app` loads `17` routes and `0` heavy offline libs. `git ls-files` secrets scan found `0` secrets; `.env.local` is untracked and ignored by `.gitignore` & `.vercelignore`. | **PASS** |

---

## 5. Reproducible Deployment Artifacts & SHA-256 Manifest

Generated deterministically via `py scripts/release_ops.py package` (double-pass bit-for-bit reproducibility verified; manifest at `release_artifacts/stage11_rc/RELEASE_MANIFEST.json`):

| Artifact / Critical Asset | Files | Raw Size | Compressed Size | Exact SHA-256 | Reproducible |
|---|---:|---:|---:|---|---|
| **`psx-kmi30-api-rc.tar.gz`** | `37` | `38.59 MB` | **`8.11 MB`** | `f3620866e6ea172d5ef2e4c1f3c2238099384b9a36a27aa3bcbd8f1666db4d50` | **YES (2-pass + 0 disk diff)** |
| **`psx-kmi30-frontend-rc.tar.gz`** | `4` | `0.82 MB` | **`0.23 MB`** | `45d9be65702d927f1571549897cd617c44223866b611324fabdec8b1335d0fbf` | **YES (2-pass + 0 disk diff)** |
| `data/psx_kmi30.db` | `1` | `36.61 MB` | — | `767c6e3620b6d13d7dae8a479a6f19f56fe8c0d19d21e80476e1235c01ca0773` | WAL `(0,0,0)` / `ok` / `2026-12-14` |
| `data/raw/market/macro_rates.json` | `1` | `2.88 kB` | — | `4e956c55849404773d8c04d1252a2e3cb1993c16b2e4d52a637629257c073d9a` | Verified |
| `data/raw/metadata/verified_corporate_actions.json` | `1` | `3.61 kB` | — | `bf75b4975ca51259d6a999bf11dcf1bf8f6885bad721bf238ee42cd2a8c4c634` | Verified |
| `data/raw/metadata/verified_shariah_disclosures.json` | `1` | `6.12 kB` | — | `0dedd58a70bf88b43315c319aaad33f08d33a306abfa56e1b27b2ab7b25b58ab` | Verified |
| `frontend/vercel.json` | `1` | `995 B` | — | `023fa803e63c97035b8a0f56e09869a2548b26761fcf56b7ae159c7a6cfdd1dc` | Verified |
| `.github/workflows/daily_psx_sync.yml` | `1` | `5.70 kB` | — | `2df13eb9629092ec38c4ae931c20c8eeb89a919014a5df57c6adcf07c944e807` | Verified |

---

## 6. Final Comparison: Existing Live Production vs. Stage 11 Release Candidate

Captured live via `py scripts/release_ops.py compare-prod` (`release_artifacts/stage11_rc/prod_vs_rc_comparison.json`):

| Dimension | Existing Live Production (`vercel.app`) | Stage 11 Release Candidate (Local) | Delta / Upgrade |
|---|---|---|---|
| **Active DB SHA-256 & Size** | `530754a5...` (`29.09 MB`) | `69ce09c5...` (`36.49 MB`) | Full Stage 8–11 audited DB |
| **`VERIFIED` / `REVIEW` / `REJECTED`** | `2,333` / `197` / `414` | **`3,021`** / **`104`** / **`248`** | **`+688` VER (`+29.5%`)**, `-166` REJ |
| **Runtime Environment** | `"development"` *(bug)* | **`"production"`** (`DEBUG=False`) | Auto-enforced on `VERCEL=1` |
| **API / SPA Security Headers** | `0/6` custom headers (HSTS only; SPA `ACAO: *`) | **`6/6` API + `6/6` SPA headers incl. CSP & Rate-Limit** | Full defense-in-depth |
| **ML Honesty Gate** | `"EXPLORATORY"` *(stale)* | **`"DISABLED"`** (`any_beats=False`) | Strict statistical gate |
| **Shariah Provenance** | Unclassified (`null`) | `1` Bank / `2` Audited Note / `21` Conservative / `4` Proxy Flag / `2` Verified Fail | Zero ambiguity |
| **Live PSX/PUCARS Monitor** | Absent | Active (`30/30` synced, `0` failed, `0` pending) | Exposed in `/health` & UI |
| **TTM Valuation Coverage** | `AIRLINK`, `FCCL`, `PSO` on `FY2026` | **`29/30` TTM** (`AIRLINK`, `FCCL`, `PSO` all `TTM Q1 FY27`) | Only `OGDC` on `FY26` |
| **Sovereign WACC Floor** | `PSO 10.73%`, `SSGC 12.79%` *(sub-sovereign)* | **`PSO 13.85%`, `SSGC 13.85%`** (`0` below `12.85%`) | Dated SBP `Rf=12.85%` provenance |
| **Trade-Readiness Integrity** | `SSGC` false-positive `TRADE_READY`; `LUCK`/`PSO`/`GAL`/`GHNI` falsely divergent | **`6/30 TRADE_READY`** (`DGKC`, `FFL`, `GAL`, `GHNI`, `LUCK`, `PSO`); **`SSGC` & `NRL` honestly `RESEARCH_ONLY`** | Never equates `TRADE_READY` with `BUY` |

---

## 7. Verified Rollback Backups, Rollback Runbook & Post-Deployment Verification

### 7.1 Independently Verified Rollback SQLite Backups (`py scripts/release_ops.py verify-backups` -> `5/5 READY`)

| Backup File (`data/backups/`) | Size | `VERIFIED` / Total | Integrity / FKs | Exact SHA-256 |
|---|---:|---:|---|---|
| `psx_kmi30_pre_stage11_20261214_062937.db` *(Stage 10 baseline)* | `36.21 MB` | `3,005 / 3,359` | `ok` / `0` | `c3f1d958c848c9a1b9c10bea0677111bc803f41f2da2c2f574c90346c1156156` |
| `psx_kmi30_pre_stage10_20261214_043940.db` *(Stage 9 baseline)* | `36.15 MB` | `3,005 / 3,359` | `ok` / `0` | `9c81a8dc344010f44ee26b3dc5272e07377202e9104f3c2136f1ddda50d307cd` |
| `psx_kmi30_pre_stage9_audit_20261214_040433.db` *(Stage 8 closure)* | `36.08 MB` | `3,005 / 3,359` | `ok` / `0` | `09013445d933614945ea4c1eb81977f82322c8ac0e63675dd3ed351d5019e2c0` |
| `psx_kmi30_pre_stage8_closure_20261214_005511.db` | `35.91 MB` | `2,975 / 3,352` | `ok` / `0` | `1f5b4455bf4097d80b31ed93a26bfd7540d7ca73a5f77e6737888cedaf825523` |
| `psx_kmi30_pre_stage8_fixes_20261213_232636.db` | `36.00 MB` | `2,787 / 3,184` | `ok` / `0` | `edca1a4df172b273ba15a6aa873b94857eba94d62b116c73ad57d1d2e76063d6` |

### 7.2 Authorized Release Cutover Commands *(Run ONLY After Explicit Release Approval)*
```powershell
# 1. Deploy Backend (from C:\FYP2)
cd C:\FYP2
vercel.cmd --prod --yes

# 2. Deploy Frontend (from C:\FYP2\frontend)
cd C:\FYP2\frontend
vercel.cmd --prod --yes

# 3. Publish Staged Vercel Edge WAF Rules (initially in safe 'log' mode)
cd C:\FYP2
vercel.cmd firewall diff
vercel.cmd firewall publish --project psx-kmi30-api --confirm-name psx-kmi30-api
# After 24h traffic review at https://vercel.com/ranaayaanazam2005-1245/psx-kmi30-api/firewall:
# vercel.cmd firewall rules update "Rate limit API (Edge)" --rate-limit-action rate_limit --yes
# vercel.cmd firewall rules update "Block exploit probes" --action deny --yes
# vercel.cmd firewall publish --project psx-kmi30-api --confirm-name psx-kmi30-api

# 4. Run Automated Post-Deployment Verification Suite
$env:PYTHONPATH="C:\FYP2"
py scripts/release_ops.py post-deploy-check `
  --api-url https://psx-kmi30-api.vercel.app `
  --spa-url https://psx-kmi30.vercel.app `
  --expected-db-sha 767c6e3620b6d13d7dae8a479a6f19f56fe8c0d19d21e80476e1235c01ca0773
```

### 7.3 Instant Rollback Runbook
- **Instant Serverless Deployment Rollback (<30s):**
  ```powershell
  # Inspect previous live deployments and promote prior stable deployment immediately
  cd C:\FYP2; vercel.cmd ls psx-kmi30-api; vercel.cmd rollback <PREVIOUS_BACKEND_DEPLOY_URL> --yes
  cd C:\FYP2\frontend; vercel.cmd ls psx-kmi30; vercel.cmd rollback <PREVIOUS_FRONTEND_DEPLOY_URL> --yes
  ```
- **Vercel Edge WAF Rollback:**
  ```powershell
  cd C:\FYP2
  vercel.cmd firewall rules disable "Rate limit API (Edge)" --yes
  vercel.cmd firewall publish --project psx-kmi30-api --confirm-name psx-kmi30-api
  ```
- **Local SQLite Database Rollback:**
  ```powershell
  Copy-Item C:\FYP2\data\backups\psx_kmi30_pre_stage11_20261214_062937.db C:\FYP2\data\psx_kmi30.db -Force
  Remove-Item C:\FYP2\data\psx_kmi30.db-wal, C:\FYP2\data\psx_kmi30.db-shm -ErrorAction SilentlyContinue
  ```

---

## 8. Complete Stage 11 Verification Summary

- **Backend Pytest (`py -m pytest -v backend/tests/`):** **`186 passed, 0 failed, 0 skipped`** (`19.34s`).
- **Frontend Checks (`frontend/`):** `npx tsc --noEmit` (**`0` errors**), `npx vitest run` (**`8 passed, 0 failed`**), `npm run build` (**`0` errors**, `dist/assets/index-C5gD8IJn.js 835.38 kB` / `235.40 kB` gzip).
- **Serverless `VERCEL=1` Cold-Start Simulation:** `ENVIRONMENT=production`, `DEBUG=False`, `17` routes, `0` heavy offline libs, `HEALTH: online production healthy 3021`.
- **Stage 8 Frozen Benchmarks:** Both SHA-256 hashes verified bit-for-bit identical.
- **ML Honesty Gate:** Strictly **`DISABLED`** (`any_model_beats_baseline = False`).

---

## 9. Stage 11.1 Final Release Gate Audit & Three-Tier Operational Checklist (`2026-12-14 16:44–16:56 PKT`)

### 9.0 Defects Caught & Fixed During Stage 11.1 Verification
1. **GitHub Actions Missing Monitor Dependencies Fixed:** Auditing `.github/workflows/daily_psx_sync.yml` against `backend/app/services/market_data.py:817-819` revealed `parse_psx_company_page()` imports `bs4` (`beautifulsoup4`) and `lxml`, which were absent from `pyproject.toml` base `dependencies`. Added `[project.optional-dependencies].monitor = ["beautifulsoup4>=4.12.0", "lxml>=4.9.0"]` (keeping Vercel's 9 slim runtime dependencies untouched) and updated `daily_psx_sync.yml` to `pip install ".[monitor]"`.
2. **Windows Task Scheduler Latent Failure Fixed & Verified Live:** `C:\FYP2\logs\` did not exist, so the Stage 11 one-liner (`>> logs\daily_sync.log`) would have failed on first execution. Created self-contained launcher [`scripts/run_daily_sync.cmd`](scripts/run_daily_sync.cmd) (creates `logs\`, sets `PYTHONPATH`, uses exact Python interpreter, logs timestamps and exit code), registered `\PSX_KMI30_Daily_Sync` (Mon–Fri `16:30 PKT`, battery-safe, `StartWhenAvailable`), and verified **two consecutive live runs** via `schtasks /Run`.

### 9.1 Verified and Operational
| Gate | Independent Stage 11.1 Evidence |
|---|---|
| **Windows Task Scheduler (`\PSX_KMI30_Daily_Sync`)** | Registered (`Enabled`, Mon–Fri `16:30 PKT`, battery-safe, Next Run `12/15/2026 4:30:00 PM`). **Run 1 (`16:49:20–16:50:47 PKT`):** `Last Result: 0`, `30/30` synced, **`30` new official `2026-12-14` PSX closes inserted**, `price_lag = 0d`, `0` pending PUCARS filings, `IngestionLog id=3046`. **Run 2 (`16:51:29–16:52:53 PKT`):** `Last Result: 0`, `0` inserted, **`30/30` duplicates prevented**, **`30/30` dual-source matches (`<=2%`)**, `IngestionLog id=3047`. Logged cleanly in `logs/daily_sync.log`. |
| **PUCARS Monitor, Deduplication, Checkpoints & Failure Alerts** | Verified live (`30/30`, `0` pending filings, `live_monitor_checkpoint.json` + `IngestionLog` persisted) AND under isolated fault-injection against a temp DB copy: confirmed `PSX_FETCH_FAILED`, `PARTIAL_FAILURE`, `FAILED` (`consecutive_failures: 0 -> 1 -> 2`), `DUAL_SOURCE_PRICE_DISCREPANCY`, `CIRCUIT_BREAKER_ANOMALY` quarantine (row blocked from DB), `NEW_PUCARS_FILING_DETECTED` (`doc_id` + `pdf_url` captured), and `DUPLICATE_PREVENTED_VERIFIED`. |
| **Release Artifacts & Bundle Parity** | `psx-kmi30-api-rc.tar.gz` (`37` files, `8.11 MB` gzip, `SHA-256: f3620866...4d50`, **`0` disk mismatches**) and `psx-kmi30-frontend-rc.tar.gz` (`4` files, `0.23 MB` gzip, `SHA-256: 45d9be65...0fbf`, **`0` disk mismatches**). Frontend JS bundle (`index-C5gD8IJn.js`) contains `https://psx-kmi30-api.vercel.app`, `0` `localhost:8000` leaks, and `0` secret/token leaks (`VERCEL_OIDC_TOKEN` / JWT absent). |
| **Backup Restoration Drill** | All `5/5` backups in `data/backups/` verified `integrity_check = ok`, `fk_errors = 0`. Restored `psx_kmi30_pre_stage11_20261214_062937.db` into an isolated temp path and booted FastAPI via `DATABASE_URL`: `/api/v1/health` returned `200 OK` (`database=healthy`, `db_integrity=ok`, `3,005 VERIFIED`) and `/api/v1/valuation/PSO` returned `200 OK` (`FV=313.88`, `WACC=13.85%`); original backup SHA-256 (`c3f1d958...`) untouched. |
| **Env Vars, Routes, Security Headers & `VERCEL=1` Runtime** | `vercel.cmd env ls` confirmed `0` stale/conflicting project env vars on both `psx-kmi30-api` and `psx-kmi30`; `0` secrets tracked in Git. Simulated `VERCEL=1` runtime confirmed `ENVIRONMENT=production`, `DEBUG=False`, `/tmp` SQLite cold-start copy, **`22/22` OpenAPI routes under `/api/v1/*`**, `0` heavy offline libs loaded, `6/6` API security headers + `X-RateLimit-Limit`, rogue `evil-attacker.vercel.app` CORS rejected (`ACAO=null`), `database_url` masked (`sqlite://***`), `ML=DISABLED`, `30/30` screener rows, `6/30 TRADE_READY`. |
| **DB Integrity, Benchmarks & Full Test Suites** | Active RC DB (`767c6e36...0773`, `36.61 MB`, `39,228` price rows, max date `2026-12-14`, `WAL (0,0,0)`, `integrity_check = ok`, `fk_errors = 0`). Both frozen Stage 8 benchmarks bit-for-bit verified untouched. **`186/186` Pytest passed** (`18.98s`), **`8/8` Vitest passed**, `tsc --noEmit` `0` errors, `vite build` `0` errors. |

### 9.2 Configured but Not Activated
| Component | Current State & Pre-Activation Assessment |
|---|---|
| **Production Vercel Deployments (`psx-kmi30-api` & `psx-kmi30`)** | Linked via `.vercel/project.json` (`prj_I3WmX7LBQ2jzXAsaZQ9S1RCkFL9D` / `prj_ZUqi3HOlSA0eLtn4s6yN9n8viQzz`) and untouched (`prod_db_sha256` still `530754a5...`). Awaiting explicit deployment authorization. |
| **Staged Vercel Edge WAF Rules (`psx-kmi30-api`)** | Validated via `vercel.cmd firewall rules inspect --json` (`valid: true`, `validationErrors: null`, `"active": null` on live prod):<br>1. `Rate limit API (Edge)` (`rule_rate_limit_api_get_xE3swO`): `op=pre`, `path=/api` (matches `22/22` OpenAPI routes; excludes `/docs`, `/redoc`, `/openapi.json`), `240 req / 60s` `fixed_window` per `ip`, `action=log`. SPA triggers `3–5` API calls per view load, so solo-user false-positive risk is near-zero; moderate risk exists only under shared corporate/university/Pakistan mobile CGNAT IPs (~25+ simultaneous users refreshing rapidly), making **24h `log`-only observation mandatory** before switching to `rate_limit` (`429`). Layers cleanly above FastAPI's tighter per-instance `120 GET / 30 POST` sliding-window limiter.<br>2. `Block exploit probes` (`rule_block_exploit_probes_9Kevt7`): `op=inc`, exact paths `["/wp-admin", "/.env", "/.git/config", "/phpmyadmin"]`, `action=log`. Zero false-positive overlap with app routes; safe to switch to `deny` after 24h observation (note: exact match does not catch subpaths like `/wp-admin/install.php`, which still return FastAPI `404`). |
| **GitHub Actions Workflow (`.github/workflows/daily_psx_sync.yml`)** | Workflow fixed to `pip install ".[monitor]"` with `permissions: contents: read`, DB/benchmark integrity checks, alert annotations, and `30`-day checkpoint artifact upload — **NOT active** (no GitHub remote, uncommitted file, `secrets.PSX_DB_ARTIFACT_URL` unconfigured, `0` workflow executions). |
| **4 Conservative Shariah Proxy Flags (`DGKC`, `HUBC`, `NML`, `OGDC`)** | Audited verbatim from SECP Fourth Schedule FY2026 footnotes and intentionally preserved as `PROXY_FLAGGED_FOOTNOTE_REQUIRED` pending independent Shariah board confirmation (non-blocking by design). |

### 9.3 Outstanding Blockers / Conditions Before Production Authorization
1. **Uncommitted Git Working Tree & Disconnected GitHub Remote (Pre-Cutover Condition):** All Stages 8–11 edits (`32+` modified files, `.github/workflows/daily_psx_sync.yml`, `scripts/release_ops.py`, `scripts/run_daily_sync.cmd`, Stage 8–11 reports, metadata JSONs) are currently uncommitted on local `main` (`HEAD` is still `3f62936`), `git remote -v` is empty, and `gh` CLI is not installed. **Required before cutover:** Commit the verified release candidate cleanly to Git and tag the release so `RELEASE_MANIFEST.json` `git_head_sha` matches the exact deployed code; connect a GitHub remote + configure `secrets.PSX_DB_ARTIFACT_URL` + run one `workflow_dispatch` test if cloud GitHub Actions scheduling is desired.
2. **Serverless SQLite Production Freshness Architecture (Operational Operating-Model Condition):** Local Windows Task Scheduler (`\PSX_KMI30_Daily_Sync`) is **operational locally** (verified `2/2` runs), **but** it runs interactively on this Windows host (`Logon Mode: Interactive only`) and updates only local `C:\FYP2\data\psx_kmi30.db`. Similarly, `.github/workflows/daily_psx_sync.yml` uploads only the checkpoint JSON artifact and does not push updated SQLite rows into Vercel's read-only serverless bundle. **Required decision before cutover:** Explicitly accept the **controlled-redeploy operating model** (run `\PSX_KMI30_Daily_Sync` post-close + trigger controlled `vercel.cmd --prod --yes` snapshot republishing when updating live prices), **or** wire an external managed database / automated redeploy hook in a follow-on stage before relying on unattended cloud daily price refreshes.
3. **WAF Safe-Rollout Gate (Post-Cutover Procedure):** Publish the 2 staged Vercel Edge WAF rules in **`log`** mode first and verify zero false positives over 24 hours before switching to `rate_limit` / `deny`.

### 9.4 Stage 11.1 Final Verdict
**`CONDITIONALLY READY`** — The release candidate is technically verified end-to-end (`186/186` Pytest, `8/8` Vitest, `0d`-lag `2026-12-14` DB, `0`-mismatch artifacts, verified restore drill, `2/2` live Windows Task Scheduler runs, ML strictly `DISABLED`, production untouched) and ready for controlled cutover once Condition 1 (Git commit/tag for release traceability) and Condition 2 (explicit acceptance of the local-sync + controlled-redeploy operating model vs. connecting GitHub Actions + persistent cloud DB) are confirmed by the release owner.
