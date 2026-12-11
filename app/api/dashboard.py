from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    AuthenticatedActor,
    client_ip,
    get_current_actor,
    record_audit_log,
)
from app.models.entities import (
    AppSetting,
    AuditLog,
    BuyingSignal,
    Company,
    CompanyOpportunity,
    DemandPost,
    DiscoveryRun,
    EmailDraft,
)
from app.schemas.dashboard import (
    AuditLogResponse,
    DashboardOverviewResponse,
    PlatformDefaults,
)
from app.services.discovery import utcnow

router = APIRouter(
    tags=["Dashboard & Settings"],
    dependencies=[Depends(get_current_actor)],
)


@router.get("/dashboard/overview", response_model=DashboardOverviewResponse)
def get_dashboard_overview(db: Session = Depends(get_db)):
    total_companies = db.query(Company).count()
    grade_a = db.query(Company).filter(Company.qualification_status == "A").count()
    grade_b = db.query(Company).filter(Company.qualification_status == "B").count()
    grade_c = db.query(Company).filter(Company.qualification_status == "C").count()
    do_not_pursue = db.query(Company).filter(Company.qualification_status == "do_not_pursue").count()
    qualified_prospects = grade_a + grade_b

    active_campaigns = db.query(DiscoveryRun).filter(DiscoveryRun.status == "running").count()
    total_campaigns = db.query(DiscoveryRun).count()
    opportunities_identified = db.query(CompanyOpportunity).count()
    buying_signals_count = db.query(BuyingSignal).count()
    pending_drafts = db.query(EmailDraft).filter(EmailDraft.status == "draft").count()
    approved_drafts = db.query(EmailDraft).filter(EmailDraft.status == "approved").count()
    sent_emails = db.query(EmailDraft).filter(EmailDraft.status == "sent").count()

    score_distribution = [
        {"grade": "A (80-100)", "count": grade_a},
        {"grade": "B (65-79)", "count": grade_b},
        {"grade": "C (45-64)", "count": grade_c},
        {"grade": "Below 45", "count": do_not_pursue},
    ]

    industry_rows = (
        db.query(Company.industry, func.count(Company.id))
        .filter(Company.industry.isnot(None))
        .group_by(Company.industry)
        .order_by(func.count(Company.id).desc())
        .limit(8)
        .all()
    )
    industry_breakdown = [{"industry": r[0], "count": r[1]} for r in industry_rows]

    service_rows = (
        db.query(CompanyOpportunity.service_type, func.count(CompanyOpportunity.id))
        .group_by(CompanyOpportunity.service_type)
        .order_by(func.count(CompanyOpportunity.id).desc())
        .limit(8)
        .all()
    )
    service_breakdown = [{"service_type": r[0], "count": r[1]} for r in service_rows]

    recent_campaigns_rows = (
        db.query(DiscoveryRun)
        .order_by(DiscoveryRun.created_at.desc())
        .limit(5)
        .all()
    )
    recent_campaigns = [
        {
            "id": c.id,
            "campaign_name": c.campaign_name,
            "status": c.status,
            "progress_percent": c.progress_percent or 0,
            "companies_discovered": c.companies_discovered or 0,
            "companies_qualified": c.companies_qualified or 0,
            "created_at": c.created_at,
        }
        for c in recent_campaigns_rows
    ]

    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(10).all()
    recent_activity = [
        {
            "id": log.id,
            "actor": log.actor,
            "action": log.action,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "details": log.details or {},
            "created_at": log.created_at,
        }
        for log in logs
    ]

    now = utcnow()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    first_day = today - timedelta(days=13)
    by_day = {str(d): n for d, n in db.query(func.date(Company.created_at), func.count(Company.id))
              .filter(Company.created_at >= first_day).group_by(func.date(Company.created_at))}
    daily = [{"day": day, "count": by_day.get(day, 0)}
             for day in (str((first_day + timedelta(days=i)).date()) for i in range(14))]
    pipeline = {stage or "new": n for stage, n in
                db.query(Company.pipeline_stage, func.count(Company.id)).group_by(Company.pipeline_stage)}
    sources = [{"source": src or "added by hand", "count": n} for src, n in
               db.query(Company.source, func.count(Company.id)).group_by(Company.source)
               .order_by(func.count(Company.id).desc())]
    top_leads = [{"id": c.id, "name": c.name, "lead_score": c.lead_score, "grade": c.qualification_status,
                  "location": c.location, "industry": c.industry, "fit_reason": c.fit_reason,
                  "contact_email": c.contact_email, "contact_phone": c.contact_phone, "created_at": c.created_at}
                 for c in db.query(Company).filter(Company.pipeline_stage == "new", func.coalesce(Company.taste, 0) != -1)
                 .order_by(Company.lead_score.desc(), Company.id.desc()).limit(6)]

    return DashboardOverviewResponse(
        new_today=by_day.get(str(today.date()), 0),
        new_this_week=sum(d["count"] for d in daily[-7:]),
        with_contact=db.query(Company).filter(
            Company.contact_email.isnot(None) | Company.contact_phone.isnot(None)).count(),
        demand_posts=db.query(DemandPost).filter(DemandPost.status == "new").count(),
        daily=daily,
        pipeline=pipeline,
        sources=sources,
        top_leads=top_leads,
        total_companies=total_companies,
        qualified_prospects=qualified_prospects,
        grade_a_count=grade_a,
        grade_b_count=grade_b,
        grade_c_count=grade_c,
        do_not_pursue_count=do_not_pursue,
        active_campaigns=active_campaigns,
        total_campaigns=total_campaigns,
        opportunities_identified=opportunities_identified,
        buying_signals_count=buying_signals_count,
        pending_drafts=pending_drafts,
        approved_drafts=approved_drafts,
        sent_emails=sent_emails,
        score_distribution=score_distribution,
        industry_breakdown=industry_breakdown,
        service_breakdown=service_breakdown,
        recent_campaigns=recent_campaigns,
        recent_activity=recent_activity,
    )


@router.get("/settings", response_model=PlatformDefaults)
def get_platform_settings(db: Session = Depends(get_db)):
    row = db.query(AppSetting).filter(AppSetting.key == "platform_defaults").first()
    return PlatformDefaults(**(row.value or {})) if row else PlatformDefaults()


@router.put("/settings", response_model=PlatformDefaults)
def update_platform_settings(
    payload: PlatformDefaults,
    request: Request,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
):
    row = db.query(AppSetting).filter(AppSetting.key == "platform_defaults").first()
    # Keep whatever this screen did not mention.
    merged = PlatformDefaults(**{**((row.value or {}) if row else {}), **payload.model_dump(exclude_unset=True)})
    if row is None:
        db.add(AppSetting(key="platform_defaults", value=merged.model_dump(), updated_by=actor.username))
    else:
        row.value = merged.model_dump()
        row.updated_by = actor.username
    record_audit_log(db, actor=actor.username, action="settings.updated", resource_type="app_settings",
                     resource_id="platform_defaults", ip_address=client_ip(request))
    db.commit()
    return merged


@router.get("/settings/audit-logs", response_model=list[AuditLogResponse])
def get_audit_logs(limit: int = Query(default=50, ge=1, le=500), db: Session = Depends(get_db)):
    return db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
