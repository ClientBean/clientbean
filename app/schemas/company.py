from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class CompanyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    website: Optional[str] = None
    industry: Optional[str] = None
    location: Optional[str] = None
    company_size: Optional[str] = None
    country: Optional[str] = None
    city: Optional[str] = None
    business_model: Optional[str] = None


class CompanyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    website: Optional[str] = None
    normalized_domain: Optional[str] = None
    industry: Optional[str] = None
    location: Optional[str] = None
    company_size: Optional[str] = None
    country: Optional[str] = None
    city: Optional[str] = None
    business_model: Optional[str] = None
    lead_score: int = 0
    qualification_status: str = "unqualified"
    research_confidence: Optional[str] = None
    business_summary: Optional[str] = None
    outreach_angle: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    website_status: Optional[str] = None
    discovery_run_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    last_researched_at: Optional[datetime] = None
    source: Optional[str] = None
    address: Optional[str] = None
    emails: Optional[list[str]] = None
    phones: Optional[list[str]] = None
    social_links: Optional[dict[str, str]] = None
    fit_reason: Optional[str] = None
    research_level: Optional[str] = None
    pipeline_stage: Optional[str] = "new"
    starred: Optional[bool] = False
    notes: Optional[str] = None
    taste: Optional[int] = None
    site_check: Optional[dict[str, Any]] = None


STAGES = ("new", "contacted", "talking", "won", "lost")
Stage = Literal["new", "contacted", "talking", "won", "lost"]


class CompanyUpdate(BaseModel):
    pipeline_stage: Optional[Stage] = None
    starred: Optional[bool] = None
    taste: Optional[Literal[-1, 0, 1]] = None
    notes: Optional[str] = Field(default=None, max_length=10000)
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    contact_email: Optional[str] = Field(default=None, max_length=255)
    contact_phone: Optional[str] = Field(default=None, max_length=100)


class BulkAction(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    action: Literal["stage", "star", "unstar", "delete"]
    stage: Optional[Stage] = None


class ProspectListItem(CompanyResponse):
    opportunity_count: int = 0
    opportunity_services: list[str] = Field(default_factory=list)
    buying_signal_count: int = 0
    opportunity_summary: Optional[str] = None


class ProspectListResponse(BaseModel):
    total: int
    prospects: list[ProspectListItem]


class BuyingSignalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    signal_type: str
    description: str
    evidence_url: Optional[str] = None
    confidence: Optional[float] = None
    confidence_label: Optional[str] = None
    observed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class OpportunityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    service_type: str
    problem_identified: Optional[str] = None
    proposed_solution: Optional[str] = None
    evidence_url: Optional[str] = None
    evidence_summary: Optional[str] = None
    estimated_value_band: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    created_at: Optional[datetime] = None


class ScoreBreakdownOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    total_score: int
    ability_to_pay: int
    opportunity_fit: int
    buying_intent: int
    business_growth: int
    contactability: int
    grade: Optional[str] = None
    reasoning: dict[str, Any] = Field(default_factory=dict)
    scored_at: Optional[datetime] = None


class ResearchSourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_type: Optional[str] = None
    title: Optional[str] = None
    source_url: Optional[str] = None
    findings: Optional[str] = None
    researched_at: Optional[datetime] = None


class CompanyDetailResponse(CompanyResponse):
    services_offered: list[str] = Field(default_factory=list)
    target_customers: list[str] = Field(default_factory=list)
    website_observations: list[str] = Field(default_factory=list)
    research_limitations: list[str] = Field(default_factory=list)
    latest_score: Optional[ScoreBreakdownOut] = None
    buying_signals: list[BuyingSignalOut] = Field(default_factory=list)
    opportunities: list[OpportunityOut] = Field(default_factory=list)
    research_sources: list[ResearchSourceOut] = Field(default_factory=list)
    leads: list[dict[str, Any]] = Field(default_factory=list)
    email_drafts: list[dict[str, Any]] = Field(default_factory=list)
