"""stage11_2_cloud_postgres_pipeline

Revision ID: 20261214_02_cloud_pg
Revises: 166f244fc6ec
Create Date: 2026-12-14 17:10:00.000000

Dialect-safe migration bringing SQLite and PostgreSQL databases up to the full
Stage 11.2 schema:
- Adds Stage 7-11 columns & composite indexes on financial_statements and financial_line_items
- Creates statement_audit_log (restatement & verified-mutation trail)
- Creates pipeline_artifacts (DB-backed JSON snapshots replacing stale static files in production)
- Creates pipeline_runs (durable sync/refresh execution ledger)
- Creates pipeline_locks (distributed lease locks preventing overlapping scheduled workers)
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "20261214_02_cloud_pg"
down_revision: Union[str, None] = "166f244fc6ec"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_set() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _col_set(table_name: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table_name)}


def _idx_set(table_name: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table_name)}


def upgrade() -> None:
    tables = _table_set()

    # 1. Stage 7-11 financial_statements columns & indexes
    if "financial_statements" in tables:
        fs_cols = _col_set("financial_statements")
        if "is_cumulative_ytd" not in fs_cols:
            op.add_column("financial_statements", sa.Column("is_cumulative_ytd", sa.Boolean(), nullable=False, server_default=sa.false()))
        if "publication_date" not in fs_cols:
            op.add_column("financial_statements", sa.Column("publication_date", sa.Date(), nullable=True))
        if "source_fiscal_year" not in fs_cols:
            op.add_column("financial_statements", sa.Column("source_fiscal_year", sa.Integer(), nullable=True))
        if "reported_unit" not in fs_cols:
            op.add_column("financial_statements", sa.Column("reported_unit", sa.String(length=40), nullable=True))
        if "confidence_score" not in fs_cols:
            op.add_column("financial_statements", sa.Column("confidence_score", sa.Float(), nullable=False, server_default="1.0"))
        if "manual_verification_status" not in fs_cols:
            op.add_column("financial_statements", sa.Column("manual_verification_status", sa.String(length=30), nullable=False, server_default="UNREVIEWED"))
        if "audit_notes" not in fs_cols:
            op.add_column("financial_statements", sa.Column("audit_notes", sa.Text(), nullable=True))
        op.execute("UPDATE financial_statements SET publication_date = filing_date WHERE publication_date IS NULL")

        fs_idx = _idx_set("financial_statements")
        if "ix_fs_comp_fy_pt_bas_st" not in fs_idx:
            op.create_index(
                "ix_fs_comp_fy_pt_bas_st",
                "financial_statements",
                ["company_id", "fiscal_year", "period_type", "basis", "statement_type"],
                unique=False,
            )
        if "ix_fs_status" not in fs_idx:
            op.create_index("ix_fs_status", "financial_statements", ["validation_status"], unique=False)

    # 2. Stage 7-11 financial_line_items columns & indexes
    if "financial_line_items" in tables:
        fli_cols = _col_set("financial_line_items")
        if "raw_value_text" not in fli_cols:
            op.add_column("financial_line_items", sa.Column("raw_value_text", sa.String(length=100), nullable=True))
        if "proposed_value" not in fli_cols:
            op.add_column("financial_line_items", sa.Column("proposed_value", sa.Float(), nullable=True))
        if "correction_reason" not in fli_cols:
            op.add_column("financial_line_items", sa.Column("correction_reason", sa.Text(), nullable=True))
        if "verification_evidence" not in fli_cols:
            op.add_column("financial_line_items", sa.Column("verification_evidence", sa.Text(), nullable=True))
        if "value_origin" not in fli_cols:
            op.add_column("financial_line_items", sa.Column("value_origin", sa.String(length=30), nullable=False, server_default="REPORTED"))

        fli_idx = _idx_set("financial_line_items")
        if "ix_fli_statement_id" not in fli_idx:
            op.create_index("ix_fli_statement_id", "financial_line_items", ["statement_id"], unique=False)
        if "ix_fli_stmt_concept" not in fli_idx:
            op.create_index("ix_fli_stmt_concept", "financial_line_items", ["statement_id", "concept_code"], unique=False)

    # 3. statement_audit_log
    if "statement_audit_log" not in tables:
        op.create_table(
            "statement_audit_log",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False),
            sa.Column("ticker", sa.String(length=20), nullable=False),
            sa.Column("fiscal_year", sa.Integer(), nullable=False),
            sa.Column("period_type", sa.String(length=10), nullable=False),
            sa.Column("basis", sa.String(length=20), nullable=False),
            sa.Column("statement_type", sa.String(length=10), nullable=False),
            sa.Column("action", sa.String(length=80), nullable=False),
            sa.Column("previous_statement_id", sa.Integer(), nullable=True),
            sa.Column("new_statement_id", sa.Integer(), nullable=True),
            sa.Column("previous_status", sa.String(length=30), nullable=True),
            sa.Column("new_status", sa.String(length=30), nullable=True),
            sa.Column("previous_source_file", sa.String(length=255), nullable=True),
            sa.Column("new_source_file", sa.String(length=255), nullable=True),
            sa.Column("previous_scale", sa.Float(), nullable=True),
            sa.Column("new_scale", sa.Float(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("changed_items_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_statement_audit_log_id", "statement_audit_log", ["id"], unique=False)
        op.create_index("ix_statement_audit_log_company_id", "statement_audit_log", ["company_id"], unique=False)
        op.create_index("ix_statement_audit_log_ticker", "statement_audit_log", ["ticker"], unique=False)
        op.create_index(
            "ix_sal_ticker_fy",
            "statement_audit_log",
            ["ticker", "fiscal_year", "period_type", "basis", "statement_type"],
            unique=False,
        )

    # 4. pipeline_artifacts
    if "pipeline_artifacts" not in tables:
        op.create_table(
            "pipeline_artifacts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("artifact_key", sa.String(length=100), nullable=False),
            sa.Column("schema_version", sa.String(length=30), nullable=False, server_default="1.0.0"),
            sa.Column("payload_json", sa.Text(), nullable=False),
            sa.Column("payload_sha256", sa.String(length=64), nullable=False),
            sa.Column("source_run_id", sa.String(length=64), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_pipeline_artifacts_id", "pipeline_artifacts", ["id"], unique=False)
        op.create_index("ix_pipeline_artifacts_artifact_key", "pipeline_artifacts", ["artifact_key"], unique=True)
        op.create_index("ix_pipeline_artifacts_source_run_id", "pipeline_artifacts", ["source_run_id"], unique=False)
        op.create_index("ix_pipeline_artifacts_updated_at", "pipeline_artifacts", ["updated_at"], unique=False)

    # 5. pipeline_runs
    if "pipeline_runs" not in tables:
        op.create_table(
            "pipeline_runs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("run_id", sa.String(length=64), nullable=False),
            sa.Column("job_name", sa.String(length=80), nullable=False),
            sa.Column("trigger_source", sa.String(length=50), nullable=False, server_default="manual"),
            sa.Column("status", sa.String(length=30), nullable=False),
            sa.Column("started_at", sa.DateTime(), nullable=False),
            sa.Column("finished_at", sa.DateTime(), nullable=True),
            sa.Column("tickers_targeted", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("tickers_succeeded", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("tickers_failed", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("new_prices_inserted", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("duplicates_prevented", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("new_filings_pending_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("alerts_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("latest_price_date", sa.Date(), nullable=True),
            sa.Column("summary_json", sa.Text(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
        )
        op.create_index("ix_pipeline_runs_id", "pipeline_runs", ["id"], unique=False)
        op.create_index("ix_pipeline_runs_run_id", "pipeline_runs", ["run_id"], unique=True)
        op.create_index("ix_pipeline_runs_job_name", "pipeline_runs", ["job_name"], unique=False)
        op.create_index("ix_pipeline_runs_status", "pipeline_runs", ["status"], unique=False)
        op.create_index("ix_pipeline_runs_started_at", "pipeline_runs", ["started_at"], unique=False)

    # 6. pipeline_locks
    if "pipeline_locks" not in tables:
        op.create_table(
            "pipeline_locks",
            sa.Column("lock_name", sa.String(length=80), primary_key=True),
            sa.Column("owner_id", sa.String(length=120), nullable=False),
            sa.Column("acquired_at", sa.DateTime(), nullable=False),
            sa.Column("heartbeat_at", sa.DateTime(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("metadata_json", sa.Text(), nullable=True),
        )
        op.create_index("ix_pipeline_locks_expires_at", "pipeline_locks", ["expires_at"], unique=False)

    # 7. High-frequency lookup indexes for serverless PostgreSQL reads
    if "market_observations" in tables and "ix_mo_comp_date" not in _idx_set("market_observations"):
        op.create_index("ix_mo_comp_date", "market_observations", ["company_id", "observation_date"], unique=False)
    if "valuation_runs" in tables and "ix_vr_comp_scen_model" not in _idx_set("valuation_runs"):
        op.create_index("ix_vr_comp_scen_model", "valuation_runs", ["company_id", "scenario", "model_type"], unique=False)

    # 8. Widen strict PostgreSQL VARCHAR columns discovered during full Stage 11 SQLite -> PG audit
    if op.get_bind().dialect.name == "postgresql":
        if "corporate_actions" in tables:
            op.alter_column("corporate_actions", "source", existing_type=sa.String(length=100), type_=sa.String(length=255), existing_nullable=True)
        if "data_quality_issues" in tables:
            op.alter_column("data_quality_issues", "entity_id", existing_type=sa.String(length=100), type_=sa.String(length=255), existing_nullable=False)
        if "ingestion_logs" in tables:
            op.alter_column("ingestion_logs", "status", existing_type=sa.String(length=20), type_=sa.String(length=60), existing_nullable=False)
        if "statement_audit_log" in tables:
            op.alter_column("statement_audit_log", "action", existing_type=sa.String(length=40), type_=sa.String(length=80), existing_nullable=False)


def downgrade() -> None:
    tables = _table_set()
    if "pipeline_locks" in tables:
        op.drop_table("pipeline_locks")
    if "pipeline_runs" in tables:
        op.drop_table("pipeline_runs")
    if "pipeline_artifacts" in tables:
        op.drop_table("pipeline_artifacts")
    if "statement_audit_log" in tables:
        op.drop_table("statement_audit_log")
