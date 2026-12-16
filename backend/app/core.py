"""Consolidated core configuration, SQLAlchemy session/init, and ORM models for PSX KMI-30."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    create_engine,
    event,
    inspect,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker
from sqlalchemy.pool import NullPool

# Single centralized project-root resolution (C:\FYP2)
ROOT_DIR = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Application Configuration
# ---------------------------------------------------------------------------

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ENVIRONMENT: str = os.environ.get("VERCEL_ENV") or ("production" if os.environ.get("VERCEL") else "development")
    DEBUG: bool = False if (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV") in ("production", "preview")) else True
    APP_NAME: str = "PSX KMI-30 Fundamental Intelligence Platform"
    API_V1_STR: str = "/api/v1"

    # Database (SQLite default for local dev/tests; PostgreSQL required in production unless break-glass enabled)
    DATABASE_URL: str = "sqlite:///./data/psx_kmi30.db"
    DATABASE_URL_POOLED: Optional[str] = None
    DATABASE_URL_DIRECT: Optional[str] = None
    ALLOW_LEGACY_SQLITE_PRODUCTION: bool = False

    # Explicit, controlled CORS origin allowlist (no wildcard or broad *.vercel.app regex).
    # Covers local dev, canonical Production SPA, deliberate legacy Production alias,
    # and configured Staging Preview SPA. Extra explicit origins may be supplied via
    # comma-separated CORS_ALLOWED_ORIGINS environment variable.
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://psx-kmi30.vercel.app",
        "https://undervalued-stock-prediction.vercel.app",
        "https://psx-kmi30-1esit4xyv-ranaayaanazam2005-1245.vercel.app",
    ]
    CORS_ALLOWED_ORIGINS: Optional[str] = None
    BACKEND_CORS_ORIGIN_REGEX: Optional[str] = None

    # Serverless-safe sliding-window API rate limits (per client IP per 60s window)
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_GET_PER_MINUTE: int = 120
    RATE_LIMIT_POST_PER_MINUTE: int = 30

    # Paths
    DATA_RAW_DIR: str = "./data/raw"
    DATA_INBOX_DIR: str = "./data/inbox"
    DATA_EXTRACTED_DIR: str = "./data/extracted"
    DATA_PROCESSED_DIR: str = "./data/processed"
    DATA_MANIFESTS_DIR: str = "./data/manifests"
    DATA_GOLDEN_SET_DIR: str = "./data/golden_set"
    LOGS_DIR: str = "./logs"

    # Macro Defaults (SBP Dec 2026: Policy Rate 12.00%, 10Y PIB Cut-Off Yield 12.85%)
    SBP_RISK_FREE_RATE: float = 0.1285
    SBP_POLICY_RATE: float = 0.1200
    SBP_MTB_12M_YIELD: float = 0.1264
    EQUITY_RISK_PREMIUM: float = 0.0650
    COUNTRY_RISK_PREMIUM: float = 0.0400
    DEFAULT_TERMINAL_GROWTH: float = 0.0250
    MAX_TERMINAL_GROWTH: float = 0.0350
    MIN_MARGIN_OF_SAFETY: float = 0.2500


settings = Settings()


def get_allowed_cors_origins() -> List[str]:
    """
    Build explicit, deduplicated CORS origin allowlist without regex wildcards.
    Merges static defaults with optional comma-separated CORS_ALLOWED_ORIGINS env var,
    rejecting wildcards ('*') and non-HTTP(S) schemes.
    """
    origins: List[str] = []
    seen: set[str] = set()
    raw_items: List[str] = list(settings.BACKEND_CORS_ORIGINS)
    extra_env = (os.environ.get("CORS_ALLOWED_ORIGINS") or settings.CORS_ALLOWED_ORIGINS or "").strip()
    if extra_env:
        raw_items.extend(extra_env.split(","))

    for item in raw_items:
        candidate = item.strip().rstrip("/")
        if not candidate or "*" in candidate:
            continue
        sp = urlsplit(candidate)
        if sp.scheme not in ("http", "https") or not sp.netloc or sp.path not in ("", "/"):
            continue
        if sp.scheme == "http" and (sp.hostname or "").lower() not in ("localhost", "127.0.0.1"):
            continue
        norm = f"{sp.scheme}://{sp.netloc}"
        if norm not in seen:
            seen.add(norm)
            origins.append(norm)
    return origins


def get_cors_origin_regex() -> Optional[str]:
    """
    Production strictly uses explicit allowlist only (returns None).
    In Vercel Preview (`ENVIRONMENT=preview`) ONLY, allows own-team Preview SPA deployments
    strictly scoped to team slug `ranaayaanazam2005-1245` and exact 9-char deployment hash
    (blocks all third-party Vercel apps such as `psx-kmi30-evil.vercel.app`).
    """
    if (os.environ.get("VERCEL_ENV") or settings.ENVIRONMENT or "").strip().lower() == "preview":
        return r"^https://psx-kmi30-[a-z0-9]{9}-ranaayaanazam2005-1245\.vercel\.app$"
    return None


# ---------------------------------------------------------------------------
# Database Engine, Dual SQLite/PostgreSQL Compatibility & Serverless Pooling
# ---------------------------------------------------------------------------

def is_postgres_url(url: str) -> bool:
    u = (url or "").strip().lower()
    return u.startswith(("postgres://", "postgresql://", "postgresql+"))


def is_pooled_postgres_url(url: str) -> bool:
    u = (url or "").strip().lower()
    return (
        "-pooler." in u
        or "pooler.supabase.com" in u
        or "pooled.db.prisma.io" in u
        or ":6543/" in u
        or "pgbouncer=true" in u
    )


def mask_database_url(url: str) -> str:
    """Return a strictly redacted database URL (never exposes hostname, username, password, port, or query params)."""
    raw = (url or "").strip()
    if not raw:
        return "unconfigured"
    if raw.startswith("sqlite"):
        return "sqlite:///***"
    try:
        sp = urlsplit(raw)
        host = (sp.hostname or "").lower()
        if host in ("localhost", "127.0.0.1", "::1"):
            return f"{sp.scheme}://***@localhost"
        return f"{sp.scheme}://***@<redacted>"
    except Exception:
        return raw.split("://")[0] + "://***"


def normalize_database_url(raw_url: str, *, enforce_tls: bool = True) -> str:
    """
    Normalize standard Neon/Supabase/Vercel/Render PostgreSQL URLs to SQLAlchemy psycopg v3 format
    (`postgresql+psycopg://...`) and enforce TLS (`sslmode=require`) on remote hosts.
    """
    url = (raw_url or "").strip()
    if not url:
        return url
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    elif url.startswith("postgresql+psycopg2://"):
        url = "postgresql+psycopg://" + url[len("postgresql+psycopg2://"):]

    if is_postgres_url(url) and enforce_tls:
        sp = urlsplit(url)
        host = (sp.hostname or "").lower()
        is_local = host in ("localhost", "127.0.0.1", "::1", "")
        q = dict(parse_qsl(sp.query, keep_blank_values=True))
        if not is_local and "sslmode" not in {k.lower() for k in q}:
            q["sslmode"] = "require"
            url = urlunsplit((sp.scheme, sp.netloc, sp.path, urlencode(q), sp.fragment))
    return url


def get_direct_database_url() -> str:
    """Resolve direct (non-pooled) database URL for Alembic migrations and bulk worker loads."""
    for env_key in ("DATABASE_URL_DIRECT", "DATABASE_URL_UNPOOLED", "POSTGRES_URL_NON_POOLING", "POSTGRES_URL", "DATABASE_URL"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            return normalize_database_url(val)
    if settings.DATABASE_URL_DIRECT:
        return normalize_database_url(settings.DATABASE_URL_DIRECT)
    return normalize_database_url(settings.DATABASE_URL)


def resolve_runtime_database_config() -> Tuple[str, str, str, Optional[str]]:
    """
    Resolve runtime DB URL, backend type ('postgresql'|'sqlite'|'unconfigured'),
    pool mode, and any production misconfiguration reason.

    Strictly prevents accidental silent fallback to bundled SQLite in production
    unless ALLOW_LEGACY_SQLITE_PRODUCTION=1 is explicitly opted in for break-glass rollback.
    """
    is_prod_runtime = bool(os.environ.get("VERCEL")) or settings.ENVIRONMENT.lower() in ("production", "preview", "staging")
    allow_legacy_sqlite = (
        settings.ALLOW_LEGACY_SQLITE_PRODUCTION
        or os.environ.get("ALLOW_LEGACY_SQLITE_PRODUCTION", "").strip().lower() in ("1", "true", "yes")
    )

    candidate = ""
    source_is_pooled = False
    for env_key in ("DATABASE_URL_POOLED", "POSTGRES_URL", "DATABASE_URL"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            candidate = val
            source_is_pooled = (env_key == "DATABASE_URL_POOLED") or is_pooled_postgres_url(val)
            break
    if not candidate:
        candidate = (settings.DATABASE_URL_POOLED or settings.DATABASE_URL or "").strip()
        source_is_pooled = bool(settings.DATABASE_URL_POOLED) or is_pooled_postgres_url(candidate)

    if is_postgres_url(candidate):
        norm_url = normalize_database_url(candidate)
        if os.environ.get("VERCEL") or source_is_pooled:
            return norm_url, "postgresql", "nullpool_serverless", None
        return norm_url, "postgresql", "queuepool", None

    # SQLite path
    if is_prod_runtime and not allow_legacy_sqlite:
        return (
            "sqlite:///:memory:",
            "unconfigured",
            "disabled",
            "Production PostgreSQL DATABASE_URL is not configured; silent fallback to bundled SQLite is disabled.",
        )

    db_url = candidate or "sqlite:///./data/psx_kmi30.db"
    if db_url.startswith("sqlite:///./"):
        rel_path = db_url.replace("sqlite:///./", "", 1)
        src_db = ROOT_DIR / rel_path
        if os.environ.get("VERCEL"):
            tmp_dir = Path("/tmp") if Path("/tmp").exists() else Path(tempfile.gettempdir())
            tmp_db = tmp_dir / src_db.name
            needs_copy = (
                not tmp_db.exists()
                or (src_db.exists() and (tmp_db.stat().st_size != src_db.stat().st_size or int(tmp_db.stat().st_mtime) != int(src_db.stat().st_mtime)))
            )
            if src_db.exists() and needs_copy:
                for sidecar in (Path(f"{tmp_db}-wal"), Path(f"{tmp_db}-shm")):
                    if sidecar.exists():
                        try:
                            sidecar.unlink()
                        except OSError:
                            pass
                shutil.copy2(src_db, tmp_db)
            db_url = f"sqlite:///{tmp_db.as_posix()}"
        else:
            db_url = f"sqlite:///{src_db.as_posix()}"
    return db_url, "sqlite", "sqlite_wal", None


def build_sqlalchemy_engine(db_url: str, backend_kind: str, pool_mode: str) -> Engine:
    if backend_kind == "postgresql":
        connect_args: Dict[str, Any] = {"connect_timeout": 10}
        if pool_mode == "nullpool_serverless" or is_pooled_postgres_url(db_url):
            # Required for Neon PgBouncer / Supabase Supavisor transaction pooling with psycopg v3
            connect_args["prepare_threshold"] = None
            return create_engine(
                db_url,
                connect_args=connect_args,
                poolclass=NullPool,
                pool_pre_ping=True,
            )
        return create_engine(
            db_url,
            connect_args=connect_args,
            pool_size=3,
            max_overflow=5,
            pool_pre_ping=True,
            pool_recycle=300,
        )

    return create_engine(db_url, connect_args={"check_same_thread": False})


_db_url, DB_BACKEND, DB_POOL_MODE, DB_MISCONFIGURED_REASON = resolve_runtime_database_config()
engine = build_sqlalchemy_engine(_db_url, DB_BACKEND, DB_POOL_MODE)


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    # Apply SQLite pragmas strictly to SQLite connections (dialect-safe for PostgreSQL)
    mod_name = type(dbapi_connection).__module__.lower()
    if "sqlite" not in mod_name:
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
    except Exception:
        pass
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA synchronous=NORMAL")
    except Exception:
        pass
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    if DB_MISCONFIGURED_REASON:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "DATABASE_UNCONFIGURED",
                "message": DB_MISCONFIGURED_REASON,
                "db_backend": DB_BACKEND,
            },
        )
    db = SessionLocal()
    try:
        yield db
    except SQLAlchemyError:
        try:
            db.rollback()
        except Exception:
            pass
        raise HTTPException(
            status_code=503,
            detail={
                "error": "DATABASE_UNAVAILABLE",
                "message": "Database connection or query failed. Check /api/v1/health.",
                "db_backend": DB_BACKEND,
            },
        )
    finally:
        db.close()


OFFICIAL_PSX_SECTORS = [
    {"code": "CEMENT", "name": "Cement", "description": "Cement manufacturers and building materials"},
    {"code": "FERTILIZER", "name": "Fertilizer", "description": "Chemical fertilizers and agronomic inputs"},
    {"code": "E_AND_P", "name": "Oil & Gas Exploration Companies", "description": "Upstream hydrocarbon exploration and extraction"},
    {"code": "OMC", "name": "Oil & Gas Marketing Companies", "description": "Downstream petroleum marketing and distribution"},
    {"code": "REFINERY", "name": "Refinery", "description": "Crude oil refining and secondary processing"},
    {"code": "POWER", "name": "Power Generation & Distribution", "description": "Independent power producers and electric utilities"},
    {"code": "COMMERCIAL_BANKS", "name": "Commercial Banks", "description": "Islamic and conventional banking institutions"},
    {"code": "TECH_AND_COMM", "name": "Technology & Communication", "description": "IT services, software export, and telecom"},
    {"code": "PHARMA", "name": "Pharmaceuticals", "description": "Formulations, active pharmaceutical ingredients, and healthcare"},
    {"code": "AUTOMOBILE_ASSEMBLER", "name": "Automobile Assembler", "description": "Passenger car, commercial vehicle, and 3-wheeler assemblers"},
    {"code": "AUTOMOBILE_PARTS", "name": "Automobile Parts & Accessories", "description": "Auto parts and precision engineering components"},
    {"code": "TEXTILE_COMPOSITE", "name": "Textile Composite", "description": "Integrated spinning, weaving, and garment manufacturers"},
    {"code": "FOOD_AND_P_CARE", "name": "Food & Personal Care Products", "description": "FMCG, dairy, confectionery, and personal hygiene"},
    {"code": "ENGINEERING", "name": "Engineering", "description": "Heavy electrical equipment, steel, and appliances"},
    {"code": "MISCELLANEOUS", "name": "Miscellaneous", "description": "Diversified conglomerates and consumer packaging"},
]


def ensure_phase7_schema(target_engine: Optional[Engine] = None) -> None:
    """
    Dialect-safe idempotent schema synchronization for both SQLite and PostgreSQL.
    Creates any missing ORM tables (statement_audit_log, pipeline_artifacts, pipeline_runs, pipeline_locks),
    ensures Phase 7/8/11 columns exist, backfills publication_date, and enforces composite indexes.
    """
    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    dialect = eng.dialect.name.lower()

    with eng.begin() as conn:
        insp = inspect(conn)
        tables = set(insp.get_table_names())
        if "financial_statements" in tables:
            cols = {c["name"] for c in insp.get_columns("financial_statements")}
            if "is_cumulative_ytd" not in cols:
                col_def = "BOOLEAN NOT NULL DEFAULT FALSE" if dialect == "postgresql" else "INTEGER NOT NULL DEFAULT 0"
                conn.exec_driver_sql(f"ALTER TABLE financial_statements ADD COLUMN is_cumulative_ytd {col_def}")
            if "publication_date" not in cols:
                conn.exec_driver_sql("ALTER TABLE financial_statements ADD COLUMN publication_date DATE")
            conn.exec_driver_sql(
                "UPDATE financial_statements SET publication_date = filing_date WHERE publication_date IS NULL"
            )

        if "financial_line_items" in tables:
            li_cols = {c["name"] for c in insp.get_columns("financial_line_items")}
            if "value_origin" not in li_cols:
                conn.exec_driver_sql(
                    "ALTER TABLE financial_line_items ADD COLUMN value_origin VARCHAR(30) NOT NULL DEFAULT 'REPORTED'"
                )

        # Dialect-safe performance & integrity indexes
        for ddl in (
            "CREATE INDEX IF NOT EXISTS ix_fli_statement_id ON financial_line_items (statement_id)",
            "CREATE INDEX IF NOT EXISTS ix_fli_stmt_concept ON financial_line_items (statement_id, concept_code)",
            "CREATE INDEX IF NOT EXISTS ix_fs_comp_fy_pt_bas_st ON financial_statements (company_id, fiscal_year, period_type, basis, statement_type)",
            "CREATE INDEX IF NOT EXISTS ix_fs_status ON financial_statements (validation_status)",
            "CREATE INDEX IF NOT EXISTS ix_sal_ticker_fy ON statement_audit_log (ticker, fiscal_year, period_type, basis, statement_type)",
            "CREATE INDEX IF NOT EXISTS ix_mo_comp_date ON market_observations (company_id, observation_date)",
            "CREATE INDEX IF NOT EXISTS ix_vr_comp_scen_model ON valuation_runs (company_id, scenario, model_type)",
        ):
            conn.exec_driver_sql(ddl)


def init_db(target_engine: Optional[Engine] = None) -> None:
    """Create all tables across SQLite or PostgreSQL and seed official PSX sectors."""
    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    ensure_phase7_schema(eng)
    sess_factory = sessionmaker(autocommit=False, autoflush=False, bind=eng) if target_engine else SessionLocal
    db = sess_factory()
    try:
        for sec_data in OFFICIAL_PSX_SECTORS:
            if not db.query(Sector).filter_by(code=sec_data["code"]).first():
                db.add(Sector(**sec_data))
        db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Consolidated SQLAlchemy ORM Models (14 Tables)
# ---------------------------------------------------------------------------

class Sector(Base):
    __tablename__ = "sectors"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(50), unique=True, index=True, nullable=False)
    name = Column(String(100), nullable=False)
    description = Column(String(255), nullable=True)

    companies = relationship("Company", back_populates="sector_rel")


class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(20), unique=True, index=True, nullable=False)
    name = Column(String(150), nullable=False)
    sector_id = Column(Integer, ForeignKey("sectors.id"), nullable=False)
    sector_name = Column(String(100), nullable=False)
    fiscal_year_end_month = Column(Integer, default=6)  # 6 = June, 12 = December, 3 = March
    shares_outstanding = Column(Float, nullable=True)  # Exact shares
    free_float_shares = Column(Float, nullable=True)
    free_float_pct = Column(Float, nullable=True)
    face_value_pkr = Column(Float, default=10.0)
    latest_price_pkr = Column(Float, nullable=True)
    latest_price_date = Column(Date, nullable=True)
    market_cap_pkr = Column(Float, nullable=True)
    psx_pe_ttm = Column(Float, nullable=True)
    is_active_kmi30 = Column(Boolean, default=True)

    sector_rel = relationship("Sector", back_populates="companies")
    index_memberships = relationship("IndexMembership", back_populates="company", cascade="all, delete-orphan")
    financial_statements = relationship("FinancialStatement", back_populates="company", cascade="all, delete-orphan")
    fundamental_metrics = relationship("FundamentalMetric", back_populates="company", cascade="all, delete-orphan")
    shariah_screenings = relationship("ShariahScreening", back_populates="company", cascade="all, delete-orphan")
    market_observations = relationship("MarketObservation", back_populates="company", cascade="all, delete-orphan")
    corporate_actions = relationship("CorporateAction", back_populates="company", cascade="all, delete-orphan")
    valuation_runs = relationship("ValuationRun", back_populates="company", cascade="all, delete-orphan")
    factor_scores = relationship("FactorScore", back_populates="company", cascade="all, delete-orphan")


class IndexMembership(Base):
    __tablename__ = "index_memberships"

    id = Column(Integer, primary_key=True, index=True)
    index_name = Column(String(50), default="KMI-30", index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    effective_date = Column(Date, nullable=False)
    announcement_date = Column(Date, nullable=True)
    source_url = Column(String(255), nullable=True)
    source_sha256 = Column(String(64), nullable=True)
    index_weight_pct = Column(Float, nullable=True)
    index_points = Column(Float, nullable=True)
    free_float_mcap_pkr = Column(Float, nullable=True)
    is_current = Column(Boolean, default=True)

    company = relationship("Company", back_populates="index_memberships")


class FinancialStatement(Base):
    __tablename__ = "financial_statements"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    fiscal_year = Column(Integer, index=True, nullable=False)
    period_type = Column(String(10), default="FY", nullable=False)  # FY, ANNUAL, Q1, H1, 9M, Q4
    is_cumulative_ytd = Column(Boolean, default=False, nullable=False)
    period_end_date = Column(Date, nullable=False)
    filing_date = Column(Date, nullable=False)  # Anti-lookahead gate: filing_date >= period_end_date
    publication_date = Column(Date, nullable=True)  # Point-in-time public release date
    statement_type = Column(String(10), nullable=False)  # BS, PL, CF
    basis = Column(String(20), default="CONSOLIDATED", nullable=False)  # CONSOLIDATED, UNCONSOLIDATED
    currency = Column(String(10), default="PKR")
    reporting_scale = Column(Float, default=1000.0)  # 1000 = PKR '000, 1000000 = PKR '000,000
    source_doc_sha256 = Column(String(64), nullable=False)
    source_file_name = Column(String(255), nullable=False)
    source_fiscal_year = Column(Integer, nullable=True)
    reported_unit = Column(String(40), nullable=True)  # PKR, PKR_THOUSANDS, PKR_MILLIONS
    extraction_method = Column(String(50), default="PYMUPDF_TEXT", nullable=False)
    confidence_score = Column(Float, default=1.0, nullable=False)
    validation_status = Column(String(30), default="REVIEW_REQUIRED", nullable=False)  # VERIFIED, REVIEW_REQUIRED, REJECTED
    manual_verification_status = Column(String(30), default="UNREVIEWED", nullable=False)  # UNREVIEWED, APPROVED, REJECTED
    validation_notes = Column(Text, nullable=True)
    audit_notes = Column(Text, nullable=True)
    is_restated = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    company = relationship("Company", back_populates="financial_statements")
    line_items = relationship("FinancialLineItem", back_populates="statement", cascade="all, delete-orphan")


class FinancialLineItem(Base):
    __tablename__ = "financial_line_items"

    id = Column(Integer, primary_key=True, index=True)
    statement_id = Column(Integer, ForeignKey("financial_statements.id"), nullable=False)
    concept_code = Column(String(100), index=True, nullable=False)
    raw_label = Column(String(255), nullable=False)
    raw_value_text = Column(String(100), nullable=True)
    reported_value = Column(Float, nullable=False)
    proposed_value = Column(Float, nullable=True)
    correction_reason = Column(Text, nullable=True)
    verification_evidence = Column(Text, nullable=True)
    normalized_value_pkr = Column(Float, nullable=False)  # In absolute PKR
    page_number = Column(Integer, nullable=True)
    note_ref = Column(String(50), nullable=True)
    is_comparative = Column(Boolean, default=False, nullable=False)
    verification_status = Column(String(30), default="EXTRACTED", nullable=False)
    value_origin = Column(String(30), default="REPORTED", nullable=False)  # REPORTED, DERIVED, REPAIRED, UNVERIFIED
    bbox_json = Column(String(255), nullable=True)

    statement = relationship("FinancialStatement", back_populates="line_items")


class FundamentalMetric(Base):
    __tablename__ = "fundamental_metrics"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    fiscal_year = Column(Integer, nullable=False, index=True)
    basis = Column(String(20), default="CONSOLIDATED", nullable=False)
    category = Column(String(50), nullable=False, index=True)  # PROFITABILITY, LIQUIDITY, LEVERAGE, EFFICIENCY, GROWTH, CASH_FLOW, DIVIDEND, FORENSIC
    metric_code = Column(String(100), nullable=False, index=True)
    metric_name = Column(String(150), nullable=False)
    value = Column(Float, nullable=True)
    unit = Column(String(30), nullable=False)
    formula = Column(String(255), nullable=False)
    inputs_json = Column(Text, nullable=True)
    is_applicable = Column(Boolean, default=True, nullable=False)
    status_reason = Column(String(255), nullable=True)
    source_provenance_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    company = relationship("Company", back_populates="fundamental_metrics")


class ShariahScreening(Base):
    __tablename__ = "shariah_screenings"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False)
    as_of_date = Column(Date, nullable=False, index=True)
    fiscal_year = Column(Integer, nullable=False)

    is_compliant = Column(Boolean, nullable=False, default=False)
    core_business_compliant = Column(Boolean, nullable=False, default=True)

    interest_bearing_debt_pkr = Column(Float, nullable=False)
    total_assets_pkr = Column(Float, nullable=False)
    debt_to_assets = Column(Float, nullable=False)
    debt_screen_passed = Column(Boolean, nullable=False)

    non_compliant_investments_pkr = Column(Float, nullable=False)
    non_compliant_investments_ratio = Column(Float, nullable=False)
    investments_screen_passed = Column(Boolean, nullable=False)

    non_compliant_income_pkr = Column(Float, nullable=False)
    gross_revenue_pkr = Column(Float, nullable=False)
    non_compliant_income_ratio = Column(Float, nullable=False)
    income_screen_passed = Column(Boolean, nullable=False)

    illiquid_assets_pkr = Column(Float, nullable=False)
    illiquid_to_assets_ratio = Column(Float, nullable=False)
    illiquid_screen_passed = Column(Boolean, nullable=False)

    net_liquid_assets_per_share = Column(Float, nullable=True)
    market_price = Column(Float, nullable=True)
    price_to_nlaps_passed = Column(Boolean, default=True)

    purification_factor = Column(Float, default=0.0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    company = relationship("Company", back_populates="shariah_screenings")


class MarketObservation(Base):
    __tablename__ = "market_observations"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    observation_date = Column(Date, index=True, nullable=False)
    close_price_pkr = Column(Float, nullable=False)
    adjusted_close_pkr = Column(Float, nullable=True)
    open_price_pkr = Column(Float, nullable=True)
    high_price_pkr = Column(Float, nullable=True)
    low_price_pkr = Column(Float, nullable=True)
    volume = Column(Float, nullable=True)
    shares_outstanding = Column(Float, nullable=False)
    market_cap_pkr = Column(Float, nullable=False)
    source = Column(String(100), default="PSX Official Daily Quotations")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    company = relationship("Company", back_populates="market_observations")


class CorporateAction(Base):
    __tablename__ = "corporate_actions"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    action_type = Column(String(50), nullable=False)
    ex_date = Column(Date, nullable=False, index=True)
    record_date = Column(Date, nullable=True)
    dividend_rate_pkr = Column(Float, nullable=True)
    bonus_percentage = Column(Float, nullable=True)
    split_ratio = Column(Float, nullable=True)
    announcement_date = Column(Date, nullable=True)
    source = Column(String(255), default="yfinance/.KA")

    company = relationship("Company", back_populates="corporate_actions")


class ValuationRun(Base):
    __tablename__ = "valuation_runs"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    run_date = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    model_type = Column(String(50), nullable=False)
    scenario = Column(String(20), default="BASE")
    methodology_version = Column(String(30), default="v1.0.0", nullable=False)
    is_applicable = Column(Boolean, default=True, nullable=False)
    data_quality_score = Column(Float, nullable=True)

    intrinsic_value_pkr = Column(Float, nullable=False)
    current_price_pkr = Column(Float, nullable=False)
    implied_upside = Column(Float, nullable=False)
    margin_of_safety = Column(Float, nullable=False)
    classification = Column(String(50), nullable=False)

    wacc = Column(Float, nullable=True)
    cost_of_equity = Column(Float, nullable=True)
    terminal_growth_rate = Column(Float, nullable=True)
    exit_multiple = Column(Float, nullable=True)
    circular_debt_haircut = Column(Float, default=0.0)

    parameters_json = Column(Text, nullable=True)
    sensitivity_json = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)

    company = relationship("Company", back_populates="valuation_runs")


class FactorScore(Base):
    __tablename__ = "factor_scores"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    as_of_date = Column(Date, nullable=False, index=True)
    methodology_version = Column(String(30), default="v1.0.0", nullable=False)

    value_score = Column(Float, nullable=False)
    quality_score = Column(Float, nullable=False)
    momentum_score = Column(Float, nullable=False)
    low_volatility_score = Column(Float, nullable=False)
    growth_score = Column(Float, nullable=True)
    balance_sheet_score = Column(Float, nullable=True)
    cash_flow_score = Column(Float, nullable=True)
    dividend_score = Column(Float, nullable=True)
    data_completeness_score = Column(Float, nullable=True)

    composite_score = Column(Float, nullable=False)
    kmi30_rank = Column(Integer, nullable=False)
    sector_rank = Column(Integer, nullable=False)

    beneish_m_score = Column(Float, nullable=True)
    altman_z_prime = Column(Float, nullable=True)
    sloan_accrual_ratio = Column(Float, nullable=True)
    piotroski_f_score = Column(Integer, nullable=True)

    components_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    company = relationship("Company", back_populates="factor_scores")


class MLExperimentRun(Base):
    __tablename__ = "ml_experiment_runs"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(String(64), nullable=False, unique=True, index=True)
    model_name = Column(String(100), nullable=False)
    target_name = Column(String(100), nullable=False)
    validation_scheme = Column(String(100), nullable=False)
    embargo_days = Column(Integer, default=45, nullable=False)
    n_samples = Column(Integer, nullable=False)
    n_folds = Column(Integer, nullable=False)
    mean_spearman_ic = Column(Float, nullable=True)
    ic_ir = Column(Float, nullable=True)
    oos_rmse = Column(Float, nullable=True)
    oos_sharpe_net = Column(Float, nullable=True)
    beats_baseline = Column(Boolean, default=False, nullable=False)
    null_result = Column(Boolean, default=True, nullable=False)
    fold_metrics_json = Column(Text, nullable=True)
    baselines_json = Column(Text, nullable=True)
    feature_importance_json = Column(Text, nullable=True)
    predictions_json = Column(Text, nullable=True)
    limitations_summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class DataQualityIssue(Base):
    __tablename__ = "data_quality_issues"

    id = Column(Integer, primary_key=True, index=True)
    entity_type = Column(String(50), nullable=False)
    entity_id = Column(String(255), nullable=False)
    issue_type = Column(String(100), nullable=False)
    severity = Column(String(20), default="WARNING")
    description = Column(Text, nullable=False)
    source_reference = Column(String(255), nullable=True)
    is_resolved = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class IngestionLog(Base):
    __tablename__ = "ingestion_logs"

    id = Column(Integer, primary_key=True, index=True)
    source_file_name = Column(String(255), nullable=False)
    source_sha256 = Column(String(64), nullable=False, index=True)
    stage = Column(String(50), nullable=False)
    status = Column(String(60), nullable=False)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class StatementAuditLog(Base):
    """Immutable audit trail for restatements and any modification/demotion of VERIFIED statements."""
    __tablename__ = "statement_audit_log"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    ticker = Column(String(20), nullable=False, index=True)
    fiscal_year = Column(Integer, nullable=False)
    period_type = Column(String(10), nullable=False)
    basis = Column(String(20), nullable=False)
    statement_type = Column(String(10), nullable=False)
    action = Column(String(80), nullable=False)
    previous_statement_id = Column(Integer, nullable=True)
    new_statement_id = Column(Integer, nullable=True)
    previous_status = Column(String(30), nullable=True)
    new_status = Column(String(30), nullable=True)
    previous_source_file = Column(String(255), nullable=True)
    new_source_file = Column(String(255), nullable=True)
    previous_scale = Column(Float, nullable=True)
    new_scale = Column(Float, nullable=True)
    reason = Column(Text, nullable=False)
    changed_items_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class PipelineArtifact(Base):
    """DB-backed versioned JSON artifacts (eliminates stale static data/processed/*.json in production)."""
    __tablename__ = "pipeline_artifacts"

    id = Column(Integer, primary_key=True, index=True)
    artifact_key = Column(String(100), unique=True, nullable=False, index=True)
    schema_version = Column(String(30), default="1.0.0", nullable=False)
    payload_json = Column(Text, nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    source_run_id = Column(String(64), nullable=True, index=True)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)


class PipelineRun(Base):
    """Durable execution ledger for scheduled cloud/local PSX sync and analytics refresh runs."""
    __tablename__ = "pipeline_runs"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(String(64), unique=True, nullable=False, index=True)
    job_name = Column(String(80), nullable=False, index=True)
    trigger_source = Column(String(50), default="manual", nullable=False)
    status = Column(String(30), nullable=False, index=True)  # RUNNING, SUCCESS, PARTIAL_FAILURE, FAILED, INTERRUPTED
    started_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    finished_at = Column(DateTime, nullable=True)
    tickers_targeted = Column(Integer, default=0, nullable=False)
    tickers_succeeded = Column(Integer, default=0, nullable=False)
    tickers_failed = Column(Integer, default=0, nullable=False)
    new_prices_inserted = Column(Integer, default=0, nullable=False)
    duplicates_prevented = Column(Integer, default=0, nullable=False)
    new_filings_pending_count = Column(Integer, default=0, nullable=False)
    alerts_count = Column(Integer, default=0, nullable=False)
    latest_price_date = Column(Date, nullable=True)
    summary_json = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)


class PipelineLock(Base):
    """Distributed lease-based execution lock protecting scheduled pipelines against concurrent overlap."""
    __tablename__ = "pipeline_locks"

    lock_name = Column(String(80), primary_key=True)
    owner_id = Column(String(120), nullable=False)
    acquired_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    heartbeat_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    metadata_json = Column(Text, nullable=True)


# ---------------------------------------------------------------------------
# DB-First Artifact Store & Versioned Cache Invalidation
# ---------------------------------------------------------------------------

_ARTIFACT_CACHE: Dict[Tuple[int, str], Tuple[float, Optional[str], Dict[str, Any]]] = {}
_ARTIFACT_CACHE_TTL_SEC = 30.0


def invalidate_artifact_cache(artifact_key: Optional[str] = None) -> None:
    """Clear in-memory DB artifact cache after pipeline writes or in tests."""
    global _RISK_CACHE, _RISK_CACHE_MTIME
    if artifact_key is None:
        _ARTIFACT_CACHE.clear()
        _RISK_CACHE = None
        _RISK_CACHE_MTIME = None
    else:
        for k in [k for k in _ARTIFACT_CACHE if k[1] == artifact_key]:
            _ARTIFACT_CACHE.pop(k, None)
        if artifact_key == "risk_analytics":
            _RISK_CACHE = None
            _RISK_CACHE_MTIME = None


def upsert_pipeline_artifact(
    db: Session,
    artifact_key: str,
    payload: Dict[str, Any],
    *,
    schema_version: str = "1.0.0",
    source_run_id: Optional[str] = None,
    commit: bool = True,
) -> PipelineArtifact:
    """Persist or atomically update a processed JSON artifact inside the active SQLite/PostgreSQL DB."""
    raw = json.dumps(payload, sort_keys=False)
    sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    row = db.query(PipelineArtifact).filter(PipelineArtifact.artifact_key == artifact_key).first()
    if row is None:
        row = PipelineArtifact(
            artifact_key=artifact_key,
            schema_version=schema_version,
            payload_json=raw,
            payload_sha256=sha,
            source_run_id=source_run_id,
            updated_at=now_utc,
        )
        db.add(row)
    else:
        row.schema_version = schema_version
        row.payload_json = raw
        row.payload_sha256 = sha
        row.source_run_id = source_run_id or row.source_run_id
        row.updated_at = now_utc
    if commit:
        db.commit()
    invalidate_artifact_cache(artifact_key)
    return row


def load_pipeline_artifact(
    db: Optional[Session],
    artifact_key: str,
    *,
    fallback_path: Optional[Path] = None,
    allow_file_fallback: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    """
    Load a processed JSON artifact from `pipeline_artifacts` first (with short TTL cache).
    In PostgreSQL or Vercel production runtimes, `allow_file_fallback` defaults to False so
    stale bundled `data/processed/*.json` files are never silently served over live cloud data.
    """
    if allow_file_fallback is None:
        allow_file_fallback = (DB_BACKEND == "sqlite") and (not os.environ.get("VERCEL"))

    bind_id = id(db.get_bind()) if db is not None else id(engine)
    cache_key = (bind_id, artifact_key)
    now_m = time.monotonic()

    if db is not None:
        try:
            cached = _ARTIFACT_CACHE.get(cache_key)
            # Lightweight freshness check on payload_sha256 when TTL elapsed
            if cached is not None and (now_m - cached[0]) < _ARTIFACT_CACHE_TTL_SEC:
                return cached[2]
            row = db.query(PipelineArtifact).filter(PipelineArtifact.artifact_key == artifact_key).first()
            if row is not None and row.payload_json:
                if cached is not None and cached[1] == row.payload_sha256:
                    _ARTIFACT_CACHE[cache_key] = (now_m, row.payload_sha256, cached[2])
                    return cached[2]
                parsed = json.loads(row.payload_json)
                if isinstance(parsed, dict):
                    _ARTIFACT_CACHE[cache_key] = (now_m, row.payload_sha256, parsed)
                    return parsed
        except Exception:
            pass

    if allow_file_fallback and fallback_path is not None and fallback_path.exists():
        try:
            parsed = json.loads(fallback_path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return None



# ---------------------------------------------------------------------------
# Pydantic Valuation Contracts & Gate Extraction Helpers
# ---------------------------------------------------------------------------

StatementValidationStatus = Literal["VERIFIED", "REVIEW_REQUIRED", "REJECTED"]
ValuationStatus = Literal["VERIFIED", "STALE_PERIOD_FALLBACK", "INSUFFICIENT_VERIFIED_DATA"]
ModelStatus = Literal["VALID", "INVALID", "DISABLED_FOR_SECTOR", "NON_MEANINGFUL_DIVIDEND"]


class CircularDebtDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    dso_days: Optional[float] = None
    dso_benchmark_days: Optional[float] = None
    excess_receivables_pkr: Optional[float] = None
    haircut_rate: Optional[float] = None
    circular_debt_haircut_per_share: float = 0.0
    applied_to_composite: bool = False


class DivergenceDetails(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    high_model: str
    high_value: float
    low_model: str
    low_value: float
    median_value: Optional[float] = None
    spread_ratio: float
    max_min_ratio: float
    category: Optional[str] = None
    explanation: Optional[str] = None


class ModelBreakdownItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    model_name: str
    status: ModelStatus
    raw_value: Optional[float] = None
    adjusted_value: Optional[float] = None
    base_weight: float = 0.0
    normalized_weight: float = 0.0
    exclusion_reason: Optional[str] = None
    circular_debt_haircut_per_share: Optional[float] = None
    upside_pct: Optional[float] = None
    details: Optional[Dict[str, Any]] = None


class ScenarioValuationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    scenario: Literal["BEAR", "BASE", "BULL"]
    is_applicable: bool
    fair_value: Optional[float] = None
    current_price: Optional[float] = None
    upside_pct: Optional[float] = None
    margin_of_safety: Optional[float] = None
    classification: str
    wacc: Optional[float] = None
    cost_of_equity: Optional[float] = None
    terminal_growth_rate: Optional[float] = None
    unadjusted_fair_value: Optional[float] = None
    circular_debt_haircut_per_share: Optional[float] = None


class SensitivityCell(BaseModel):
    wacc: float
    terminal_g: float
    intrinsic_value_pkr: float
    implied_upside: float


class SensitivityMatrix(BaseModel):
    ticker: str
    cells: list[SensitivityCell]
    wacc_range: list[float]
    tg_range: list[float]


class ValuationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ticker: str
    name: Optional[str] = None
    sector_code: Optional[str] = None
    sector_name: Optional[str] = None
    available: bool

    statement_validation_status: StatementValidationStatus
    valuation_status: ValuationStatus

    fiscal_year_used: Optional[int] = None
    latest_filing_fiscal_year: Optional[int] = None
    basis: Optional[str] = None
    base_period: Optional[str] = None
    has_ttm: bool = False

    current_price: Optional[float] = None
    unadjusted_fair_value: Optional[float] = None
    circular_debt_haircut_per_share: Optional[float] = None
    fair_value: Optional[float] = None
    upside_pct: Optional[float] = None
    margin_of_safety: Optional[float] = None

    classification: str = "Insufficient Verified Data"
    valuation_data_warning: Optional[str] = None

    circular_debt_detail: Optional[CircularDebtDetail] = None
    valuation_divergence_warning: bool = False
    divergence_details: Optional[DivergenceDetails] = None

    wacc: Optional[float] = None
    cost_of_equity: Optional[float] = None
    terminal_growth_rate: Optional[float] = None
    data_quality_score: Optional[float] = None
    methodology_version: Optional[str] = None

    models: List[ModelBreakdownItem] = Field(default_factory=list)
    scenarios: Dict[str, ScenarioValuationItem] = Field(default_factory=dict)
    sensitivity: Optional[Dict[str, Any]] = None
    parameters: Optional[Dict[str, Any]] = None
    notes: Optional[str] = None

    # Stage 4 & 5 Trade-Readiness & Independent Valuation Diagnostics
    epv_model: Optional[Dict[str, Any]] = None
    reverse_dcf_implied_growth: Optional[float] = None
    monte_carlo: Optional[Dict[str, Any]] = None
    beta_bottom_up: Optional[float] = None
    valuation_confidence: Optional[str] = None
    macro_provenance: Optional[Dict[str, Any]] = None
    trade_readiness: Optional[Dict[str, Any]] = None


_RULES_CACHE: Optional[Dict[str, Any]] = None
_RISK_CACHE: Optional[Dict[str, Any]] = None


def _load_market_rules() -> Dict[str, Any]:
    global _RULES_CACHE
    if _RULES_CACHE is not None:
        return _RULES_CACHE
    p = ROOT_DIR / "data/raw/metadata/psx_market_rules.json"
    if p.exists():
        try:
            _RULES_CACHE = json.loads(p.read_text(encoding="utf-8"))
            return _RULES_CACHE
        except Exception:
            pass
    _RULES_CACHE = {}
    return _RULES_CACHE


_RISK_CACHE_MTIME: Optional[float] = None


def _load_risk_stocks(db: Optional[Session] = None) -> Dict[str, Any]:
    global _RISK_CACHE, _RISK_CACHE_MTIME
    # DB-first load so PostgreSQL cloud worker refreshes immediately update trade-readiness liquidity metrics
    if db is not None:
        art = load_pipeline_artifact(
            db,
            "risk_analytics",
            fallback_path=ROOT_DIR / "data/processed/risk_analytics.json",
        )
        if isinstance(art, dict) and isinstance(art.get("stocks"), dict):
            return art["stocks"]
    elif DB_BACKEND == "postgresql" or os.environ.get("VERCEL"):
        sess = SessionLocal()
        try:
            art = load_pipeline_artifact(sess, "risk_analytics", allow_file_fallback=False)
            if isinstance(art, dict) and isinstance(art.get("stocks"), dict):
                return art["stocks"]
        except Exception:
            pass
        finally:
            sess.close()

    p = ROOT_DIR / "data/processed/risk_analytics.json"
    if (DB_BACKEND == "sqlite" and not os.environ.get("VERCEL")) and p.exists():
        try:
            mtime = p.stat().st_mtime
            if _RISK_CACHE is not None and _RISK_CACHE_MTIME == mtime:
                return _RISK_CACHE
            _RISK_CACHE = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
            _RISK_CACHE_MTIME = mtime
            return _RISK_CACHE
        except Exception:
            pass
    return {}


def evaluate_trade_readiness(
    ticker: str,
    contract: Dict[str, Any],
    shariah_present: bool,
    latest_price_date: Optional[Any],
    free_float_pct: Optional[float] = None,
    reference_max_price_date: Optional[Any] = None,
    shariah_compliant: Optional[bool] = None,
    db: Optional[Session] = None,
) -> Dict[str, Any]:
    """
    Stage 5.1 / Stage 9 Rule-Computed Decision-Readiness Evaluator (never styling-driven).
    Returns status in {TRADE_READY, RESEARCH_ONLY, INSUFFICIENT_VERIFIED_DATA}, explicit checks,
    itemized failed-gate reasons, and risk flags.

    CRITICAL: TRADE_READY verifies data quality, multi-model convergence, accounting closure,
    fresh pricing, and PSX liquidity — it is NOT a buy recommendation.
    """
    rules = _load_market_rules().get("liquidity_trade_readiness_thresholds", {})
    min_adv = float(rules.get("min_avg_daily_traded_value_60d_pkr", 25_000_000.0))
    max_days_liq = float(rules.get("max_days_to_liquidate_at_10pct_adv", 5.0))
    min_ff = float(rules.get("min_free_float_pct", 0.10))
    max_px_stale = int(rules.get("max_price_staleness_calendar_days", 5))

    risk_stock = _load_risk_stocks(db).get(ticker.upper(), {})
    adv60 = risk_stock.get("adv_60d_pkr")
    days_liq = risk_stock.get("days_to_liquidate_5m_at_10pct_adv")
    params = contract.get("params") or {}

    val_status = contract.get("valuation_status")
    verified_fresh = val_status == "VERIFIED" and not contract.get("valuation_data_warning")

    # Accounting gate: zero blocked scale anomalies (int or list) AND full BS/PL/CF verified on latest FY when reported
    raw_blocked = params.get("scale_anomalies_blocked")
    if isinstance(raw_blocked, list):
        no_scale_anomalies = len(raw_blocked) == 0
    elif isinstance(raw_blocked, int):
        no_scale_anomalies = raw_blocked == 0
    else:
        no_scale_anomalies = True

    ver_types = params.get("verified_statement_types_latest")
    if isinstance(ver_types, list) and len(ver_types) > 0:
        all_3_verified = {"BS", "PL", "CF"}.issubset(set(ver_types))
    else:
        all_3_verified = True
    accounting_ok = bool(no_scale_anomalies and all_3_verified)

    px_fresh = True
    if latest_price_date is None:
        px_fresh = False
    elif reference_max_price_date is not None:
        try:
            px_fresh = abs((reference_max_price_date - latest_price_date).days) <= max_px_stale
        except Exception:
            px_fresh = True

    div_warn = bool(contract.get("valuation_divergence_warning"))
    val_conf = params.get("valuation_confidence") or ("LOW" if div_warn else "HIGH")
    norm_weights = params.get("normalized_weights")
    has_multi_model = True if not isinstance(norm_weights, dict) else (len(norm_weights) >= 2)
    models_converged = bool((not div_warn) and (val_conf != "LOW") and has_multi_model)

    liq_adv_ok = (adv60 is not None and float(adv60) >= min_adv)
    liq_days_ok = (days_liq is not None and float(days_liq) <= max_days_liq)
    ff_ok = False if (free_float_pct is None) else (float(free_float_pct) >= min_ff * 100.0 if float(free_float_pct) > 1.0 else float(free_float_pct) >= min_ff)
    liquidity_ok = bool(liq_adv_ok and liq_days_ok and ff_ok)

    checks = {
        "verified_fresh_filings": verified_fresh,
        "accounting_gates_passed": accounting_ok,
        "price_fresh": px_fresh,
        "valuation_models_converged": models_converged,
        "liquidity_passed": liquidity_ok,
        "shariah_determinable": bool(shariah_present),
    }

    reasons: List[str] = []
    risk_flags: List[str] = []
    if not verified_fresh:
        reasons.append(f"Valuation status is {val_status} (requires VERIFIED fresh filings)")
        risk_flags.append("STALE_OR_UNVERIFIED_DATA")
    if not no_scale_anomalies:
        reasons.append("One or more financial statements blocked by reporting-scale sanity gate")
        risk_flags.append("SCALE_ANOMALY_BLOCKED")
    if not all_3_verified:
        missing_st = sorted({"BS", "PL", "CF"} - set(ver_types or []))
        reasons.append(f"Latest fiscal year missing VERIFIED {', '.join(missing_st)} statement(s)")
        risk_flags.append("INCOMPLETE_VERIFIED_STATEMENTS")
    if not px_fresh:
        reasons.append(f"Price date stale (> {max_px_stale} days behind latest exchange session)")
        risk_flags.append("STALE_PRICE")
    if not has_multi_model:
        reasons.append("Single-model fallback valuation only (< 2 valid independent models)")
        risk_flags.append("SINGLE_MODEL_FALLBACK")
    elif not models_converged:
        reasons.append("Valuation models diverge >50% or >3.0x (confidence marked LOW)")
        risk_flags.append("MODEL_DIVERGENCE")
    if not liq_adv_ok:
        adv_m = f"PKR {adv60/1e6:.1f}M" if adv60 is not None else "N/A"
        reasons.append(f"60d avg daily traded value ({adv_m}) below PKR {min_adv/1e6:.0f}M liquidity gate")
        risk_flags.append("LOW_LIQUIDITY")
    elif not liq_days_ok:
        reasons.append(f"Days to liquidate PKR 5M position ({days_liq}d) exceeds {max_days_liq:.0f}d cap")
        risk_flags.append("LIQUIDITY_IMPACT")
    if not ff_ok:
        ff_str = f"{free_float_pct}%" if free_float_pct is not None else "missing"
        reasons.append(f"Free float ({ff_str}) below {min_ff*100:.0f}% threshold")
        risk_flags.append("LOW_FREE_FLOAT")
    if not shariah_present:
        reasons.append("KMI-30 Shariah compliance status not determinable")
        risk_flags.append("SHARIAH_INDETERMINATE")
    elif shariah_compliant is False:
        risk_flags.append("SHARIAH_PROXY_SCREEN_FLAGGED")

    cd_hc = contract.get("circular_debt_haircut_per_share") or 0.0
    if cd_hc and float(cd_hc) > 0:
        risk_flags.append("CIRCULAR_DEBT_EXPOSURE")

    m_score = params.get("latest_beneish_m_score")
    if m_score is not None and float(m_score) > -1.78:
        risk_flags.append("ELEVATED_ACCRUAL_RISK")

    sloan = params.get("latest_sloan_accrual_ratio")
    if sloan is not None and abs(float(sloan)) > 0.10:
        risk_flags.append("ELEVATED_SLOAN_ACCRUALS")

    altman_z = params.get("latest_altman_z_prime")
    if altman_z is not None and float(altman_z) < 1.81:
        risk_flags.append("ALTMAN_DISTRESS_ZONE")

    upside_v = contract.get("upside_pct")
    if upside_v is not None and float(upside_v) <= -0.15:
        risk_flags.append("OVERVALUED_VS_BASE_FV")

    if val_status == "INSUFFICIENT_VERIFIED_DATA" or not contract.get("available"):
        status = "INSUFFICIENT_VERIFIED_DATA"
    elif all(checks.values()):
        status = "TRADE_READY"
    else:
        status = "RESEARCH_ONLY"

    return {
        "status": status,
        "valuation_stance": contract.get("classification"),
        "investment_recommendation": "NONE_DECISION_SUPPORT_ONLY",
        "checks": checks,
        "reasons": reasons,
        "risk_flags": risk_flags,
        "adv_60d_pkr": adv60,
        "days_to_liquidate_5m_at_10pct_adv": days_liq,
        "annualized_volatility": risk_stock.get("annualized_volatility"),
        "max_drawdown_1y": risk_stock.get("max_drawdown_1y"),
        "cvar_95_daily": risk_stock.get("cvar_95_daily"),
        "readiness_note": (
            "TRADE_READY confirms verified filings, multi-model convergence, and PSX liquidity — "
            "it is NOT a buy recommendation. Evaluate Valuation Stance and Risk Flags separately."
        ),
        "disclaimer": "Decision-support research terminal only — not investment advice; no guaranteed returns.",
    }


def parse_params_json(raw: Optional[str]) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def derive_statement_validation_status(
    db: Session,
    company_id: int,
    fiscal_year_used: Optional[int] = None,
) -> tuple[StatementValidationStatus, Optional[int]]:
    """Return (statement_validation_status, latest_filing_fiscal_year) for a company."""
    raw_rows = (
        db.query(
            FinancialStatement.fiscal_year,
            FinancialStatement.validation_status,
            FinancialStatement.source_file_name,
        )
        .filter(
            FinancialStatement.company_id == company_id,
            FinancialStatement.period_type.in_(("FY", "ANNUAL")),
        )
        .all()
    )
    if not raw_rows:
        return "REJECTED", None
    non_q = [(fy, vs) for fy, vs, src in raw_rows if "_quarterly_" not in (src or "").lower()]
    rows = non_q if non_q else [(fy, vs) for fy, vs, _ in raw_rows]

    max_fy = max(r[0] for r in rows)
    if fiscal_year_used is not None:
        used_statuses = {r[1] for r in rows if r[0] == fiscal_year_used}
        if "VERIFIED" in used_statuses:
            return "VERIFIED", max_fy

    latest_statuses = {r[1] for r in rows if r[0] == max_fy}
    if "VERIFIED" in latest_statuses and fiscal_year_used is not None:
        return "VERIFIED", max_fy
    if "REVIEW_REQUIRED" in latest_statuses:
        return "REVIEW_REQUIRED", max_fy
    all_statuses = {r[1] for r in rows}
    if "REVIEW_REQUIRED" in all_statuses and fiscal_year_used is None:
        return "REVIEW_REQUIRED", max_fy
    return "REJECTED", max_fy


def extract_composite_contract(
    db: Session,
    company_id: int,
    base_run: Optional[ValuationRun],
    latest_price_pkr: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Canonical single source of truth for ValuationStatus, nullable fair_value/upside_pct,
    circular-debt attribution, and divergence flags across all API routers.
    """
    params = parse_params_json(base_run.parameters_json) if base_run else {}
    is_blocked = (
        base_run is None
        or not base_run.is_applicable
        or params.get("status") == "INSUFFICIENT_VERIFIED_DATA"
    )

    fy_used = None if is_blocked else params.get("latest_fiscal_year")
    stmt_status, max_fy = derive_statement_validation_status(db, company_id, fy_used)
    latest_filing_fy = params.get("all_max_fiscal_year") or max_fy

    price = float(latest_price_pkr) if latest_price_pkr is not None else (
        float(base_run.current_price_pkr) if (base_run and base_run.current_price_pkr) else None
    )

    if is_blocked:
        return {
            "available": False,
            "statement_validation_status": stmt_status,
            "valuation_status": "INSUFFICIENT_VERIFIED_DATA",
            "fiscal_year_used": None,
            "latest_filing_fiscal_year": latest_filing_fy,
            "basis": params.get("basis"),
            "base_period": None,
            "has_ttm": False,
            "current_price": round(price, 2) if price is not None else None,
            "unadjusted_fair_value": None,
            "circular_debt_haircut_per_share": None,
            "fair_value": None,
            "upside_pct": None,
            "margin_of_safety": None,
            "classification": "Insufficient Verified Data",
            "valuation_data_warning": params.get("valuation_data_warning") or "INSUFFICIENT_VERIFIED_DATA",
            "circular_debt_detail": None,
            "valuation_divergence_warning": False,
            "divergence_details": None,
            "wacc": None,
            "cost_of_equity": None,
            "terminal_growth_rate": None,
            "data_quality_score": base_run.data_quality_score if base_run else 0.0,
            "methodology_version": base_run.methodology_version if base_run else "v2.0.0",
            "params": params,
        }

    warn = params.get("valuation_data_warning")
    val_status: ValuationStatus = "STALE_PERIOD_FALLBACK" if warn == "STALE_PERIOD_FALLBACK" else "VERIFIED"

    raw_fv = params.get("fair_value")
    if raw_fv is None:
        raw_fv = base_run.intrinsic_value_pkr
    fv = round(float(raw_fv), 2) if (raw_fv is not None and float(raw_fv) > 0) else None

    if fv is None:
        upside = None
        mos = None
        unadj_fv = None
    else:
        upside = (
            round((fv - price) / price, 4)
            if (price is not None and price > 0)
            else base_run.implied_upside
        )
        mos = round((fv - price) / fv, 4) if (price is not None and price > 0) else base_run.margin_of_safety
        raw_unadj = params.get("unadjusted_fair_value")
        unadj_fv = round(float(raw_unadj), 2) if raw_unadj is not None else fv

    # Circular-debt attribution (composite-applied OR standalone DCF DSO exposure, e.g. SSGC/PPL)
    cd_raw = params.get("circular_debt_detail")
    comp_hc = float(params.get("circular_debt_haircut_per_share") or 0.0)
    dcf_hc = float(params.get("dcf_circular_debt_haircut_per_share") or 0.0)

    cd_detail: Optional[CircularDebtDetail] = None
    cd_haircut_ps: Optional[float] = None
    if isinstance(cd_raw, dict):
        hc_detail = float(cd_raw.get("haircut_per_share") or dcf_hc or comp_hc or 0.0)
        cd_detail = CircularDebtDetail(
            dso_days=cd_raw.get("dso"),
            dso_benchmark_days=cd_raw.get("dso_norm"),
            excess_receivables_pkr=cd_raw.get("excess_receivables_pkr"),
            haircut_rate=cd_raw.get("haircut_lambda"),
            circular_debt_haircut_per_share=round(hc_detail, 2),
            applied_to_composite=bool(comp_hc > 0.0),
        )
        cd_haircut_ps = round(comp_hc if comp_hc > 0.0 else hc_detail, 2)
    elif comp_hc > 0.0 or dcf_hc > 0.0:
        cd_haircut_ps = round(comp_hc if comp_hc > 0.0 else dcf_hc, 2)

    div_warn = bool(params.get("valuation_divergence_warning", False))
    div_raw = params.get("divergence_details")
    div_details: Optional[DivergenceDetails] = None
    if div_warn and isinstance(div_raw, dict):
        div_details = DivergenceDetails(
            high_model=str(div_raw["high_model"]),
            high_value=float(div_raw["high_value_pkr"]),
            low_model=str(div_raw["low_model"]),
            low_value=float(div_raw["low_value_pkr"]),
            median_value=float(div_raw["median_value_pkr"]) if div_raw.get("median_value_pkr") is not None else None,
            spread_ratio=float(div_raw["spread_ratio"]),
            max_min_ratio=float(div_raw["max_min_ratio"]),
            category=div_raw.get("category"),
            explanation=div_raw.get("explanation"),
        )

    return {
        "available": fv is not None,
        "statement_validation_status": stmt_status,
        "valuation_status": val_status if fv is not None else "INSUFFICIENT_VERIFIED_DATA",
        "fiscal_year_used": fy_used,
        "latest_filing_fiscal_year": latest_filing_fy,
        "basis": params.get("basis"),
        "base_period": params.get("base_period") or (f"FY{fy_used}" if fy_used else None),
        "has_ttm": bool(params.get("has_ttm", False)),
        "current_price": round(price, 2) if price is not None else None,
        "unadjusted_fair_value": unadj_fv,
        "circular_debt_haircut_per_share": cd_haircut_ps,
        "fair_value": fv,
        "upside_pct": upside,
        "margin_of_safety": mos,
        "classification": base_run.classification,
        "valuation_data_warning": warn,
        "circular_debt_detail": cd_detail,
        "valuation_divergence_warning": div_warn,
        "divergence_details": div_details,
        "wacc": base_run.wacc,
        "cost_of_equity": base_run.cost_of_equity,
        "terminal_growth_rate": base_run.terminal_growth_rate,
        "data_quality_score": base_run.data_quality_score,
        "methodology_version": base_run.methodology_version,
        "params": params,
    }


__all__ = [
    "ROOT_DIR",
    "Settings",
    "settings",
    "DB_BACKEND",
    "DB_POOL_MODE",
    "DB_MISCONFIGURED_REASON",
    "is_postgres_url",
    "is_pooled_postgres_url",
    "mask_database_url",
    "normalize_database_url",
    "get_direct_database_url",
    "resolve_runtime_database_config",
    "build_sqlalchemy_engine",
    "engine",
    "SessionLocal",
    "Base",
    "get_db",
    "OFFICIAL_PSX_SECTORS",
    "ensure_phase7_schema",
    "init_db",
    "Sector",
    "Company",
    "IndexMembership",
    "FinancialStatement",
    "FinancialLineItem",
    "FundamentalMetric",
    "ShariahScreening",
    "MarketObservation",
    "CorporateAction",
    "ValuationRun",
    "FactorScore",
    "MLExperimentRun",
    "DataQualityIssue",
    "IngestionLog",
    "StatementAuditLog",
    "PipelineArtifact",
    "PipelineRun",
    "PipelineLock",
    "invalidate_artifact_cache",
    "upsert_pipeline_artifact",
    "load_pipeline_artifact",
    "StatementValidationStatus",
    "ValuationStatus",
    "ModelStatus",
    "CircularDebtDetail",
    "DivergenceDetails",
    "ModelBreakdownItem",
    "ScenarioValuationItem",
    "SensitivityMatrixData",
    "ValuationResponse",
    "parse_params_json",
    "derive_statement_validation_status",
    "extract_composite_contract",
    "evaluate_trade_readiness",
]
