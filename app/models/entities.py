from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.core.database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    website = Column(String(500))
    normalized_domain = Column(String(255), index=True)
    industry = Column(String(150))
    location = Column(String(255))
    company_size = Column(String(100))

    country = Column(String(100))
    city = Column(String(150))
    business_model = Column(String(150))

    discovery_run_id = Column(
        Integer,
        ForeignKey("discovery_runs.id", ondelete="SET NULL"),
        nullable=True,
    )

    business_summary = Column(Text)
    services_offered = Column(JSONType, default=list)
    target_customers = Column(JSONType, default=list)
    website_observations = Column(JSONType, default=list)
    research_confidence = Column(String(30))
    outreach_angle = Column(Text)
    research_limitations = Column(JSONType, default=list)
    contact_email = Column(String(255))
    contact_phone = Column(String(100))
    website_status = Column(String(50))
    last_researched_at = Column(DateTime)

    # v3
    source = Column(String(50))
    source_ref = Column(String(255), index=True)
    address = Column(String(500))
    emails = Column(JSONType, default=list)
    phones = Column(JSONType, default=list)
    social_links = Column(JSONType, default=dict)
    fit_reason = Column(Text)
    research_level = Column(String(20))
    pipeline_stage = Column(String(30), default="new", server_default=text("'new'"), index=True)
    starred = Column(Boolean, default=False, server_default=text("false"))
    notes = Column(Text)
    taste = Column(Integer)            # 1 = thumbs up, -1 = thumbs down
    site_check = Column(JSONType)

    lead_score = Column(Integer, default=0, server_default=text("0"))
    qualification_status = Column(
        String(30),
        default="unqualified",
        server_default=text("'unqualified'"),
    )

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="SET NULL"))
    full_name = Column(String(255))
    job_title = Column(String(255))
    email = Column(String(255))
    phone = Column(String(50))
    linkedin_url = Column(String(500))
    source = Column(String(100))
    status = Column(String(50), default="new")
    priority = Column(String(30), default="medium")
    notes = Column(Text)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class ResearchSource(Base):
    __tablename__ = "research_sources"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(
        Integer,
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=True,
    )
    company_id = Column(
        Integer,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=True,
    )
    discovery_run_id = Column(
        Integer,
        ForeignKey("discovery_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_type = Column(String(50))
    title = Column(String(500))
    source_url = Column(Text)
    findings = Column(Text)
    researched_at = Column(DateTime, server_default=func.now())


class DiscoveryRun(Base):
    __tablename__ = "discovery_runs"

    id = Column(Integer, primary_key=True, index=True)
    campaign_name = Column(String(255), nullable=False)

    target_countries = Column(JSONType, default=list)
    target_industries = Column(JSONType, default=list)
    target_services = Column(JSONType, default=list)
    custom_keywords = Column(JSONType, default=list)

    # v3: hunt for anything, anywhere
    offer = Column(Text)
    audience = Column(Text)
    target_locations = Column(JSONType, default=list)
    client_needs = Column(JSONType, default=list)
    exclude_keywords = Column(JSONType, default=list)
    must_have = Column(JSONType, default=list)
    hunt_modes = Column(JSONType, default=list)
    continuous = Column(Boolean, default=False, server_default=text("false"))
    interval_minutes = Column(Integer, default=60, server_default=text("60"))
    next_run_at = Column(DateTime)
    run_count = Column(Integer, default=0, server_default=text("0"))
    posts_found = Column(Integer, default=0, server_default=text("0"))
    rejected_candidates = Column(Integer, default=0, server_default=text("0"))

    prospect_limit = Column(Integer, default=50, server_default=text("50"))
    minimum_score = Column(Integer, default=65, server_default=text("65"))
    status = Column(String(30), default="pending", server_default=text("'pending'"))

    current_stage = Column(String(100), default="pending", server_default=text("'pending'"))
    total_candidates = Column(Integer, default=0, server_default=text("0"))
    processed_candidates = Column(Integer, default=0, server_default=text("0"))
    failed_candidates = Column(Integer, default=0, server_default=text("0"))
    progress_percent = Column(Integer, default=0, server_default=text("0"))
    queries_executed = Column(JSONType, default=list)
    retry_count = Column(Integer, default=0, server_default=text("0"))

    companies_discovered = Column(Integer, default=0, server_default=text("0"))
    companies_qualified = Column(Integer, default=0, server_default=text("0"))

    error_message = Column(Text)
    started_at = Column(DateTime)
    completed_at = Column(DateTime)
    created_at = Column(DateTime, server_default=func.now())


class RunEvent(Base):
    """Live activity feed: what each agent is doing during a hunt."""
    __tablename__ = "run_events"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("discovery_runs.id", ondelete="CASCADE"), index=True)
    agent = Column(String(30))
    level = Column(String(20), default="info")
    message = Column(Text)
    created_at = Column(DateTime, server_default=func.now())


class DemandPost(Base):
    """A public post from someone who is asking for help right now."""
    __tablename__ = "demand_posts"

    id = Column(Integer, primary_key=True, index=True)
    discovery_run_id = Column(Integer, ForeignKey("discovery_runs.id", ondelete="SET NULL"), index=True)
    source = Column(String(50))
    url = Column(String(700), unique=True, nullable=False)
    title = Column(String(500))
    body = Column(Text)
    author = Column(String(200))
    budget = Column(String(120))
    location = Column(String(200))
    posted_at = Column(DateTime)
    match_score = Column(Integer, default=0, server_default=text("0"))
    match_reason = Column(Text)
    status = Column(String(30), default="new", server_default=text("'new'"))
    created_at = Column(DateTime, server_default=func.now())


class BuyingSignal(Base):
    __tablename__ = "buying_signals"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(
        Integer,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    discovery_run_id = Column(
        Integer,
        ForeignKey("discovery_runs.id", ondelete="SET NULL"),
        nullable=True,
    )

    signal_type = Column(String(100), nullable=False)
    description = Column(Text, nullable=False)
    evidence_url = Column(Text)
    confidence = Column(Numeric(5, 2))
    confidence_label = Column(String(30))
    observed_at = Column(DateTime)
    created_at = Column(DateTime, server_default=func.now())


class CompanyScore(Base):
    __tablename__ = "company_scores"
    __table_args__ = (
        CheckConstraint(
            "total_score BETWEEN 0 AND 100",
            name="valid_total_score",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(
        Integer,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    discovery_run_id = Column(
        Integer,
        ForeignKey("discovery_runs.id", ondelete="SET NULL"),
    )

    total_score = Column(Integer, nullable=False, default=0, server_default=text("0"))
    ability_to_pay = Column(Integer, default=0, server_default=text("0"))
    opportunity_fit = Column(Integer, default=0, server_default=text("0"))
    buying_intent = Column(Integer, default=0, server_default=text("0"))
    business_growth = Column(Integer, default=0, server_default=text("0"))
    contactability = Column(Integer, default=0, server_default=text("0"))
    grade = Column(String(30))

    reasoning = Column(JSONType, default=dict)

    scored_at = Column(DateTime, server_default=func.now())


class CompanyOpportunity(Base):
    __tablename__ = "company_opportunities"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(
        Integer,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    discovery_run_id = Column(
        Integer,
        ForeignKey("discovery_runs.id", ondelete="SET NULL"),
    )

    service_type = Column(String(100), nullable=False)
    problem_identified = Column(Text)
    proposed_solution = Column(Text)
    evidence_url = Column(Text)
    evidence_summary = Column(Text)
    estimated_value_band = Column(String(50))
    priority = Column(String(30), default="medium", server_default=text("'medium'"))
    status = Column(String(30), default="identified", server_default=text("'identified'"))

    created_at = Column(DateTime, server_default=func.now())


class EmailDraft(Base):
    __tablename__ = "email_drafts"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(
        Integer,
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=True,
    )
    company_id = Column(
        Integer,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=True,
    )
    recipient_email = Column(String(255))
    recipient_name = Column(String(255))
    service_focus = Column(String(100))
    subject = Column(String(500))
    body = Column(Text)
    evidence_used = Column(JSONType, default=list)
    status = Column(String(30), default="draft", server_default=text("'draft'"))
    approved_by = Column(String(255))
    created_at = Column(DateTime, server_default=func.now())
    approved_at = Column(DateTime)
    rejected_at = Column(DateTime)
    rejection_reason = Column(Text)
    sent_at = Column(DateTime)
    kind = Column(String(20), default="first", server_default=text("'first'"))  # first | followup
    parent_id = Column(Integer)
    message_id = Column(String(255))
    replied_at = Column(DateTime)
    no_followup = Column(Boolean, default=False, server_default=text("false"))
    translation = Column(Text)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class OutreachEvent(Base):
    __tablename__ = "outreach_events"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=True)
    email_draft_id = Column(Integer, ForeignKey("email_drafts.id", ondelete="SET NULL"), nullable=True)
    recipient_email = Column(String(255))
    event_type = Column(String(100))
    provider = Column(String(50))
    provider_message_id = Column(String(255))
    details = Column(Text)
    created_at = Column(DateTime, server_default=func.now())


class SuppressionEntry(Base):
    __tablename__ = "suppression_list"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), nullable=False, unique=True)
    reason = Column(String(255))
    source = Column(String(100))
    added_at = Column(DateTime, server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), nullable=False, unique=True, index=True)
    email = Column(String(255), unique=True)
    full_name = Column(String(255))
    password_hash = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False, default="admin", server_default=text("'admin'"))
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime, server_default=func.now())
    last_login_at = Column(DateTime)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    actor = Column(String(255), nullable=False)
    action = Column(String(100), nullable=False, index=True)
    resource_type = Column(String(100), nullable=False)
    resource_id = Column(String(100))
    details = Column(JSONType, default=dict)
    ip_address = Column(String(100))
    created_at = Column(DateTime, server_default=func.now(), index=True)


class AppSetting(Base):
    __tablename__ = "app_settings"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(100), nullable=False, unique=True)
    value = Column(JSONType, default=dict)
    updated_by = Column(String(255))
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


Index(
    "uq_companies_normalized_domain",
    Company.normalized_domain,
    unique=True,
    sqlite_where=Company.normalized_domain.isnot(None),
    postgresql_where=Company.normalized_domain.isnot(None),
)
