from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Terms = Annotated[list[Text], Field(max_length=60)]
Need = Literal["email", "phone", "website", "no_website"]
Mode = Literal["businesses", "demand"]


class CampaignCreate(BaseModel):
    campaign_name: str = Field(min_length=3, max_length=255)

    # What you sell, in your own words. Anything: websites, catering, accounting, machine parts.
    offer: str = Field(default="", max_length=1000)
    # Who you want: keywords and industries name the kind of client, audience describes them.
    custom_keywords: Terms = Field(default_factory=list)
    target_industries: Terms = Field(default_factory=list)
    audience: str = Field(default="", max_length=1000)
    client_needs: Terms = Field(default_factory=list)
    # Where they are. Cities win over countries.
    target_countries: Terms = Field(default_factory=list)
    target_locations: Terms = Field(default_factory=list)
    # Filters
    exclude_keywords: Terms = Field(default_factory=list)
    must_have: list[Need] = Field(default_factory=list)
    hunt_modes: list[Mode] = Field(default_factory=lambda: ["businesses", "demand"], min_length=1)
    target_services: Terms = Field(default_factory=list)

    prospect_limit: int = Field(default=50, ge=1, le=1000)
    minimum_score: int = Field(default=50, ge=0, le=100)
    continuous: bool = False
    interval_minutes: int = Field(default=60, ge=15, le=10080)
    start: bool = False


class CampaignUpdate(BaseModel):
    campaign_name: str | None = Field(default=None, min_length=3, max_length=255)
    offer: str | None = Field(default=None, max_length=1000)
    custom_keywords: Terms | None = None
    target_industries: Terms | None = None
    audience: str | None = Field(default=None, max_length=1000)
    client_needs: Terms | None = None
    target_countries: Terms | None = None
    target_locations: Terms | None = None
    exclude_keywords: Terms | None = None
    must_have: list[Need] | None = None
    hunt_modes: list[Mode] | None = Field(default=None, min_length=1)
    prospect_limit: int | None = Field(default=None, ge=1, le=1000)
    minimum_score: int | None = Field(default=None, ge=0, le=100)
    continuous: bool | None = None
    interval_minutes: int | None = Field(default=None, ge=15, le=10080)


class ParseRequest(BaseModel):
    text: str = Field(min_length=3, max_length=1000)


class CampaignResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    campaign_name: str
    offer: str | None = None
    audience: str | None = None
    target_countries: list[str] | None = None
    target_locations: list[str] | None = None
    target_industries: list[str] | None = None
    target_services: list[str] | None = None
    custom_keywords: list[str] | None = None
    client_needs: list[str] | None = None
    exclude_keywords: list[str] | None = None
    must_have: list[str] | None = None
    hunt_modes: list[str] | None = None
    prospect_limit: int
    minimum_score: int
    continuous: bool | None = False
    interval_minutes: int | None = 60
    next_run_at: datetime | None = None
    run_count: int | None = 0
    status: str
    current_stage: str | None = "pending"
    total_candidates: int | None = 0
    processed_candidates: int | None = 0
    failed_candidates: int | None = 0
    rejected_candidates: int | None = 0
    progress_percent: int | None = 0
    companies_discovered: int | None = 0
    companies_qualified: int | None = 0
    posts_found: int | None = 0
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None


class CampaignListResponse(BaseModel):
    total: int
    campaigns: list[CampaignResponse]


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int | None = None
    agent: str | None = None
    level: str | None = None
    message: str | None = None
    created_at: datetime | None = None


class ParsedHunt(BaseModel):
    fields: dict[str, Any]
