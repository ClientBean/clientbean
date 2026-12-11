from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class EmailDraftGenerateRequest(BaseModel):
    company_id: int
    lead_id: int | None = None
    service_focus: str | None = Field(default=None, max_length=100)
    recipient_email: EmailStr | None = None
    recipient_name: str | None = Field(default=None, max_length=255)
    language: str | None = Field(default=None, max_length=40)


class EmailDraftUpdateRequest(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=500)
    body: str | None = Field(default=None, min_length=1)
    recipient_email: EmailStr | None = None
    recipient_name: str | None = Field(default=None, max_length=255)


class EmailDraftRejectRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class EmailDraftSendRequest(BaseModel):
    confirm_send: bool = False


class EmailDraftResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lead_id: int | None = None
    company_id: int | None = None
    company_name: str | None = None
    recipient_email: str | None = None
    recipient_name: str | None = None
    service_focus: str | None = None
    subject: str | None = None
    body: str | None = None
    evidence_used: list[dict[str, Any]] = Field(default_factory=list)
    status: str | None = None
    approved_by: str | None = None
    created_at: datetime | None = None
    approved_at: datetime | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    sent_at: datetime | None = None
    kind: str | None = "first"
    replied_at: datetime | None = None
    no_followup: bool | None = False
    translation: str | None = None


class OutreachEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lead_id: int | None = None
    company_id: int | None = None
    email_draft_id: int | None = None
    recipient_email: str | None = None
    event_type: str | None = None
    provider: str | None = None
    provider_message_id: str | None = None
    details: str | None = None
    created_at: datetime | None = None


class SuppressionCreateRequest(BaseModel):
    email: EmailStr
    reason: str | None = Field(default="manual_unsubscribe", max_length=255)
    source: str | None = Field(default="dashboard", max_length=100)


class SuppressionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    reason: str | None = None
    source: str | None = None
    added_at: datetime | None = None
