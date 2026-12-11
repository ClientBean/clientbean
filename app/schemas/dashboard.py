from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DashboardOverviewResponse(BaseModel):
    total_companies: int
    qualified_prospects: int
    grade_a_count: int
    grade_b_count: int
    grade_c_count: int
    do_not_pursue_count: int
    active_campaigns: int
    total_campaigns: int
    opportunities_identified: int
    buying_signals_count: int
    pending_drafts: int
    approved_drafts: int
    sent_emails: int
    score_distribution: list[dict[str, Any]]
    industry_breakdown: list[dict[str, Any]]
    service_breakdown: list[dict[str, Any]]
    recent_campaigns: list[dict[str, Any]]
    recent_activity: list[dict[str, Any]]
    new_today: int = 0
    new_this_week: int = 0
    with_contact: int = 0
    demand_posts: int = 0
    daily: list[dict[str, Any]] = []
    pipeline: dict[str, int] = {}
    sources: list[dict[str, Any]] = []
    top_leads: list[dict[str, Any]] = []


class PlatformDefaults(BaseModel):
    sender_name: str = Field(default="", max_length=120)
    sender_business: str = Field(default="", max_length=160)
    sender_offer: str = Field(default="", max_length=600)
    daily_send_cap: int = Field(default=25, ge=1, le=500)
    email_language: str = Field(default="", max_length=40)   # empty = the language the business uses
    followups_on: bool = True
    followup_days: int = Field(default=4, ge=1, le=30)
    followup_max: int = Field(default=2, ge=1, le=5)
    digest_on: bool = False
    digest_hour: int = Field(default=8, ge=0, le=23)
    digest_offset: int = Field(default=0, ge=-840, le=840)   # minutes ahead of UTC
    digest_email: bool = False


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor: str
    action: str
    resource_type: str
    resource_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    ip_address: str | None = None
    created_at: datetime | None = None
