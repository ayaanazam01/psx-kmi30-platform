# PSX KMI-30 Fundamental Analysis & Equity Valuation Platform

Clean-room institutional equity research, fundamental analysis, Shariah compliance screening, multi-model intrinsic valuation, quantitative factor ranking, and walk-forward machine learning research platform covering the 30 constituents of the Pakistan Stock Exchange (PSX) **KMI-30 Islamic Index**.

> **Clean-Room & Data Integrity Notice**
> This codebase and dataset were built independently inside `C:\FYP2`. All financial figures carry immutable source PDF SHA-256 hashes, page numbers, and note disclosures where present; `161` official annual reports were scanned cleanly with zero fabricated numbers, zero silent imputation of missing financial statements, and explicit documentation of every unavailable report, metric, or blocker.

---

## Core Architecture

- **Backend**: FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic (`14` relational ORM tables) + modular Python domain services under `backend/app/services/`.
- **Database**: Local SQLite (`sqlite:///./data/psx_kmi30.db` with `WAL` mode & `PRAGMA foreign_keys=ON`) verified across full test and integration suites. PostgreSQL 15+ configuration (`docker-compose.yml` + `DATABASE_URL`) is provided, though PostgreSQL runtime migrations remain **unverified** in this environment due to the absence of local Docker/PostgreSQL services.
- **Document Extraction & OCR**: PyMuPDF coordinate-clustering parser (`PYMUPDF_COORDS`) with automatic multi-page landscape spread splitting and `Tesseract OCR v5` + Pillow fallback (`TESSERACT_OCR_V5`) for scanned annual reports, calibrated against PSX Data Portal financial summaries and audited by balance-sheet/P&L/cash-flow invariant gates.
- **Frontend**: React 18 + Vite + TypeScript + Tailwind CSS + Recharts featuring **14 analytical views**, an interactive DCF/WACC sensitivity simulator, and an interactive **Provenance Drawer** linking statement line items back to PDF source filename, SHA-256 checksum, extraction method, and page reference.

---

## Quick Start (Windows PowerShell / Clean Installation)

> On Windows PowerShell where `npm.ps1` is blocked by execution policy, invoke `npm.cmd` directly.

### 1. Environment & Python Dependencies

```powershell
cd C:\FYP2
Copy-Item .env.example .env -ErrorAction SilentlyContinue
python -m pip install -r requirements.txt
```

*Requires Python 3.11+ (verified on Python 3.15.0) and Node.js 18+.*

### 2. Database Initialization & Migrations

```powershell
python -m alembic upgrade head
```

### 3. Execute End-to-End Research Pipeline (Phases 1–8)

To run Phases 3–8 on already extracted/persisted statements (or run without `--skip-ingestion` to execute full Phase 1–2 PDF ingestion from `Reports/`):

```powershell
# Full pipeline (Phases 1 -> 8):
python scripts/run_pipeline.py

# Analytical & ML phases only (using cached DB statements & market data):
python scripts/run_pipeline.py --skip-ingestion --skip-market
```

### 4. Start Backend & Frontend Servers

**Terminal 1 — FastAPI Backend (`127.0.0.1:8000`):**

```powershell
cd C:\FYP2
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — React + Vite Frontend (`127.0.0.1:5173`, proxies `/api` to `:8000`):**

```powershell
cd C:\FYP2\frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173/` in a browser (Swagger OpenAPI docs available at `http://127.0.0.1:8000/docs`).

---

## Automated Tests & Production Build

```powershell
# Backend unit, invariant, Shariah, valuation, quant/ML, and API integration tests
python -m pytest -v backend/tests/

# Frontend unit tests & TypeScript production bundle
cd C:\FYP2\frontend
npm.cmd run test:run
npm.cmd run build
```

---

## Key Project Paths

| Path | Purpose |
|---|---|
| `backend/app/models/` | 14 SQLAlchemy ORM tables covering companies, statements, ratios, Shariah, valuations, quant, ML, and audit logs |
| `backend/app/services/ocr/` | Clean-room `pdf_extractor.py` & `ingestion_pipeline.py` (PyMuPDF + Tesseract OCR + scale calibration) |
| `backend/app/services/ratios/` | Pure-Python fundamental ratios (`fundamental_engine.py`), forensic scores (`forensic_scores.py`), and 6-screen KMI-30 compliance (`shariah_engine.py`) |
| `backend/app/services/valuation/` | Emerging-market CAPM/WACC (`cost_of_capital.py`) & FCFF DCF / 2-stage DDM / Bank RIM / multiples (`valuation_engine.py`) |
| `backend/app/services/quant/` | 8-pillar winsorized percentile ranker & screener (`quant_scorer.py`) |
| `backend/app/services/ml/` | Purged & embargoed walk-forward ML research pipeline with strict Null-Result enforcement (`ml_pipeline.py`) |
| `backend/app/api/routers/` | 11 modular REST & CSV/Markdown export routers mounted in `backend/app/main.py` |
| `frontend/src/pages/` | 14 analytical React pages + interactive `ProvenanceDrawer.tsx` |
| `scripts/run_pipeline.py` | Idempotent master orchestrator for Phases 1–8 |
| `docs/FINAL_*.md` | Final project, test, coverage, valuation, ML, limitations, and demo reports |
