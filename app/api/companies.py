import csv
import io
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import AuthenticatedActor, get_current_actor, record_audit_log
from app.models.entities import (
    BuyingSignal,
    Company,
    CompanyOpportunity,
    CompanyScore,
    EmailDraft,
    Lead,
    ResearchSource,
)
from app.schemas.company import (
    BulkAction,
    CompanyCreate,
    CompanyDetailResponse,
    CompanyResponse,
    CompanyUpdate,
    ProspectListItem,
    ProspectListResponse,
)
from app.services import notify, sitecheck
from app.services.url_security import normalize_domain

router = APIRouter(
    prefix="/companies",
    tags=["Companies & Prospects"],
    dependencies=[Depends(get_current_actor)],
)


@router.post("", response_model=CompanyResponse, status_code=201)
@router.post("/", response_model=CompanyResponse, status_code=201, include_in_schema=False)
def create_company(data: CompanyCreate, db: Session = Depends(get_db)):
    domain = normalize_domain(data.website) if data.website else None
    if domain:
        existing = db.query(Company).filter(Company.normalized_domain == domain).first()
        if existing:
            raise HTTPException(
                status_code=409,
                detail=f"Company with domain '{domain}' already exists (id={existing.id})",
            )

    payload = data.model_dump()
    if domain:
        payload["normalized_domain"] = domain
    company = Company(**payload)
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


def _apply_company_filters(
    query,
    *,
    country: str | None = None,
    industry: str | None = None,
    min_score: int | None = None,
    max_score: int | None = None,
    qualification_status: str | None = None,
    service_type: str | None = None,
    campaign_id: int | None = None,
    search: str | None = None,
    stage: str | None = None,
    starred: bool | None = None,
    has: str | None = None,
    source: str | None = None,
):
    if stage:
        query = query.filter(Company.pipeline_stage == stage)
    if starred:
        query = query.filter(Company.starred.is_(True))
    if source:
        query = query.filter(Company.source == source)
    if has == "email":
        query = query.filter(Company.contact_email.isnot(None))
    elif has == "phone":
        query = query.filter(Company.contact_phone.isnot(None))
    elif has == "contact":
        query = query.filter(Company.contact_email.isnot(None) | Company.contact_phone.isnot(None))
    elif has == "no_website":
        query = query.filter(Company.website.is_(None))
    if country:
        query = query.filter(Company.country.ilike(f"%{country}%"))
    if industry:
        query = query.filter(Company.industry.ilike(f"%{industry}%"))
    if min_score is not None:
        query = query.filter(Company.lead_score >= min_score)
    if max_score is not None:
        query = query.filter(Company.lead_score <= max_score)
    if has == "disliked":
        query, has = query.filter(Company.taste == -1), None
    elif not search:
        query = query.filter(func.coalesce(Company.taste, 0) != -1)
    if qualification_status:
        query = query.filter(Company.qualification_status == qualification_status)
    if campaign_id is not None:
        query = query.filter(Company.discovery_run_id == campaign_id)
    if service_type:
        subq = (
            CompanyOpportunity.company_id
        )
        query = query.filter(
            Company.id.in_(
                query.session.query(subq).filter(CompanyOpportunity.service_type == service_type)
            )
        )
    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Company.name.ilike(term),
                Company.website.ilike(term),
                Company.industry.ilike(term),
                Company.business_summary.ilike(term),
                Company.outreach_angle.ilike(term),
                Company.country.ilike(term),
                Company.city.ilike(term),
            )
        )
    return query


@router.get("", response_model=list[CompanyResponse])
@router.get("/", response_model=list[CompanyResponse], include_in_schema=False)
def get_companies(
    skip: int = 0,
    limit: int = 100,
    country: str | None = None,
    industry: str | None = None,
    min_score: int | None = Query(default=None, ge=0, le=100),
    qualification_status: str | None = None,
    service_type: str | None = None,
    campaign_id: int | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
):
    if skip < 0 or limit < 1 or limit > 500:
        raise HTTPException(status_code=400, detail="Invalid pagination parameters")

    query = _apply_company_filters(
        db.query(Company),
        country=country,
        industry=industry,
        min_score=min_score,
        qualification_status=qualification_status,
        service_type=service_type,
        campaign_id=campaign_id,
        search=search,
    )
    return query.order_by(Company.lead_score.desc(), Company.id.desc()).offset(skip).limit(limit).all()


_SORTS = {
    "score": (Company.lead_score.desc(), Company.id.desc()),
    "newest": (Company.id.desc(),),
    "name": (func.lower(Company.name).asc(),),
}


def prospect_filters(
    country: str | None = None,
    industry: str | None = None,
    min_score: int | None = Query(default=None, ge=0, le=100),
    max_score: int | None = Query(default=None, ge=0, le=100),
    qualification_status: str | None = None,
    campaign_id: int | None = None,
    search: str | None = None,
    stage: str | None = None,
    starred: bool | None = None,
    has: str | None = None,
    source: str | None = None,
) -> dict:
    return dict(locals())


@router.get("/prospects", response_model=ProspectListResponse)
def list_prospects(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    sort: str = "score",
    filters: dict = Depends(prospect_filters),
    db: Session = Depends(get_db),
):
    query = _apply_company_filters(db.query(Company), **filters)
    total = query.count()
    companies = query.order_by(*_SORTS.get(sort, _SORTS["score"])).offset(skip).limit(limit).all()

    company_ids = [c.id for c in companies]
    opps_by_company: dict[int, list[CompanyOpportunity]] = {cid: [] for cid in company_ids}
    signals_by_company: dict[int, int] = {cid: 0 for cid in company_ids}

    if company_ids:
        for opp in db.query(CompanyOpportunity).filter(CompanyOpportunity.company_id.in_(company_ids)).all():
            opps_by_company[opp.company_id].append(opp)
        for cid, cnt in (
            db.query(BuyingSignal.company_id, func.count(BuyingSignal.id))
            .filter(BuyingSignal.company_id.in_(company_ids))
            .group_by(BuyingSignal.company_id)
            .all()
        ):
            signals_by_company[cid] = cnt

    items: list[ProspectListItem] = []
    for c in companies:
        c_opps = opps_by_company.get(c.id, [])
        services = sorted({o.service_type for o in c_opps if o.service_type})
        summary = c_opps[0].problem_identified if c_opps else None
        base = CompanyResponse.model_validate(c).model_dump()
        items.append(
            ProspectListItem(
                **base,
                opportunity_count=len(c_opps),
                opportunity_services=services,
                buying_signal_count=signals_by_company.get(c.id, 0),
                opportunity_summary=summary,
            )
        )

    return ProspectListResponse(total=total, prospects=items)


def _cell(value) -> str:
    """Spreadsheet apps run cells that start with these characters as formulas."""
    text = "" if value is None else str(value)
    if re.fullmatch(r"\+[\d\s().;+-]+", text):  # a phone number, not a formula
        return text
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/export.csv")
def export_csv(ids: str | None = None, sort: str = "score", filters: dict = Depends(prospect_filters),
               db: Session = Depends(get_db)):
    query = _apply_company_filters(db.query(Company), **filters)
    if ids:
        query = query.filter(Company.id.in_([int(i) for i in ids.split(",") if i.isdigit()]))
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["Name", "Score", "Grade", "Stage", "Website", "Email", "All emails", "Phone", "All phones", "City",
                  "Country", "Address", "Industry", "Why it matches", "Summary", "Suggested angle", "Social", "Source",
                  "Notes", "Found on", "Owner or manager", "Their role", "Their email", "Their LinkedIn"])
    people: dict[int, Lead] = {}
    for person in db.query(Lead).filter(Lead.source.in_(("hunter", "website"))).order_by(Lead.priority != "high", Lead.id):
        people.setdefault(person.company_id, person)
    for c in query.order_by(*_SORTS.get(sort, _SORTS["score"])):
        person = people.get(c.id)
        grade = {"do_not_pursue": "D"}.get(c.qualification_status, c.qualification_status)
        out.writerow([_cell(v) for v in (
            c.name, c.lead_score, grade, c.pipeline_stage, c.website, c.contact_email, "; ".join(c.emails or []),
            c.contact_phone, "; ".join(c.phones or []), c.city, c.country, c.address, c.industry, c.fit_reason,
            c.business_summary, c.outreach_angle, "; ".join((c.social_links or {}).values()), c.source, c.notes,
            c.created_at and c.created_at.date(),
            *((person.full_name, person.job_title, person.email, person.linkedin_url) if person else [""] * 4))])
    # The BOM makes Excel read accents and non-Latin names correctly.
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=clientbean-leads.csv"})


@router.post("/bulk")
def bulk(payload: BulkAction, actor: AuthenticatedActor = Depends(get_current_actor), db: Session = Depends(get_db)):
    query = db.query(Company).filter(Company.id.in_(payload.ids))
    if payload.action == "delete":
        n = query.delete(synchronize_session=False)
        record_audit_log(db, actor=actor.username, action="leads.deleted", resource_type="company", details={"count": n})
    elif payload.action == "stage":
        if not payload.stage:
            raise HTTPException(status_code=422, detail="Choose a stage")
        n = query.update({Company.pipeline_stage: payload.stage}, synchronize_session=False)
    else:
        n = query.update({Company.starred: payload.action == "star"}, synchronize_session=False)
    db.commit()
    return {"changed": n}


@router.patch("/{company_id}", response_model=CompanyResponse)
def update_company(company_id: int, payload: CompanyUpdate, db: Session = Depends(get_db)):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(company, key, value)
    db.commit()
    db.refresh(company)
    return company


@router.post("/{company_id}/site-check", response_model=CompanyResponse)
def run_site_check(company_id: int, db: Session = Depends(get_db)):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    if not company.website:
        raise HTTPException(status_code=400, detail="This lead has no website to check")
    try:
        company.site_check = sitecheck.check(company.website)
    except Exception:
        raise HTTPException(status_code=502, detail="Their website could not be reached")
    db.commit()
    db.refresh(company)
    return company


@router.get("/{company_id}/site-check.html")
def site_check_report(company_id: int, db: Session = Depends(get_db)):
    company = db.get(Company, company_id)
    if not company or not company.site_check:
        raise HTTPException(status_code=404, detail="Check the website first")
    return Response(sitecheck.report(company.name, company.site_check, notify.defaults(db)), media_type="text/html",
                    headers={"Content-Disposition": "attachment; filename=website-check.html",
                             "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})


@router.get("/{company_id}", response_model=CompanyDetailResponse)
def get_company(company_id: int, db: Session = Depends(get_db)):
    company = db.query(Company).filter(Company.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    latest_score = (
        db.query(CompanyScore)
        .filter(CompanyScore.company_id == company.id)
        .order_by(CompanyScore.scored_at.desc(), CompanyScore.id.desc())
        .first()
    )
    signals = (
        db.query(BuyingSignal)
        .filter(BuyingSignal.company_id == company.id)
        .order_by(BuyingSignal.id.desc())
        .all()
    )
    opportunities = (
        db.query(CompanyOpportunity)
        .filter(CompanyOpportunity.company_id == company.id)
        .order_by(CompanyOpportunity.id.desc())
        .all()
    )
    sources = (
        db.query(ResearchSource)
        .filter(ResearchSource.company_id == company.id)
        .order_by(ResearchSource.researched_at.desc(), ResearchSource.id.desc())
        .all()
    )
    leads = db.query(Lead).filter(Lead.company_id == company.id).order_by(Lead.id.desc()).all()
    drafts = db.query(EmailDraft).filter(EmailDraft.company_id == company.id).order_by(EmailDraft.id.desc()).all()

    base = CompanyResponse.model_validate(company).model_dump()
    return CompanyDetailResponse(
        **base,
        services_offered=company.services_offered or [],
        target_customers=company.target_customers or [],
        website_observations=company.website_observations or [],
        research_limitations=company.research_limitations or [],
        latest_score=latest_score,
        buying_signals=signals,
        opportunities=opportunities,
        research_sources=sources,
        leads=[
            {
                "id": l.id,
                "full_name": l.full_name,
                "job_title": l.job_title,
                "email": l.email,
                "phone": l.phone,
                "linkedin_url": l.linkedin_url,
                "source": l.source,
                "status": l.status,
                "priority": l.priority,
            }
            for l in leads
        ],
        email_drafts=[
            {
                "id": d.id,
                "subject": d.subject,
                "status": d.status,
                "recipient_email": d.recipient_email,
                "created_at": d.created_at,
                "approved_at": d.approved_at,
                "sent_at": d.sent_at,
            }
            for d in drafts
        ],
    )
