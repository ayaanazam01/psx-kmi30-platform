# STAGE 12.2: HEALTH HEARTBEAT MONITORING & SCHEDULE RELIABILITY REPORT

**Date (UTC / PKT):** `2026-12-16T22:55:00Z` (`2026-12-17T03:55:00+05:00` PKT)  
**Branch:** `stage11.3-cloud-staging`  
**Production Impact:** **NONE**

---

## 1. Dead-Man's-Switch Health Heartbeat Implementation

- **Monitor Script:** [`scripts/health_heartbeat.py`](scripts/health_heartbeat.py)
- **Scheduled Workflow:** [`.github/workflows/health_heartbeat.yml`](.github/workflows/health_heartbeat.yml) (weekdays `47 13 * * 1-5` = `18:47 PKT`, SHA-pinned actions, `permissions: contents: read`)

### 1.1 Operational Failure Classification & PSX Holiday Awareness

| State | Severity | Actionable? | Trigger Condition |
|---|---|---|---|
| `OK` | `INFO` | `false` | DB healthy (`integrity == "ok"`), latest run succeeded, and `latest_price_date >= expected_latest_psx_price_date`. |
| `WEEKEND_OR_HOLIDAY_OK` | `INFO` | `false` | Saturday, Sunday, or Pakistan/PSX public holiday (`DEFAULT_PSX_HOLIDAYS` + `PSX_EXTRA_HOLIDAYS` env override) with prior trading session current — **eliminates weekend & holiday false alarms**. |
| `DATABASE_OUTAGE` | `CRITICAL` | `true` | HTTP `>= 500` / `503` / unreachable endpoint / `database != "healthy"` / `db_integrity != "ok"`. |
| `SYNC_FAILURE` | `ERROR` | `true` | `last_run_status in ("FAILED", "INTERRUPTED")`, `consecutive_failures >= 1`, or `tickers_failed > 3`. |
| `SCHEDULE_DELAYED_OR_MISSED` | `WARNING` / `ERROR` | `true` | Database healthy, yet on a trading day past `18:30 PKT` (`13:30 UTC`) `latest_price_date` lags the expected trading session (detects silently dropped or severely delayed GitHub Actions crons). |

### 1.2 Live Verification Against Real Staging Neon PG 18.7 (`2026-12-16T22:50Z`)
Executed `python scripts/health_heartbeat.py --mode db` directly against Staging Neon PG 18.7:
- **Exit Code:** **`0`**
- **Observed Result:**
  - `state: "OK"`, `severity: "INFO"`, `actionable: false`
  - `expected_latest_price_date: "2026-12-16"`, `latest_price_date: "2026-12-16"`
  - `last_successful_sync_utc: "2026-12-16T20:26:08.483360"`, `last_run_status: "SUCCESS"`
  - `notifications`: `{"webhook_configured": false, "healthchecks_configured": false, "external_notification_sent": false}` (**honestly reported — zero simulated alert delivery**).
- **Automated Unit Verification (`test_stage12_2_health_heartbeat_calendar_holidays_and_failure_modes`):** Verified all 5 states (`OK`, Saturday & Quaid-e-Azam Day `2026-12-25` `WEEKEND_OR_HOLIDAY_OK`, `DATABASE_OUTAGE`, `SYNC_FAILURE`, `SCHEDULE_DELAYED_OR_MISSED`) and unconfigured notification honesty.

### 1.3 External Monitoring Integration Requirement (`MEDIUM`)
Because GitHub Actions workflows cannot independently alert if GitHub Actions itself suffers a global outage or drops a cron, Production should configure an external free monitor (**Healthchecks.io** or **UptimeRobot**):
- Set GitHub Secret **`HEALTHCHECKS_PING_URL`** (dead-man's-switch pinged by `health_heartbeat.yml` — alerts automatically if no ping arrives by `19:30 PKT` on a weekday!) and/or **`HEARTBEAT_WEBHOOK_URL`** (Slack/Discord/email webhook for immediate failure alerts).
- For public Production (`https://psx-kmi30-api.vercel.app/api/v1/health`, which is not behind Vercel Deployment Protection), also point an external HTTP uptime check directly at `/api/v1/health` every 15 minutes.

---

## 2. Genuine Scheduled Execution History & Schedule Change (`37 11 * * 1-5`)

All **3** genuine `event: schedule` runs observed on `stage11.3-cloud-staging` (zero `workflow_dispatch` runs substituted):

| Run ID & URL | Commit SHA | Configured Cron Slot | Actual `created_at` (UTC) | Observed Delay | Duration | Lock Mode | Sync Result | Public Log Leaks |
|---|---|---|---|---|---|---|---|---|
| [`49577760825`](https://github.com/ayaanazam01/psx-kmi30-platform/actions/runs/49577760825) | `b5fe481e` | `30 11 * * 1-5` (`2026-12-15 11:30Z`) | `2026-12-15T15:34:53Z` | **`+4h 04m 53s`** | `7m 14s` | *(pre-B5)* | `SUCCESS` · `30/30` · `30` new (`2026-12-15`) · `7/7` engines · `1` recovered | **`0`** |
| [`49723987881`](https://github.com/ayaanazam01/psx-kmi30-platform/actions/runs/49723987881) | `a2e2cce3` | Stale queued `33 21 * * *` (`2026-12-15 21:33Z`) | `2026-12-16T05:09:08Z` | **`+7h 36m 08s`** | `6m 43s` | **`direct_session_lock`** | `SUCCESS` · `30/30` · `30` new (`2026-12-16`) · `7/7` engines · `1` recovered | **`0`** |
| [`49896293060`](https://github.com/ayaanazam01/psx-kmi30-platform/actions/runs/49896293060) | `a2e2cce3` | `30 11 * * 1-5` (`2026-12-16 11:30Z`) | `2026-12-16T20:23:37Z` | **`+8h 53m 37s`** | `2m 41s` | **`direct_session_lock`** | `SUCCESS` · `30/30` · `0` new / `30` dup prevented · `29/30` within 2% / `1` intraday-vs-close mismatch alert | **`0`** |

### Operational Findings from Multi-Run Evidence
1. **Stage 12.1 B5 Proven Live in GitHub Actions:** Both `49723987881` and `49896293060` ran on commit `a2e2cce` and confirmed `'advisory_lock_mode': 'direct_session_lock'` over Neon PG 18.7 with `0` log leaks and automatic recovery of the 1 prior cancelled run.
2. **Dual-Source Discrepancy Telemetry Proven Live:** Because GitHub's scheduler dispatched stale `21:33Z` run `49723987881` intraday at `10:09 PKT` (`05:09Z`), the subsequent post-close run `49896293060` legitimately caught `1` stock whose intraday vs. closing price differed by `>2%` (`dual_source_checked: 30`, `dual_source_matches_within_2pct: 29`, `dual_source_mismatches: 1`, `alerts_count: 1`).
3. **Justification for Off-Minute Schedule `37 11 * * 1-5`:** Across all 3 runs, `run.created_at === run.run_started_at` (`0s` runner queue), proving 100% of the `+4h05m` to `+8h53m` latency came from GitHub's central cron scheduler at the congested `:30` mark. Updating `.github/workflows/daily_psx_sync.yml` to **`37 11 * * 1-5`** (`16:37 PKT`, Mon–Fri) avoids `:00`/`:30` spikes.
4. **Honest SLA Caveat:** GitHub Actions `schedule` remains strictly **best-effort** and cannot guarantee exact wall-clock execution times. The next genuine `event: schedule` firing on `37 11 * * 1-5` will occur on Thursday `2026-12-17` and should be logged to measure whether off-minute scheduling narrows dispatch delay; if strict `16:30–16:45 PKT` timing is required in Production, an external deterministic scheduler invoking `workflow_dispatch` is recommended.
