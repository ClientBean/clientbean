import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

from app.core.database import get_db
from app.core.security import (
    AuthenticatedActor,
    client_ip,
    get_current_actor,
    record_audit_log,
)
from app.models.entities import Company, EmailDraft, OutreachEvent, SuppressionEntry
from app.schemas.outreach import (
    EmailDraftGenerateRequest,
    EmailDraftRejectRequest,
    EmailDraftResponse,
    EmailDraftSendRequest,
    EmailDraftUpdateRequest,
    OutreachEventResponse,
    SuppressionCreateRequest,
    SuppressionResponse,
)
from app.services import emailcheck, followups, inbox
from app.services.llm import LLMError
from app.services.outreach import (
    approve_email_draft,
    generate_email_draft,
    mark_contacted,
    reject_email_draft,
    send_approved_draft,
)

router = APIRouter(
    prefix="/outreach",
    tags=["Email & Outreach"],
    dependencies=[Depends(get_current_actor)],
)


def _draft_to_response(draft: EmailDraft, company_name: str | None = None) -> EmailDraftResponse:
    return EmailDraftResponse(
        id=draft.id,
        lead_id=draft.lead_id,
        company_id=draft.company_id,
        company_name=company_name,
        recipient_email=draft.recipient_email,
        recipient_name=draft.recipient_name,
        service_focus=draft.service_focus,
        subject=draft.subject,
        body=draft.body,
        evidence_used=draft.evidence_used or [],
        status=draft.status,
        approved_by=draft.approved_by,
        created_at=draft.created_at,
        approved_at=draft.approved_at,
        rejected_at=draft.rejected_at,
        rejection_reason=draft.rejection_reason,
        sent_at=draft.sent_at,
        kind=draft.kind,
        replied_at=draft.replied_at,
        no_followup=draft.no_followup,
        translation=draft.translation,
    )


@router.post("/drafts/generate", response_model=EmailDraftResponse, status_code=201)
def create_ai_draft(
    payload: EmailDraftGenerateRequest,
    request: Request,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
):
    try:
        draft = generate_email_draft(
            db,
            company_id=payload.company_id,
            lead_id=payload.lead_id,
            service_focus=payload.service_focus,
            recipient_email=payload.recipient_email,
            recipient_name=payload.recipient_name,
            language=payload.language,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except LLMError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        logger.exception("Failed to generate email draft for company_id=%s: %s", payload.company_id, exc)
        raise HTTPException(status_code=502, detail="Failed to generate email draft")

    record_audit_log(
        db,
        actor=actor.username,
        action="outreach.draft_generated",
        resource_type="email_draft",
        resource_id=draft.id,
        details={"company_id": draft.company_id},
        ip_address=client_ip(request),
    )
    db.commit()

    company = db.query(Company).filter(Company.id == draft.company_id).first()
    return _draft_to_response(draft, company.name if company else None)


@router.get("/drafts", response_model=list[EmailDraftResponse])
def list_drafts(
    status: str | None = None,
    company_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    query = db.query(EmailDraft)
    if status:
        query = query.filter(EmailDraft.status == status)
    if company_id is not None:
        query = query.filter(EmailDraft.company_id == company_id)
    drafts = query.order_by(EmailDraft.created_at.desc(), EmailDraft.id.desc()).offset(skip).limit(limit).all()

    company_ids = {d.company_id for d in drafts if d.company_id}
    company_names = {}
    if company_ids:
        for cid, cname in db.query(Company.id, Company.name).filter(Company.id.in_(company_ids)).all():
            company_names[cid] = cname

    return [_draft_to_response(d, company_names.get(d.company_id)) for d in drafts]


@router.get("/drafts/{draft_id}", response_model=EmailDraftResponse)
def get_draft(draft_id: int, db: Session = Depends(get_db)):
    draft = db.query(EmailDraft).filter(EmailDraft.id == draft_id).first()
    if not draft:
        raise HTTPException(status_code=404, detail="Email draft not found")
    company = db.query(Company).filter(Company.id == draft.company_id).first() if draft.company_id else None
    return _draft_to_response(draft, company.name if company else None)


@router.patch("/drafts/{draft_id}", response_model=EmailDraftResponse)
def update_draft(
    draft_id: int,
    payload: EmailDraftUpdateRequest,
    request: Request,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
):
    draft = db.query(EmailDraft).filter(EmailDraft.id == draft_id).first()
    if not draft:
        raise HTTPException(status_code=404, detail="Email draft not found")
    if draft.status == "sent":
        raise HTTPException(status_code=400, detail="Sent emails cannot be modified")

    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        if k == "recipient_email" and v is not None:
            v = v.strip().lower()
        setattr(draft, k, v)

    # Editing an approved draft resets approval so user must explicitly re-approve
    if draft.status == "approved":
        draft.status = "draft"
        draft.approved_at = None
        draft.approved_by = None

    record_audit_log(
        db,
        actor=actor.username,
        action="outreach.draft_edited",
        resource_type="email_draft",
        resource_id=draft.id,
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(draft)
    company = db.query(Company).filter(Company.id == draft.company_id).first() if draft.company_id else None
    return _draft_to_response(draft, company.name if company else None)


@router.post("/drafts/{draft_id}/approve", response_model=EmailDraftResponse)
def approve_draft(
    draft_id: int,
    request: Request,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
):
    try:
        draft = approve_email_draft(db, draft_id, actor.username)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    record_audit_log(
        db,
        actor=actor.username,
        action="outreach.draft_approved",
        resource_type="email_draft",
        resource_id=draft.id,
        ip_address=client_ip(request),
    )
    db.commit()
    company = db.query(Company).filter(Company.id == draft.company_id).first() if draft.company_id else None
    return _draft_to_response(draft, company.name if company else None)


@router.post("/drafts/{draft_id}/reject", response_model=EmailDraftResponse)
def reject_draft(
    draft_id: int,
    payload: EmailDraftRejectRequest,
    request: Request,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
):
    try:
        draft = reject_email_draft(db, draft_id, payload.reason, actor.username)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    record_audit_log(
        db,
        actor=actor.username,
        action="outreach.draft_rejected",
        resource_type="email_draft",
        resource_id=draft.id,
        details={"reason": payload.reason},
        ip_address=client_ip(request),
    )
    db.commit()
    company = db.query(Company).filter(Company.id == draft.company_id).first() if draft.company_id else None
    return _draft_to_response(draft, company.name if company else None)


@router.post("/drafts/{draft_id}/send", response_model=EmailDraftResponse)
def send_draft(
    draft_id: int,
    payload: EmailDraftSendRequest,
    request: Request,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
):
    try:
        draft = send_approved_draft(db, draft_id, payload.confirm_send, actor.username)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception:
        raise HTTPException(status_code=502, detail="Email delivery failed. Check provider configuration.")

    record_audit_log(
        db,
        actor=actor.username,
        action="outreach.email_sent",
        resource_type="email_draft",
        resource_id=draft.id,
        details={"recipient_email": draft.recipient_email},
        ip_address=client_ip(request),
    )
    db.commit()
    company = db.query(Company).filter(Company.id == draft.company_id).first() if draft.company_id else None
    return _draft_to_response(draft, company.name if company else None)


def _named(db: Session, draft: EmailDraft) -> EmailDraftResponse:
    db.commit()
    db.refresh(draft)
    company = db.get(Company, draft.company_id) if draft.company_id else None
    return _draft_to_response(draft, company.name if company else None)


def _get(db: Session, draft_id: int) -> EmailDraft:
    draft = db.get(EmailDraft, draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Email draft not found")
    return draft


@router.get("/check-email")
def check_email(email: str):
    """Can this address receive email at all?"""
    return emailcheck.check(email[:320])


@router.get("/followups")
def list_followups(db: Session = Depends(get_db)):
    return followups.due(db)


@router.post("/drafts/{draft_id}/followup", response_model=EmailDraftResponse, status_code=201)
def write_followup(draft_id: int, db: Session = Depends(get_db)):
    _get(db, draft_id)
    try:
        return _named(db, followups.write(db, draft_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except LLMError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.post("/drafts/{draft_id}/no-followup", response_model=EmailDraftResponse)
def stop_followups(draft_id: int, db: Session = Depends(get_db)):
    draft = _get(db, draft_id)
    draft.no_followup = True
    return _named(db, draft)


@router.post("/drafts/{draft_id}/mark-sent", response_model=EmailDraftResponse)
def mark_sent(draft_id: int, db: Session = Depends(get_db)):
    """The user sent it from their own email app."""
    draft = _get(db, draft_id)
    if draft.status not in ("draft", "approved"):
        raise HTTPException(status_code=400, detail="This email was already sent or discarded")
    draft.status, draft.sent_at = "sent", datetime.now(timezone.utc)
    mark_contacted(db, draft)
    db.add(OutreachEvent(lead_id=draft.lead_id, company_id=draft.company_id, email_draft_id=draft.id,
                         recipient_email=draft.recipient_email, event_type="email_sent", provider="own_app"))
    return _named(db, draft)


@router.post("/drafts/{draft_id}/replied", response_model=EmailDraftResponse)
def mark_replied(draft_id: int, db: Session = Depends(get_db)):
    draft = _get(db, draft_id)
    if draft.status != "sent":
        raise HTTPException(status_code=400, detail="Only a sent email can have a reply")
    if not draft.replied_at:
        inbox.mark_replied(db, draft)
    return _named(db, draft)


@router.get("/events", response_model=list[OutreachEventResponse])
def list_outreach_events(
    limit: int = 100,
    company_id: int | None = None,
    db: Session = Depends(get_db),
):
    query = db.query(OutreachEvent)
    if company_id is not None:
        query = query.filter(OutreachEvent.company_id == company_id)
    return query.order_by(OutreachEvent.created_at.desc(), OutreachEvent.id.desc()).limit(limit).all()


@router.get("/suppression", response_model=list[SuppressionResponse])
def list_suppression(db: Session = Depends(get_db)):
    return db.query(SuppressionEntry).order_by(SuppressionEntry.added_at.desc()).all()


@router.post("/suppression", response_model=SuppressionResponse, status_code=201)
def add_suppression(
    payload: SuppressionCreateRequest,
    request: Request,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
):
    clean_email = payload.email.strip().lower()
    existing = db.query(SuppressionEntry).filter(SuppressionEntry.email == clean_email).first()
    if existing:
        return existing

    entry = SuppressionEntry(
        email=clean_email,
        reason=payload.reason,
        source=payload.source or "dashboard",
    )
    db.add(entry)
    db.flush()
    record_audit_log(
        db,
        actor=actor.username,
        action="outreach.suppression_added",
        resource_type="suppression_list",
        resource_id=entry.id,
        details={"email": clean_email, "reason": payload.reason},
        ip_address=client_ip(request),
    )
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/suppression/{entry_id}")
def remove_suppression(
    entry_id: int,
    request: Request,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
):
    entry = db.query(SuppressionEntry).filter(SuppressionEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Suppression entry not found")

    email = entry.email
    db.delete(entry)
    record_audit_log(
        db,
        actor=actor.username,
        action="outreach.suppression_removed",
        resource_type="suppression_list",
        resource_id=entry_id,
        details={"email": email},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"message": "Removed from suppression list"}
