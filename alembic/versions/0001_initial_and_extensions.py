"""Initial baseline and ClientBean schema extensions

Revision ID: 0001_initial_and_extensions
Revises:
Create Date: 2026-12-09
"""

from urllib.parse import urlparse

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_initial_and_extensions"
down_revision = None
branch_labels = None
depends_on = None


def _has_table(insp, name: str) -> bool:
    return name in insp.get_table_names()


def _has_col(insp, table: str, col: str) -> bool:
    return any(c["name"] == col for c in insp.get_columns(table))


def _has_index(insp, table: str, index_name: str) -> bool:
    return any(i["name"] == index_name for i in insp.get_indexes(table))


def _add_col_if_missing(insp, table: str, column: sa.Column) -> None:
    if not _has_col(insp, table, column.name):
        op.add_column(table, column)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # Ensure core tables exist on a fresh database
    if not _has_table(insp, "discovery_runs"):
        op.create_table(
            "discovery_runs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("campaign_name", sa.String(255), nullable=False),
            sa.Column("target_countries", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")),
            sa.Column("target_industries", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")),
            sa.Column("target_services", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")),
            sa.Column("prospect_limit", sa.Integer(), server_default=sa.text("50")),
            sa.Column("minimum_score", sa.Integer(), server_default=sa.text("65")),
            sa.Column("status", sa.String(30), server_default=sa.text("'pending'")),
            sa.Column("companies_discovered", sa.Integer(), server_default=sa.text("0")),
            sa.Column("companies_qualified", sa.Integer(), server_default=sa.text("0")),
            sa.Column("error_message", sa.Text()),
            sa.Column("started_at", sa.DateTime()),
            sa.Column("completed_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        )

    if not _has_table(insp, "companies"):
        op.create_table(
            "companies",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("website", sa.String(500)),
            sa.Column("industry", sa.String(150)),
            sa.Column("location", sa.String(255)),
            sa.Column("company_size", sa.String(100)),
            sa.Column("country", sa.String(100)),
            sa.Column("city", sa.String(150)),
            sa.Column("business_model", sa.String(150)),
            sa.Column("lead_score", sa.Integer(), server_default=sa.text("0")),
            sa.Column("qualification_status", sa.String(30), server_default=sa.text("'unqualified'")),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        )

    if not _has_table(insp, "leads"):
        op.create_table(
            "leads",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="SET NULL")),
            sa.Column("full_name", sa.String(255)),
            sa.Column("job_title", sa.String(255)),
            sa.Column("email", sa.String(255)),
            sa.Column("phone", sa.String(50)),
            sa.Column("linkedin_url", sa.String(500)),
            sa.Column("source", sa.String(100)),
            sa.Column("status", sa.String(50), server_default=sa.text("'new'")),
            sa.Column("priority", sa.String(30), server_default=sa.text("'medium'")),
            sa.Column("notes", sa.Text()),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        )

    if not _has_table(insp, "research_sources"):
        op.create_table(
            "research_sources",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("lead_id", sa.Integer(), sa.ForeignKey("leads.id", ondelete="CASCADE")),
            sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE")),
            sa.Column("source_url", sa.Text()),
            sa.Column("findings", sa.Text()),
            sa.Column("researched_at", sa.DateTime(), server_default=sa.func.now()),
        )

    if not _has_table(insp, "buying_signals"):
        op.create_table(
            "buying_signals",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("signal_type", sa.String(100), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("evidence_url", sa.Text()),
            sa.Column("confidence", sa.Numeric(5, 2)),
            sa.Column("observed_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        )

    if not _has_table(insp, "company_scores"):
        op.create_table(
            "company_scores",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("discovery_run_id", sa.Integer(), sa.ForeignKey("discovery_runs.id", ondelete="SET NULL")),
            sa.Column("total_score", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("ability_to_pay", sa.Integer(), server_default=sa.text("0")),
            sa.Column("opportunity_fit", sa.Integer(), server_default=sa.text("0")),
            sa.Column("buying_intent", sa.Integer(), server_default=sa.text("0")),
            sa.Column("business_growth", sa.Integer(), server_default=sa.text("0")),
            sa.Column("contactability", sa.Integer(), server_default=sa.text("0")),
            sa.Column("reasoning", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb")),
            sa.Column("scored_at", sa.DateTime(), server_default=sa.func.now()),
            sa.CheckConstraint("total_score BETWEEN 0 AND 100", name="valid_total_score"),
        )

    if not _has_table(insp, "company_opportunities"):
        op.create_table(
            "company_opportunities",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("discovery_run_id", sa.Integer(), sa.ForeignKey("discovery_runs.id", ondelete="SET NULL")),
            sa.Column("service_type", sa.String(100), nullable=False),
            sa.Column("problem_identified", sa.Text()),
            sa.Column("proposed_solution", sa.Text()),
            sa.Column("evidence_url", sa.Text()),
            sa.Column("estimated_value_band", sa.String(50)),
            sa.Column("priority", sa.String(30), server_default=sa.text("'medium'")),
            sa.Column("status", sa.String(30), server_default=sa.text("'identified'")),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        )

    if not _has_table(insp, "email_drafts"):
        op.create_table(
            "email_drafts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("lead_id", sa.Integer(), sa.ForeignKey("leads.id", ondelete="CASCADE")),
            sa.Column("subject", sa.String(500)),
            sa.Column("body", sa.Text()),
            sa.Column("status", sa.String(30), server_default=sa.text("'draft'")),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
            sa.Column("approved_at", sa.DateTime()),
            sa.Column("sent_at", sa.DateTime()),
        )

    if not _has_table(insp, "outreach_events"):
        op.create_table(
            "outreach_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("lead_id", sa.Integer(), sa.ForeignKey("leads.id", ondelete="SET NULL")),
            sa.Column("event_type", sa.String(100)),
            sa.Column("details", sa.Text()),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        )

    if not _has_table(insp, "suppression_list"):
        op.create_table(
            "suppression_list",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False, unique=True),
            sa.Column("reason", sa.String(255)),
            sa.Column("added_at", sa.DateTime(), server_default=sa.func.now()),
        )

    # Refresh inspector after base table checks
    insp = sa.inspect(bind)

    # Extensions to companies
    _add_col_if_missing(insp, "companies", sa.Column("normalized_domain", sa.String(255)))
    _add_col_if_missing(insp, "companies", sa.Column("discovery_run_id", sa.Integer(), sa.ForeignKey("discovery_runs.id", ondelete="SET NULL")))
    _add_col_if_missing(insp, "companies", sa.Column("business_summary", sa.Text()))
    _add_col_if_missing(insp, "companies", sa.Column("services_offered", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")))
    _add_col_if_missing(insp, "companies", sa.Column("target_customers", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")))
    _add_col_if_missing(insp, "companies", sa.Column("website_observations", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")))
    _add_col_if_missing(insp, "companies", sa.Column("research_confidence", sa.String(30)))
    _add_col_if_missing(insp, "companies", sa.Column("outreach_angle", sa.Text()))
    _add_col_if_missing(insp, "companies", sa.Column("research_limitations", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")))
    _add_col_if_missing(insp, "companies", sa.Column("contact_email", sa.String(255)))
    _add_col_if_missing(insp, "companies", sa.Column("contact_phone", sa.String(100)))
    _add_col_if_missing(insp, "companies", sa.Column("website_status", sa.String(50)))
    _add_col_if_missing(insp, "companies", sa.Column("last_researched_at", sa.DateTime()))

    # Backfill normalized_domain safely
    rows = bind.execute(sa.text("SELECT id, website FROM companies WHERE website IS NOT NULL AND normalized_domain IS NULL")).fetchall()
    seen = set()
    for row in rows:
        raw_site = row[1].strip()
        if not raw_site.startswith(("http://", "https://")):
            raw_site = "https://" + raw_site
        host = (urlparse(raw_site).hostname or "").lower().removeprefix("www.")
        if host and host not in seen:
            seen.add(host)
            bind.execute(
                sa.text("UPDATE companies SET normalized_domain = :dom WHERE id = :cid"),
                {"dom": host, "cid": row[0]},
            )

    insp = sa.inspect(bind)
    if not _has_index(insp, "companies", "uq_companies_normalized_domain"):
        op.create_index(
            "uq_companies_normalized_domain",
            "companies",
            ["normalized_domain"],
            unique=True,
            postgresql_where=sa.text("normalized_domain IS NOT NULL"),
        )

    # Extensions to leads
    _add_col_if_missing(insp, "leads", sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()))

    # Extensions to research_sources
    _add_col_if_missing(insp, "research_sources", sa.Column("discovery_run_id", sa.Integer(), sa.ForeignKey("discovery_runs.id", ondelete="SET NULL")))
    _add_col_if_missing(insp, "research_sources", sa.Column("source_type", sa.String(50)))
    _add_col_if_missing(insp, "research_sources", sa.Column("title", sa.String(500)))

    # Extensions to discovery_runs
    _add_col_if_missing(insp, "discovery_runs", sa.Column("current_stage", sa.String(100), server_default=sa.text("'pending'")))
    _add_col_if_missing(insp, "discovery_runs", sa.Column("total_candidates", sa.Integer(), server_default=sa.text("0")))
    _add_col_if_missing(insp, "discovery_runs", sa.Column("processed_candidates", sa.Integer(), server_default=sa.text("0")))
    _add_col_if_missing(insp, "discovery_runs", sa.Column("failed_candidates", sa.Integer(), server_default=sa.text("0")))
    _add_col_if_missing(insp, "discovery_runs", sa.Column("progress_percent", sa.Integer(), server_default=sa.text("0")))
    _add_col_if_missing(insp, "discovery_runs", sa.Column("queries_executed", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")))
    _add_col_if_missing(insp, "discovery_runs", sa.Column("retry_count", sa.Integer(), server_default=sa.text("0")))

    # Extensions to buying_signals, company_scores, company_opportunities
    _add_col_if_missing(insp, "buying_signals", sa.Column("discovery_run_id", sa.Integer(), sa.ForeignKey("discovery_runs.id", ondelete="SET NULL")))
    _add_col_if_missing(insp, "buying_signals", sa.Column("confidence_label", sa.String(30)))
    _add_col_if_missing(insp, "company_scores", sa.Column("grade", sa.String(30)))
    _add_col_if_missing(insp, "company_opportunities", sa.Column("evidence_summary", sa.Text()))

    # Extensions to email_drafts, outreach_events, suppression_list
    _add_col_if_missing(insp, "email_drafts", sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE")))
    _add_col_if_missing(insp, "email_drafts", sa.Column("recipient_email", sa.String(255)))
    _add_col_if_missing(insp, "email_drafts", sa.Column("recipient_name", sa.String(255)))
    _add_col_if_missing(insp, "email_drafts", sa.Column("service_focus", sa.String(100)))
    _add_col_if_missing(insp, "email_drafts", sa.Column("evidence_used", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")))
    _add_col_if_missing(insp, "email_drafts", sa.Column("approved_by", sa.String(255)))
    _add_col_if_missing(insp, "email_drafts", sa.Column("rejected_at", sa.DateTime()))
    _add_col_if_missing(insp, "email_drafts", sa.Column("rejection_reason", sa.Text()))
    _add_col_if_missing(insp, "email_drafts", sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()))

    _add_col_if_missing(insp, "outreach_events", sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id", ondelete="CASCADE")))
    _add_col_if_missing(insp, "outreach_events", sa.Column("email_draft_id", sa.Integer(), sa.ForeignKey("email_drafts.id", ondelete="SET NULL")))
    _add_col_if_missing(insp, "outreach_events", sa.Column("recipient_email", sa.String(255)))
    _add_col_if_missing(insp, "outreach_events", sa.Column("provider", sa.String(50)))
    _add_col_if_missing(insp, "outreach_events", sa.Column("provider_message_id", sa.String(255)))

    _add_col_if_missing(insp, "suppression_list", sa.Column("source", sa.String(100)))

    # New tables: users, audit_logs, app_settings
    if not _has_table(insp, "users"):
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("username", sa.String(100), nullable=False, unique=True),
            sa.Column("email", sa.String(255), unique=True),
            sa.Column("full_name", sa.String(255)),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("role", sa.String(50), nullable=False, server_default=sa.text("'admin'")),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
            sa.Column("last_login_at", sa.DateTime()),
        )
        op.create_index("ix_users_username", "users", ["username"], unique=True)

    if not _has_table(insp, "audit_logs"):
        op.create_table(
            "audit_logs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("actor", sa.String(255), nullable=False),
            sa.Column("action", sa.String(100), nullable=False),
            sa.Column("resource_type", sa.String(100), nullable=False),
            sa.Column("resource_id", sa.String(100)),
            sa.Column("details", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb")),
            sa.Column("ip_address", sa.String(100)),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        )
        op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
        op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    if not _has_table(insp, "app_settings"):
        op.create_table(
            "app_settings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("key", sa.String(100), nullable=False, unique=True),
            sa.Column("value", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb")),
            sa.Column("updated_by", sa.String(255)),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        )


def downgrade() -> None:
    # Non-destructive downgrade: only drop newly introduced tables
    op.drop_table("app_settings")
    op.drop_table("audit_logs")
    op.drop_table("users")
