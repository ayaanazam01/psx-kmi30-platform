---
name: python-data-engineering
description: >-
  Use this skill for designing, implementing, and optimizing robust Python backend data
  pipelines, relational database schemas (SQLAlchemy / Alembic / SQLite / PostgreSQL),
  Pydantic data validation contracts, FastAPI REST service architectures, idempotent ETL
  orchestrations, and high-performance caching layers for the PSX KMI-30 application.
---

# Python Data Engineering Skill

This skill governs the backend infrastructure, database schemas, API architecture, data validation contracts, and pipeline engineering that power the PSX KMI-30 platform.

It ensures that financial data extracted by `financial-data-engineering` and models formulated by `quantitative-finance` are reliably stored, indexed, served, and cached with institutional software engineering rigor.

---

## 1. Activation Criteria

### When to Activate
Activate this skill whenever the task involves:
- Designing or modifying relational database tables, foreign keys, indexes, and Alembic migrations.
- Implementing Pydantic models for strict runtime schema validation, data serialization, and API request/response contracts.
- Building, refactoring, or optimizing FastAPI route handlers, middleware, dependency injection, and service layers.
- Orchestrating idempotent batch data pipelines that load normalized financial statements and market price series into persistent storage.
- Implementing caching mechanisms (Redis or diskcache) and query performance optimizations for heavy financial computations.
- Designing data access repositories (DAO pattern) to decouple business logic from raw SQL/ORM queries.
- Managing Python project dependencies, virtual environments, and backend configuration settings (`pydantic-settings`).

### When NOT to Activate
- Do NOT activate for PDF text scraping, table extraction heuristics, or OCR processing $\rightarrow$ Activate `financial-data-engineering`.
- Do NOT activate for calculating financial formulas, discount rates, or factor weights $\rightarrow$ Activate `quantitative-finance`.
- Do NOT activate for machine learning feature selection, cross-validation, or model training $\rightarrow$ Activate `machine-learning-research`.
- Do NOT activate for qualitative equity research notes or Shariah compliance judgments $\rightarrow$ Activate `psx-kmi30-equity-research`.
- Do NOT activate for React components, Tailwind styling, or frontend state management $\rightarrow$ Activate `full-stack-development`.
- Do NOT activate for authoring integration test suites or test runner configurations $\rightarrow$ Activate `software-testing-qa`.

---

## 2. Architecture & Service Layer Separation

To maintain modularity and avoid tight coupling, all backend code must strictly follow the **Layered Clean Architecture**:

```
[HTTP Request from Frontend]
            │
            ▼
┌─────────────────────────┐
│     FastAPI Routers     │  <-- Routing, HTTP status codes, request parsing
└───────────┬─────────────┘
            │  (Validates with Pydantic Schemas)
            ▼
┌─────────────────────────┐
│     Service Layer       │  <-- Business logic, orchestrates valuation / rankings
└───────────┬─────────────┘
            │  (Calls domain functions & queries)
            ▼
┌─────────────────────────┐
│    Repository Layer     │  <-- SQLAlchemy ORM / raw SQL queries, data access
└───────────┬─────────────┘
            │
            ▼
┌─────────────────────────┐
│   Database (SQLite/PG)  │  <-- Relational tables, indexes, constraints
└─────────────────────────┘
```

### Rule of Separation
- **Routers** never execute database queries directly; they only call Services.
- **Services** contain business logic (e.g., orchestrating DCF models, checking KMI-30 rules) and interact with Repositories.
- **Repositories** handle data retrieval, filtering, and persistence.
- **Pydantic Schemas** define input/output data contracts; SQLAlchemy models define relational database storage.

---

## 3. Relational Database Schema Design

The primary database is SQLite (configured with WAL mode for high concurrency) with full compatibility for PostgreSQL migration via SQLAlchemy 2.0.

```
┌─────────────────┐       ┌────────────────────────┐       ┌──────────────────────┐
│   companies     │1     *│  financial_statements  │1     *│ financial_line_items │
├─────────────────┤───────├────────────────────────┤───────├──────────────────────┤
│ id (PK)         │       │ id (PK)                │       │ id (PK)              │
│ ticker (UNIQUE) │       │ company_id (FK)        │       │ statement_id (FK)    │
│ name            │       │ fiscal_year            │       │ line_item_code       │
│ sector          │       │ period_type (FY/Q1..Q3)│       │ raw_label            │
│ fiscal_year_end │       │ period_end_date        │       │ amount_pkr           │
└─────────────────┘       │ filing_date            │       │ note_reference       │
        │1                │ source_doc_sha256      │       └──────────────────────┘
        │                 │ is_restated            │
        │                 └────────────────────────┘
        │*
┌───────┴───────────────┐       ┌────────────────────────┐
│  shariah_screenings   │       │   market_data_daily    │
├───────────────────────┤       ├────────────────────────┤
│ id (PK)               │       │ id (PK)                │
│ company_id (FK)       │       │ company_id (FK)        │
│ as_of_date            │       │ trade_date             │
│ is_compliant (BOOL)   │       │ close_pkr              │
│ debt_to_assets        │       │ volume                 │
│ illiquid_to_assets    │       │ market_cap_pkr         │
│ non_compliant_inv     │       └────────────────────────┘
│ non_compliant_inc     │
│ purification_factor   │
└───────────────────────┘
```

### Critical Database Configuration
Always enable Write-Ahead Logging (WAL) and foreign key enforcement on SQLite:
```python
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine

engine = create_engine("sqlite:///./data/psx_kmi30.db", connect_args={"check_same_thread": False})

@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()
```

---

## 4. Strict Pydantic Data Contracts

All data moving across system boundaries must be validated through strict Pydantic v2 schemas:

```python
from datetime import date, datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field, field_validator

class FinancialLineItemSchema(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True)

    line_item_code: str = Field(..., pattern=r"^[a-z0-9_]+$")
    raw_label: str
    amount_pkr: float
    note_reference: Optional[str] = None

class FinancialStatementSchema(BaseModel):
    model_config = ConfigDict(strict=True)

    ticker: str = Field(..., max_length=10)
    fiscal_year: int = Field(..., ge=2000, le=2100)
    period_type: str = Field(..., pattern=r"^(FY|Q1|Q2|Q3|TTM)$")
    period_end_date: date
    filing_date: date
    source_doc_sha256: str = Field(..., min_length=64, max_length=64)
    line_items: List[FinancialLineItemSchema]

    @field_validator("filing_date")
    @classmethod
    def validate_filing_after_period(cls, filing_date: date, info) -> date:
        if "period_end_date" in info.data and filing_date < info.data["period_end_date"]:
            raise ValueError("filing_date cannot be earlier than period_end_date (lookahead violation)")
        return filing_date
```

---

## 5. Idempotent Pipeline Ingestion Standard

Data ingestion scripts must be fully idempotent. Re-running the pipeline multiple times must produce the exact same database state without duplicate rows:

```python
from sqlalchemy.orm import Session

def upsert_financial_statement(session: Session, statement_data: FinancialStatementSchema) -> int:
    """
    Idempotently inserts or updates a financial statement based on (ticker, fiscal_year, period_type).
    """
    company = session.query(Company).filter_by(ticker=statement_data.ticker).one()
    
    stmt = session.query(FinancialStatement).filter_by(
        company_id=company.id,
        fiscal_year=statement_data.fiscal_year,
        period_type=statement_data.period_type
    ).first()

    if not stmt:
        stmt = FinancialStatement(
            company_id=company.id,
            fiscal_year=statement_data.fiscal_year,
            period_type=statement_data.period_type
        )
        session.add(stmt)

    stmt.period_end_date = statement_data.period_end_date
    stmt.filing_date = statement_data.filing_date
    stmt.source_doc_sha256 = statement_data.source_doc_sha256
    
    # Refresh child line items cleanly
    session.query(FinancialLineItem).filter_by(statement_id=stmt.id).delete()
    for item in statement_data.line_items:
        stmt.line_items.append(
            FinancialLineItem(
                line_item_code=item.line_item_code,
                raw_label=item.raw_label,
                amount_pkr=item.amount_pkr,
                note_reference=item.note_reference
            )
        )
    session.commit()
    return stmt.id
```

---

## 6. Performance Caching & Logging Protocols

1. **Deterministic Cache Keys**: Cache heavy computations (e.g., sector distribution percentiles, multi-stage DCF simulations) using structured hash keys:
   ```python
   def get_valuation_cache_key(ticker: str, model_type: str, wacc: float, terminal_g: float) -> str:
       return f"val:{ticker}:{model_type}:{round(wacc, 4)}:{round(terminal_g, 4)}"
   ```
2. **Structured Logging**: Use `structlog` or `loguru` to emit machine-readable JSON logs for every pipeline execution:
   ```python
   import structlog

   logger = structlog.get_logger()
   logger.info(
       "financial_statement_ingested",
       ticker=statement_data.ticker,
       fiscal_year=statement_data.fiscal_year,
       items_count=len(statement_data.line_items),
       source_sha256=statement_data.source_doc_sha256
   )
   ```

---

## 7. Validation Checklist

Before marking backend engineering tasks as complete:
- [ ] Database schema changes are version-controlled via Alembic migrations.
- [ ] SQLite has WAL mode and foreign key constraints enabled.
- [ ] Pydantic models validate all incoming payloads and outgoing API responses with strict typing.
- [ ] Lookahead bias prevention is enforced in data models (`filing_date >= period_end_date`).
- [ ] Pipeline loading functions are completely idempotent (no duplicate rows on replay).
- [ ] Zero reliance on Devin legacy code, third-party unvetted packages, or external file dependencies.
- [ ] Endpoints adhere to RESTful conventions and return standardized JSON error envelopes.

