"""Consolidated core configuration, SQLAlchemy session/init, and ORM models for PSX KMI-30."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker

# Single centralized project-root resolution (C:\FYP2)
ROOT_DIR = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Application Configuration
# ---------------------------------------------------------------------------

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    APP_NAME: str = "PSX KMI-30 Fundamental Intelligence Platform"
    API_V1_STR: str = "/api/v1"

    # Database
    DATABASE_URL: str = "sqlite:///./data/psx_kmi30.db"

    # CORS
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://psx-kmi30.vercel.app",
        "https://psx-kmi30-api.vercel.app",
    ]
    BACKEND_CORS_ORIGIN_REGEX: Optional[str] = r"https://.*\.vercel\.app"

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


# ---------------------------------------------------------------------------
# Database Engine, Vercel Cold-Start SQLite Handling & Schema Helpers
# ---------------------------------------------------------------------------

_db_url = settings.DATABASE_URL

if _db_url.startswith("sqlite:///./"):
    _rel_path = _db_url.replace("sqlite:///./", "", 1)
    _src_db = ROOT_DIR / _rel_path
    if os.environ.get("VERCEL"):
        _tmp_db = Path("/tmp") / _src_db.name
        if _src_db.exists() and (
            not _tmp_db.exists() or _tmp_db.stat().st_size != _src_db.stat().st_size
        ):
            shutil.copy2(_src_db, _tmp_db)
        _db_url = f"sqlite:///{_tmp_db.as_posix()}"
    else:
        _db_url = f"sqlite:///{_src_db.as_posix()}"

connect_args = {}
if _db_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(_db_url, connect_args=connect_args)

if _db_url.startswith("sqlite"):
    @event.listens_for(Engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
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
    db = SessionLocal()
    try:
        yield db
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


def ensure_phase7_schema() -> None:
    """Idempotently add Phase 7 quarterly/point-in-time columns and backfill publication_date."""
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(financial_statements)").fetchall()}
        if not cols:
            return
        if "is_cumulative_ytd" not in cols:
            conn.exec_driver_sql(
                "ALTER TABLE financial_statements ADD COLUMN is_cumulative_ytd INTEGER NOT NULL DEFAULT 0"
            )
        if "publication_date" not in cols:
            conn.exec_driver_sql(
                "ALTER TABLE financial_statements ADD COLUMN publication_date DATE"
            )
        conn.exec_driver_sql(
            "UPDATE financial_statements SET publication_date = filing_date WHERE publication_date IS NULL"
        )


def init_db() -> None:
    """Create all tables and seed official PSX sectors."""
    Base.metadata.create_all(bind=engine)
    ensure_phase7_schema()
    db = SessionLocal()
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
    source = Column(String(100), default="yfinance/.KA")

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
    entity_id = Column(String(100), nullable=False)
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
    status = Column(String(20), nullable=False)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))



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


def _load_risk_stocks() -> Dict[str, Any]:
    global _RISK_CACHE
    if _RISK_CACHE is not None:
        return _RISK_CACHE
    p = ROOT_DIR / "data/processed/risk_analytics.json"
    if p.exists():
        try:
            _RISK_CACHE = json.loads(p.read_text(encoding="utf-8")).get("stocks", {})
            return _RISK_CACHE
        except Exception:
            pass
    _RISK_CACHE = {}
    return _RISK_CACHE


def evaluate_trade_readiness(
    ticker: str,
    contract: Dict[str, Any],
    shariah_present: bool,
    latest_price_date: Optional[Any],
    free_float_pct: Optional[float] = None,
    reference_max_price_date: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Stage 5.1 Rule-Computed Trade-Readiness Evaluator (never styling-driven).
    Returns status in {TRADE_READY, RESEARCH_ONLY, INSUFFICIENT_VERIFIED_DATA}, explicit checks,
    itemized failed-gate reasons, and risk flags.
    """
    rules = _load_market_rules().get("liquidity_trade_readiness_thresholds", {})
    min_adv = float(rules.get("min_avg_daily_traded_value_60d_pkr", 25_000_000.0))
    max_days_liq = float(rules.get("max_days_to_liquidate_at_10pct_adv", 5.0))
    min_ff = float(rules.get("min_free_float_pct", 0.10))
    max_px_stale = int(rules.get("max_price_staleness_calendar_days", 5))

    risk_stock = _load_risk_stocks().get(ticker.upper(), {})
    adv60 = risk_stock.get("adv_60d_pkr")
    days_liq = risk_stock.get("days_to_liquidate_5m_at_10pct_adv")
    params = contract.get("params") or {}

    val_status = contract.get("valuation_status")
    verified_fresh = val_status == "VERIFIED" and not contract.get("valuation_data_warning")
    accounting_ok = (params.get("scale_anomalies_blocked") or 0) == 0 if isinstance(params.get("scale_anomalies_blocked"), int) else True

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
    models_converged = (not div_warn) and (val_conf != "LOW")

    liq_adv_ok = (adv60 is not None and float(adv60) >= min_adv)
    liq_days_ok = (days_liq is not None and float(days_liq) <= max_days_liq)
    ff_ok = True if (free_float_pct is None) else (float(free_float_pct) >= min_ff * 100.0 if float(free_float_pct) > 1.0 else float(free_float_pct) >= min_ff)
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
    if not px_fresh:
        reasons.append(f"Price date stale (> {max_px_stale} days behind latest exchange session)")
        risk_flags.append("STALE_PRICE")
    if not models_converged:
        reasons.append("Valuation models diverge >50% (confidence marked LOW)")
        risk_flags.append("MODEL_DIVERGENCE")
    if not liq_adv_ok:
        adv_m = f"PKR {adv60/1e6:.1f}M" if adv60 is not None else "N/A"
        reasons.append(f"60d avg daily traded value ({adv_m}) below PKR {min_adv/1e6:.0f}M liquidity gate")
        risk_flags.append("LOW_LIQUIDITY")
    elif not liq_days_ok:
        reasons.append(f"Days to liquidate PKR 5M position ({days_liq}d) exceeds {max_days_liq:.0f}d cap")
        risk_flags.append("LIQUIDITY_IMPACT")
    if not ff_ok:
        reasons.append(f"Free float ({free_float_pct}%) below {min_ff*100:.0f}% threshold")
        risk_flags.append("LOW_FREE_FLOAT")
    if not shariah_present:
        reasons.append("KMI-30 Shariah compliance status not determinable")
        risk_flags.append("SHARIAH_INDETERMINATE")

    cd_hc = contract.get("circular_debt_haircut_per_share") or 0.0
    if cd_hc and float(cd_hc) > 0:
        risk_flags.append("CIRCULAR_DEBT_EXPOSURE")

    if val_status == "INSUFFICIENT_VERIFIED_DATA" or not contract.get("available"):
        status = "INSUFFICIENT_VERIFIED_DATA"
    elif all(checks.values()):
        status = "TRADE_READY"
    else:
        status = "RESEARCH_ONLY"

    return {
        "status": status,
        "checks": checks,
        "reasons": reasons,
        "risk_flags": risk_flags,
        "adv_60d_pkr": adv60,
        "days_to_liquidate_5m_at_10pct_adv": days_liq,
        "annualized_volatility": risk_stock.get("annualized_volatility"),
        "max_drawdown_1y": risk_stock.get("max_drawdown_1y"),
        "cvar_95_daily": risk_stock.get("cvar_95_daily"),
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
