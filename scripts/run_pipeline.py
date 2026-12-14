"""
Master End-to-End Idempotent Pipeline Orchestrator (Phases 1 - 8).

Executes cleanly in sequence:
1. Build universe & official report manifest (Phase 1)
2. Extract, calibrate, validate & persist financial statements (Phase 2)
3. Fetch 5Y daily OHLCV, corporate actions, macro rates & betas (Phase 4)
4. Compute fundamental ratios, forensic scores & Shariah screening (Phase 3)
5. Execute multi-model equity valuations (DCF, DDM, Bank RIM, Relative Multiples) (Phase 5)
6. Compute multi-factor quantitative ranking & sector intelligence (Phases 6 - 7)
7. Run leak-free purged walk-forward ML research experiment (Phase 8)
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("psx_pipeline")


def run_all(skip_ingestion: bool = False, skip_market: bool = False) -> None:
    if not skip_ingestion:
        logger.info("=== Phase 1: Universe & Report Manifest ===")
        from backend.app.services.ingestion import build_universe_and_manifests as run_phase1
        run_phase1()

        logger.info("=== Phase 2: PDF Extraction & Statement Validation ===")
        from backend.app.services.ingestion import run_ingestion_pipeline
        run_ingestion_pipeline(enable_ocr_fallback=True)

    if not skip_market:
        logger.info("=== Phase 4: Macro Rates, Market Prices, Corporate Actions & Beta ===")
        from backend.app.services.market_data import persist_macro_rates, run_market_data_fetch
        persist_macro_rates()
        run_market_data_fetch(years=5)

    logger.info("=== Phase 3: Fundamental Ratios, Forensics & KMI-30 Shariah Screening ===")
    from backend.app.services.fundamentals import run_fundamentals_persistence
    run_fundamentals_persistence()

    logger.info("=== Phase 5: Sector-Specific Equity Valuation Engine ===")
    from backend.app.services.valuation import run_valuation_pipeline
    run_valuation_pipeline()

    logger.info("=== Phase 7: Multi-Factor Quantitative Ranking & Screening ===")
    from backend.app.services.quant_research import run_quant_scoring
    run_quant_scoring()

    logger.info("=== Phase 6: Sector Intelligence Summary ===")
    from backend.app.services.quant_research import build_sector_intelligence
    build_sector_intelligence()

    logger.info("=== Phase 8: Leak-Free ML Research Pipeline ===")
    from backend.app.services.ml_pipeline import run_ml_research_pipeline
    run_ml_research_pipeline()

    logger.info("=== ALL PIPELINE PHASES (1-8) COMPLETED CLEANLY ===")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run PSX KMI-30 Research Pipeline")
    parser.add_argument(
        "--mode",
        choices=["full", "daily-sync", "cloud-sync"],
        default="full",
        help="Pipeline execution mode",
    )
    parser.add_argument("--dry-run", action="store_true", help="Daily/cloud sync dry run (no DB/checkpoint writes)")
    parser.add_argument("--force-refresh", action="store_true", help="Force downstream valuation/quant/risk refresh in cloud-sync mode")
    parser.add_argument("--trigger-source", default="manual", help="Execution trigger label stored in pipeline_runs")
    parser.add_argument("--skip-ingestion", action="store_true", help="Skip Phase 1-2 PDF re-ingestion")
    parser.add_argument("--skip-market", action="store_true", help="Skip Phase 4 yfinance market fetch")
    args = parser.parse_args()
    if args.mode == "cloud-sync":
        from backend.app.services.cloud_worker import run_cloud_sync_pipeline
        res = run_cloud_sync_pipeline(
            trigger_source=args.trigger_source,
            dry_run=args.dry_run,
            force_refresh=args.force_refresh,
        )
        logger.info("CLOUD SYNC PIPELINE COMPLETE: status=%s summary=%s", res.get("run_status"), res.get("summary") or res.get("error"))
        if res.get("run_status") in ("FAILED", "LOCK_CONTENTION"):
            sys.exit(1)
    elif args.mode == "daily-sync":
        from backend.app.services.market_data import sync_psx_daily_and_pucars
        cp = sync_psx_daily_and_pucars(dry_run=args.dry_run)
        logger.info("DAILY PSX & PUCARS SYNC COMPLETE: %s", cp["summary"])
    else:
        run_all(skip_ingestion=args.skip_ingestion, skip_market=args.skip_market)
