# PSX KMI-30 Fundamental Analysis & Equity Valuation Platform

Clean-room institutional equity research, fundamental analysis, Shariah compliance screening, multi-model intrinsic valuation, quantitative factor ranking, and walk-forward machine learning research platform covering all **30 constituents** of the Pakistan Stock Exchange (PSX) **KMI-30 Islamic Index**.

- **Live Frontend SPA:** `https://psx-kmi30.vercel.app`
- **Live Backend API:** `https://psx-kmi30-api.vercel.app` (`22` REST endpoints, Swagger docs at `/docs`)

---

## Core Architecture

- **Backend (`backend/app/`):** FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic (`15` relational ORM tables consolidated in `core.py` including `statement_audit_log`, `2` balanced router modules in `api/`, and `7` flat domain service modules under `services/`).
- **Database:** SQLite (`sqlite:///./data/psx_kmi30.db` with `WAL` mode & `PRAGMA foreign_keys=ON`), automatically copied to `/tmp/` on Vercel serverless cold start for read-only filesystem safety.
- **Document Extraction & OCR:** PyMuPDF coordinate-clustering parser (`pdf_extractor.py`) with multi-page landscape spread splitting, cumulative YTD quarterly disambiguation, and `Tesseract OCR v5` fallback calibrated against PSX Data Portal benchmarks and audited by BS/PL/CF identity gates.
- **Quant & Valuation:** Pakistan-adjusted CAPM/WACC, through-the-cycle margin-faded FCFF DCF, 2-stage DDM, Bank RIM / Justified P/B (`MEBL`), circular-debt haircuts, and PSX-calibrated 8-pillar quant scoring (Cash Flow 20%, Growth 20%, Value 16%, Quality 14%, Momentum 10%, Balance Sheet 7%, Dividend 7%, Low Volatility 6%).
- **Frontend (`frontend/`):** React 18 + Vite + TypeScript + Tailwind CSS + Recharts serving **14 analytical views** across 4 domain page modules, an interactive DCF/WACC sensitivity simulator, and a line-item **Provenance Drawer**.

---

## Quick Start (Windows PowerShell)

> On Windows PowerShell where `npm.ps1` is blocked by execution policy, invoke `npm.cmd` and `npx.cmd` directly.

### 1. Python Dependencies (`pyproject.toml` Single Source of Truth)

```powershell
cd C:\FYP2
# Slim API runtime only (matches Vercel backend):
python -m pip install -e .

# Full local development, OCR, quant & ML pipeline:
python -m pip install -e ".[pipeline]"
```

*Requires Python 3.11+ and Node.js 18+.*

### 2. Database Schema & Migrations

```powershell
python -m alembic upgrade head
# Or idempotent SQLAlchemy initialization + Phase 7 schema check:
python -c "from backend.app.core import init_db; init_db()"
```

### 3. Run End-to-End Research Pipeline (Phases 1–8)

```powershell
# Full pipeline (Phases 1 -> 8):
python scripts/run_pipeline.py

# Analytical & ML phases only (using persisted DB statements & market data):
python scripts/run_pipeline.py --skip-ingestion --skip-market
```

### 4. Start Local Servers

```powershell
# Terminal 1 — FastAPI Backend (http://127.0.0.1:8000)
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — React + Vite Frontend (http://127.0.0.1:5173)
cd C:\FYP2\frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

---

## Automated Tests & Production Build

```powershell
# Backend test suite (170 unit, invariant, dual frozen blind/OCR benchmarks, provenance, Shariah, valuation, quant/ML, golden & API tests)
python -m pytest -v backend/tests/

# Frontend unit tests, strict TypeScript check & production bundle
cd C:\FYP2\frontend
npx.cmd vitest run
npx.cmd tsc --noEmit
npm.cmd run build
```

---

## Consolidated Project Layout

| Path | Purpose |
|---|---|
| `api/index.py` | Vercel serverless Python entrypoint exporting FastAPI `app` |
| `backend/app/main.py` | FastAPI application factory, CORS, `/api/v1/health`, `/api/v1/system/status` |
| `backend/app/core.py` | Settings, centralized `ROOT_DIR`, SQLite/Vercel `/tmp` session, 15 ORM models (incl. `StatementAuditLog`), Pydantic valuation contracts |
| `backend/app/api/fundamentals_and_valuation.py` | Company overview, memo, provenance, financials, ratios, Shariah, valuation & DCF simulation routes |
| `backend/app/api/market_and_research.py` | Universe, dashboard, macro, market prices, screener, sectors, compare, ML, quality & report download routes |
| `backend/app/services/ingestion.py` | Phase 1 KMI-30 universe/manifest builder + Phase 2 annual/quarterly PDF persistence orchestrator |
| `backend/app/services/market_data.py` | Phase 4 `yfinance` OHLCV, corporate actions, Blume beta & runtime-safe `load_macro_rates` |
| `backend/app/services/pdf_extractor.py` | Coordinate-aware PyMuPDF table parser, Tesseract OCR v5 fallback & BS/PL/CF identity gates |
| `backend/app/services/fundamentals.py` | Ratios, TTM engine, forensic scores (Beneish M, Altman Z', Sloan, Piotroski F) & 6-screen KMI-30 Shariah |
| `backend/app/services/valuation.py` | CAPM/WACC, FCFF DCF with cyclical margin fade, 2-stage DDM, Bank RIM/PB, Multiples & circular-debt haircuts |
| `backend/app/services/quant_research.py` | 8-pillar quant ranker (lazy NumPy) + sector intelligence & company equity research memo synthesis |
| `backend/app/services/ml_pipeline.py` | Point-in-time panel, 12-fold purged walk-forward CV, Ridge/ElasticNet/RF/XGBoost & SHAP attribution |
| `backend/migrations/` | Retained Alembic schema migration environment (`env.py`, `canonical_schema_v1.py`) |
| `backend/tests/` | Consolidated `test_engines.py` & `test_integration_and_golden.py` (`168` tests) + `psx_golden_dataset.json` + frozen `independent_frozen_blind_benchmark.json` |
| `frontend/src/components/ui.tsx` | Consolidated `AppLayout`, `ProvenanceDrawer` & `ValuationComponents` |
| `frontend/src/pages/` | 4 domain modules (`MarketPages`, `CompanyPages`, `ValuationSectorPages`, `ResearchSystemPages`) serving all 14 routes |
| `scripts/run_pipeline.py` | Idempotent master orchestrator for Phases 1–8 |
| `docs/PSX_KMI30_Complete_Project_Documentation.pdf` | Complete technical documentation monograph |
