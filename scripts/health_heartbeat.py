"""
Stage 12.2: PSX KMI-30 Dead-Man's-Switch Health Heartbeat & Freshness Monitor.

Capabilities:
  - Inspects live API `/api/v1/health` (HTTP mode) OR directly inspects PostgreSQL `pipeline_runs`
    & `market_observations` (DB mode, used by GitHub Actions on Deployment-Protected Preview environments).
  - PSX Trading Calendar & Pakistan Public Holiday aware: avoids false alarms on Saturday/Sunday
    and official Pakistan / PSX market holidays.
  - Clearly distinguishes four actionable operational states:
      1. `OK` / `WEEKEND_OR_HOLIDAY_OK` (healthy, fresh for latest PSX trading session)
      2. `DATABASE_OUTAGE` (`CRITICAL`: HTTP 5xx/503, DB unreachable, or integrity != ok)
      3. `SYNC_FAILURE` (`ERROR`: latest pipeline run FAILED/INTERRUPTED or consecutive failures)
      4. `SCHEDULE_DELAYED_OR_MISSED` (`WARNING`/`ERROR`: DB healthy on a trading day past grace
         window, yet scheduled sync did not complete for today's PSX close)
  - Supports external webhook alerting (`HEARTBEAT_WEBHOOK_URL`) and dead-man's-switch ping
    (`HEALTHCHECKS_PING_URL`), NEVER fabricating delivery when unconfigured and NEVER logging secrets.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Set

import requests
from sqlalchemy import func, text

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

PKT = dt.timezone(dt.timedelta(hours=5))

# Fixed & annually maintained PSX / Pakistan public holidays (YYYY-MM-DD).
# Can be extended via comma-separated PSX_EXTRA_HOLIDAYS env var without code changes.
DEFAULT_PSX_HOLIDAYS: Set[str] = {
    "2026-02-05",  # Kashmir Day
    "2026-03-23",  # Pakistan Day
    "2026-05-01",  # Labour Day
    "2026-05-28",  # Youm-e-Takbeer
    "2026-08-14",  # Independence Day
    "2026-11-09",  # Iqbal Day
    "2026-12-25",  # Quaid-e-Azam Day
    "2027-02-05",
    "2027-03-23",
    "2027-05-01",
    "2027-08-14",
    "2027-11-09",
    "2027-12-25",
}


def get_psx_holidays(extra_holidays: Optional[Set[str]] = None) -> Set[str]:
    holidays = set(DEFAULT_PSX_HOLIDAYS)
    env_extra = os.environ.get("PSX_EXTRA_HOLIDAYS", "").strip()
    if env_extra:
        holidays.update(x.strip() for x in env_extra.split(",") if x.strip())
    if extra_holidays:
        holidays.update(extra_holidays)
    return holidays


def is_psx_trading_day(day: dt.date, holidays: Optional[Set[str]] = None) -> bool:
    if day.weekday() >= 5:  # Saturday (5) or Sunday (6)
        return False
    hol = holidays if holidays is not None else get_psx_holidays()
    return day.isoformat() not in hol


def previous_psx_trading_day(day: dt.date, holidays: Optional[Set[str]] = None) -> dt.date:
    d = day - dt.timedelta(days=1)
    while not is_psx_trading_day(d, holidays):
        d -= dt.timedelta(days=1)
    return d


def expected_latest_psx_price_date(
    now_utc: dt.datetime,
    *,
    post_close_grace_hour_pkt: int = 18,
    post_close_grace_minute_pkt: int = 30,
    holidays: Optional[Set[str]] = None,
) -> tuple[dt.date, bool]:
    """
    Determine the expected latest PSX closing price date at `now_utc`.
    Returns `(expected_price_date, is_non_trading_day)`.
    On a trading day before `18:30 PKT` (giving ~2h buffer after `16:37 PKT` cron for GitHub jitter),
    the previous trading day's close is still acceptable; after `18:30 PKT`, today's close is expected.
    On weekends and Pakistan holidays, the most recent prior trading day is expected (zero false alerts).
    """
    now_pkt = now_utc.astimezone(PKT)
    today_pkt = now_pkt.date()
    if not is_psx_trading_day(today_pkt, holidays):
        return previous_psx_trading_day(today_pkt, holidays), True
    grace_cutoff = dt.time(post_close_grace_hour_pkt, post_close_grace_minute_pkt)
    if now_pkt.time() >= grace_cutoff:
        return today_pkt, False
    return previous_psx_trading_day(today_pkt, holidays), False


def evaluate_health_snapshot(
    snapshot: Dict[str, Any],
    *,
    http_status: int = 200,
    now_utc: Optional[dt.datetime] = None,
    holidays: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """
    Pure, deterministic evaluator classifying system health into:
      - `DATABASE_OUTAGE` (CRITICAL)
      - `SYNC_FAILURE` (ERROR)
      - `SCHEDULE_DELAYED_OR_MISSED` (WARNING / ERROR)
      - `WEEKEND_OR_HOLIDAY_OK` (INFO)
      - `OK` (INFO)
    """
    now = now_utc or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)

    expected_date, is_non_trading = expected_latest_psx_price_date(now, holidays=holidays)

    db_status = str(snapshot.get("database") or "").lower()
    db_integrity = str(snapshot.get("db_integrity") or "").lower()
    if http_status >= 500 or db_status != "healthy" or db_integrity != "ok":
        return {
            "state": "DATABASE_OUTAGE",
            "severity": "CRITICAL",
            "actionable": True,
            "checked_at_utc": now.isoformat(),
            "expected_latest_price_date": expected_date.isoformat(),
            "is_non_trading_day": is_non_trading,
            "http_status": http_status,
            "message": f"Database unavailable or integrity check failed (http={http_status}, database={db_status}, integrity={db_integrity}).",
        }

    fresh = snapshot.get("data_freshness") or {}
    lm = snapshot.get("live_monitor") or {}
    last_run_status = str(fresh.get("last_run_status") or lm.get("run_status") or "UNKNOWN").upper()
    consec_failures = int(fresh.get("consecutive_failures") or lm.get("consecutive_failures") or 0)
    tickers_failed = int(lm.get("tickers_failed") or 0)
    latest_px_str = fresh.get("latest_price_date") or snapshot.get("newest_price_date")
    last_success_utc = fresh.get("last_successful_sync_utc") or lm.get("last_market_sync_utc")

    latest_px = dt.date.fromisoformat(str(latest_px_str)[:10]) if latest_px_str else None

    if last_run_status in ("FAILED", "INTERRUPTED") or consec_failures >= 1 or tickers_failed > 3:
        return {
            "state": "SYNC_FAILURE",
            "severity": "ERROR",
            "actionable": True,
            "checked_at_utc": now.isoformat(),
            "expected_latest_price_date": expected_date.isoformat(),
            "latest_price_date": latest_px.isoformat() if latest_px else None,
            "last_successful_sync_utc": last_success_utc,
            "last_run_status": last_run_status,
            "consecutive_failures": consec_failures,
            "is_non_trading_day": is_non_trading,
            "message": (
                f"Cloud sync failed or interrupted (last_run_status={last_run_status}, "
                f"consecutive_failures={consec_failures}, tickers_failed={tickers_failed})."
            ),
        }

    if latest_px is None or latest_px < expected_date:
        missed_days = (expected_date - latest_px).days if latest_px else 999
        sev = "ERROR" if missed_days >= 2 else "WARNING"
        return {
            "state": "SCHEDULE_DELAYED_OR_MISSED",
            "severity": sev,
            "actionable": True,
            "checked_at_utc": now.isoformat(),
            "expected_latest_price_date": expected_date.isoformat(),
            "latest_price_date": latest_px.isoformat() if latest_px else None,
            "last_successful_sync_utc": last_success_utc,
            "last_run_status": last_run_status,
            "is_non_trading_day": is_non_trading,
            "message": (
                f"Database is healthy but latest PSX price date ({latest_px}) lags expected trading session "
                f"({expected_date}). Scheduled GitHub Actions cron may be delayed or dropped."
            ),
        }

    state = "WEEKEND_OR_HOLIDAY_OK" if is_non_trading else "OK"
    return {
        "state": state,
        "severity": "INFO",
        "actionable": False,
        "checked_at_utc": now.isoformat(),
        "expected_latest_price_date": expected_date.isoformat(),
        "latest_price_date": latest_px.isoformat(),
        "last_successful_sync_utc": last_success_utc,
        "last_run_status": last_run_status,
        "is_non_trading_day": is_non_trading,
        "message": (
            f"Healthy ({state}): DB online, latest PSX prices current through {latest_px.isoformat()} "
            f"(expected {expected_date.isoformat()})."
        ),
    }


def probe_http_health(health_url: str, timeout_sec: int = 20) -> Dict[str, Any]:
    try:
        resp = requests.get(health_url, timeout=timeout_sec)
        try:
            body = resp.json()
        except Exception:
            body = {"database": "unhealthy", "db_integrity": "non_json_response"}
        return evaluate_health_snapshot(body, http_status=resp.status_code)
    except Exception as exc:
        return evaluate_health_snapshot(
            {"database": "unreachable", "db_integrity": type(exc).__name__},
            http_status=503,
        )


def probe_db_health() -> Dict[str, Any]:
    """Direct PostgreSQL/SQLite health & freshness probe for cloud runners behind Deployment Protection."""
    from backend.app.core import MarketObservation, PipelineRun, SessionLocal
    from backend.app.main import _build_freshness_snapshot

    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        newest_px = db.query(func.max(MarketObservation.observation_date)).scalar()
        lm, fresh = _build_freshness_snapshot(db, newest_px)
        snapshot = {
            "database": "healthy",
            "db_integrity": "ok",
            "newest_price_date": newest_px.isoformat() if newest_px else None,
            "live_monitor": lm,
            "data_freshness": fresh,
        }
        return evaluate_health_snapshot(snapshot, http_status=200)
    except Exception as exc:
        return evaluate_health_snapshot(
            {"database": "unhealthy", "db_integrity": type(exc).__name__},
            http_status=503,
        )
    finally:
        db.close()


def dispatch_external_notifications(report: Dict[str, Any]) -> Dict[str, Any]:
    """Send notifications ONLY when authorized external webhook/heartbeat URLs are explicitly configured."""
    webhook_url = os.environ.get("HEARTBEAT_WEBHOOK_URL", "").strip()
    hc_ping_url = os.environ.get("HEALTHCHECKS_PING_URL", "").strip()
    out: Dict[str, Any] = {
        "webhook_configured": bool(webhook_url),
        "healthchecks_configured": bool(hc_ping_url),
        "external_notification_sent": False,
        "details": [],
    }
    if not webhook_url and not hc_ping_url:
        out["reason"] = "No external monitoring integration configured (set HEARTBEAT_WEBHOOK_URL or HEALTHCHECKS_PING_URL)."
        return out

    if hc_ping_url:
        ping_target = hc_ping_url.rstrip("/") + ("/fail" if report.get("actionable") else "")
        try:
            r = requests.post(ping_target, data=report.get("message", ""), timeout=15)
            out["details"].append({"channel": "healthchecks", "sent": r.status_code < 400, "http_status": r.status_code})
            if r.status_code < 400:
                out["external_notification_sent"] = True
        except Exception as exc:
            out["details"].append({"channel": "healthchecks", "sent": False, "error": type(exc).__name__})

    if webhook_url and report.get("actionable"):
        try:
            r = requests.post(webhook_url, json={"service": "psx-kmi30-heartbeat", **report}, timeout=15)
            out["details"].append({"channel": "webhook", "sent": r.status_code < 400, "http_status": r.status_code})
            if r.status_code < 400:
                out["external_notification_sent"] = True
        except Exception as exc:
            out["details"].append({"channel": "webhook", "sent": False, "error": type(exc).__name__})

    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="PSX KMI-30 Dead-Man's-Switch Health Heartbeat Monitor")
    parser.add_argument("--mode", choices=("http", "db"), default="db")
    parser.add_argument("--health-url", default="")
    args = parser.parse_args()

    if args.mode == "http":
        if not args.health_url:
            parser.error("--health-url is required in --mode http")
        report = probe_http_health(args.health_url)
    else:
        report = probe_db_health()

    report["notifications"] = dispatch_external_notifications(report)
    print(json.dumps(report, indent=2))
    return 1 if report.get("actionable") else 0


if __name__ == "__main__":
    sys.exit(main())
