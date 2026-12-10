from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    AuthenticatedActor, client_ip, discovery_rate_limiter, get_current_actor, record_audit_log,
)
from app.models.entities import Company, CompanyOpportunity, DemandPost, DiscoveryRun, RunEvent
from app.schemas.campaign import (
    CampaignCreate, CampaignListResponse, CampaignResponse, CampaignUpdate, EventOut, ParseRequest,
)
from app.services import discovery, planner

router = APIRouter(prefix="/campaigns", tags=["Hunts"], dependencies=[Depends(get_current_actor)])


def _get(db: Session, campaign_id: int) -> DiscoveryRun:
    run = db.get(DiscoveryRun, campaign_id)
    if not run:
        raise HTTPException(status_code=404, detail="Hunt not found")
    return run


def _audit(db, request, actor, action, run_id, **details):
    record_audit_log(db, actor=actor.username, action=action, resource_type="hunt", resource_id=run_id,
                     details=details, ip_address=client_ip(request))
    db.commit()


def _launch(db: Session, run_id: int, actor: AuthenticatedActor) -> DiscoveryRun:
    discovery_rate_limiter.check(f"run:{actor.username}")
    try:
        return discovery.launch_campaign_background(db, run_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/parse")
def parse_hunt(payload: ParseRequest):
    """Turn a plain-English request into hunt settings the user can review."""
    return planner.parse_request(payload.text)


@router.post("", response_model=CampaignResponse, status_code=201)
@router.post("/", response_model=CampaignResponse, status_code=201, include_in_schema=False)
def create_campaign(payload: CampaignCreate, request: Request,
                    actor: AuthenticatedActor = Depends(get_current_actor), db: Session = Depends(get_db)):
    if "businesses" in payload.hunt_modes and not (payload.custom_keywords or payload.target_industries or payload.audience.strip()):
        raise HTTPException(status_code=422, detail="Say what kind of client you want to find.")
    data = payload.model_dump(exclude={"start"})
    run = DiscoveryRun(**data, status="pending", current_stage="pending")
    db.add(run)
    db.commit()
    db.refresh(run)
    _audit(db, request, actor, "hunt.created", run.id, name=run.campaign_name)
    if payload.start:
        run = _launch(db, run.id, actor)
    return run


@router.get("", response_model=CampaignListResponse)
@router.get("/", response_model=CampaignListResponse, include_in_schema=False)
def list_campaigns(skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), status: str | None = None,
                   db: Session = Depends(get_db)):
    query = db.query(DiscoveryRun)
    if status:
        query = query.filter(DiscoveryRun.status == status)
    return {"total": query.count(),
            "campaigns": query.order_by(DiscoveryRun.id.desc()).offset(skip).limit(limit).all()}


@router.get("/events", response_model=list[EventOut])
def all_events(after: int = 0, limit: int = Query(60, ge=1, le=300), db: Session = Depends(get_db)):
    """Newest activity across every hunt, oldest first."""
    rows = db.query(RunEvent).filter(RunEvent.id > after).order_by(RunEvent.id.desc()).limit(limit).all()
    return rows[::-1]


@router.get("/{campaign_id}", response_model=CampaignResponse)
@router.get("/{campaign_id}/progress", response_model=CampaignResponse)
def get_campaign(campaign_id: int, db: Session = Depends(get_db)):
    return _get(db, campaign_id)


@router.get("/{campaign_id}/events", response_model=list[EventOut])
def get_events(campaign_id: int, after: int = 0, limit: int = Query(120, ge=1, le=400), db: Session = Depends(get_db)):
    rows = (db.query(RunEvent).filter(RunEvent.run_id == campaign_id, RunEvent.id > after)
            .order_by(RunEvent.id.desc()).limit(limit).all())
    return rows[::-1]


@router.patch("/{campaign_id}", response_model=CampaignResponse)
def update_campaign(campaign_id: int, payload: CampaignUpdate, db: Session = Depends(get_db)):
    run = _get(db, campaign_id)
    changes = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    for key, value in changes.items():
        setattr(run, key, value)
    # Changing the target makes old searches worth repeating.
    if changes.keys() & {"custom_keywords", "target_industries", "target_locations", "target_countries", "audience", "client_needs"}:
        run.queries_executed = []
    if "continuous" in changes or "interval_minutes" in changes:
        if not run.continuous:
            run.next_run_at = None
        elif run.status in ("completed", "failed", "paused"):
            if run.status == "paused":
                run.status = "completed"
            run.next_run_at = discovery.utcnow()
    db.commit()
    db.refresh(run)
    return run


@router.post("/{campaign_id}/run", response_model=CampaignResponse, status_code=202)
@router.post("/{campaign_id}/retry", response_model=CampaignResponse, status_code=202, include_in_schema=False)
def run_campaign(campaign_id: int, request: Request, actor: AuthenticatedActor = Depends(get_current_actor),
                 db: Session = Depends(get_db)):
    run = _launch(db, campaign_id, actor)
    _audit(db, request, actor, "hunt.started", run.id)
    return run


@router.post("/{campaign_id}/stop", response_model=CampaignResponse)
def stop_campaign(campaign_id: int, request: Request, actor: AuthenticatedActor = Depends(get_current_actor),
                  db: Session = Depends(get_db)):
    _get(db, campaign_id)
    run = discovery.stop_run(db, campaign_id)
    _audit(db, request, actor, "hunt.stopped", run.id)
    return run


@router.delete("/{campaign_id}")
def delete_campaign(campaign_id: int, request: Request, with_leads: bool = False,
                    actor: AuthenticatedActor = Depends(get_current_actor), db: Session = Depends(get_db)):
    run = _get(db, campaign_id)
    if campaign_id in discovery.active_ids():
        raise HTTPException(status_code=409, detail="Stop the hunt before deleting it")
    ids = db.query(Company.id).filter(Company.discovery_run_id == campaign_id)
    if with_leads:
        # Leads the user has started working on are always kept.
        ids = [i for (i,) in ids.filter(Company.pipeline_stage == "new", Company.starred.isnot(True))]
        for i in range(0, len(ids), 400):
            chunk = ids[i : i + 400]
            db.query(CompanyOpportunity).filter(CompanyOpportunity.company_id.in_(chunk)).delete(synchronize_session=False)
            db.query(Company).filter(Company.id.in_(chunk)).delete(synchronize_session=False)
        db.query(DemandPost).filter(DemandPost.discovery_run_id == campaign_id, DemandPost.status == "new").delete(synchronize_session=False)
    db.query(RunEvent).filter(RunEvent.run_id == campaign_id).delete(synchronize_session=False)
    db.delete(run)
    db.commit()
    _audit(db, request, actor, "hunt.deleted", campaign_id)
    return {"message": "Hunt deleted"}
