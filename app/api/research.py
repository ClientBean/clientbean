from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_actor
from app.models.entities import Company, DiscoveryRun, Lead
from app.services import discovery, hunter, search
from app.services.research import clean_emails
from app.services.url_security import normalize_domain
from app.services import taste
from app.services.planner import HuntSpec

router = APIRouter(prefix="/research", tags=["Research"], dependencies=[Depends(get_current_actor)])


@router.post("/company/{company_id}")
def research_company(company_id: int, db: Session = Depends(get_db)):
    """Read the company's website again and refresh its score."""
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    if not company.website:
        raise HTTPException(status_code=400, detail="This lead has no website to read")

    run = db.get(DiscoveryRun, company.discovery_run_id) if company.discovery_run_id else None
    spec = HuntSpec.from_campaign(run) if run else HuntSpec()
    spec.must_have = []
    spec.taste = taste.learn(db)
    cand = {
        "company_name": company.name, "website": company.website, "discovered_url": company.website,
        "normalized_domain": company.normalized_domain, "search_snippet": company.business_summary or "",
        "source": company.source, "source_ref": company.source_ref, "emails": company.emails or [],
        "phones": company.phones or [], "social": company.social_links or {}, "address": company.address,
        "city": company.city, "target_country": company.country, "target_place": company.city, "kind": company.industry,
        "map_match": company.source in ("openstreetmap", "google_places"),
    }
    result = discovery.qualify(spec, cand)
    if "skip" in result:
        raise HTTPException(status_code=422, detail=f"Not updated: {result['skip']}")
    if result["bundle"] is None:
        raise HTTPException(status_code=502, detail="The website could not be reached")
    discovery.save_company(db, company.discovery_run_id, result, company=company)
    return {"company_id": company.id, "score": result["score"], "ai_error": result["ai_error"]}


@router.post("/company/{company_id}/people")
def find_people(company_id: int, db: Session = Depends(get_db)):
    """Look up the owner and their email with Hunter."""
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    if not company.website:
        raise HTTPException(status_code=400, detail="This lead has no website to look up")
    if not hunter.configured():
        raise HTTPException(status_code=400, detail="Connect Hunter first, in Settings > Lead sources")
    if not hunter.ready():
        raise HTTPException(status_code=429, detail=f"Hunter: {search.last_error(hunter.ID) or 'paused, try again soon'}")
    domain = normalize_domain(company.website)
    known = [{"name": l.full_name, "title": l.job_title or ""} for l in
             db.query(Lead).filter(Lead.company_id == company_id, Lead.source == "website")]
    try:
        found = hunter.find_people(domain, known)
    except search.SearchError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    emails = clean_emails([*(company.emails or []), *found["emails"], *(p["email"] for p in found["people"] if p["email"])], domain)
    emails = discovery._owner_first(found["people"], emails)
    company.emails = emails
    company.contact_email = emails[0] if emails else company.contact_email
    discovery.save_people(db, company, found["people"])
    db.commit()
    return {"people": len(found["people"]), "emails": len(emails)}
