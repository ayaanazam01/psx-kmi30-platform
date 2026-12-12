"""Consolidated SQLAlchemy ORM models for the PSX KMI-30 platform."""

from __future__ import annotations

import sys as _sys
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from backend.app.db.session import Base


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


__all__ = [
    "Company",
    "Sector",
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
]

# Backward-compatible submodule aliases so imports such as
# `from backend.app.models.company import Company` resolve without extra files.
for _sub in (
    "audit",
    "company",
    "financial_statement",
    "fundamental_metric",
    "market_data",
    "quant",
    "shariah",
    "valuation",
):
    _sys.modules.setdefault(f"{__name__}.{_sub}", _sys.modules[__name__])
