from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_actor
from app.models.entities import Lead
from app.schemas.lead import LeadCreate, LeadResponse, LeadUpdate

router = APIRouter(
    prefix="/leads",
    tags=["Leads"],
    dependencies=[Depends(get_current_actor)],
)


@router.post("", response_model=LeadResponse, status_code=201)
@router.post("/", response_model=LeadResponse, status_code=201, include_in_schema=False)
def create_lead(data: LeadCreate, db: Session = Depends(get_db)):
    lead = Lead(**data.model_dump())
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return lead


@router.get("", response_model=list[LeadResponse])
@router.get("/", response_model=list[LeadResponse], include_in_schema=False)
def get_leads(
    skip: int = 0,
    limit: int = 100,
    company_id: int | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
):
    if skip < 0 or limit < 1 or limit > 500:
        raise HTTPException(status_code=400, detail="Limit must be between 1 and 500")

    query = db.query(Lead)
    if company_id is not None:
        query = query.filter(Lead.company_id == company_id)
    if status:
        query = query.filter(Lead.status == status)
    return query.order_by(Lead.id.desc()).offset(skip).limit(limit).all()


@router.get("/{lead_id}", response_model=LeadResponse)
def get_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


@router.patch("/{lead_id}", response_model=LeadResponse)
def update_lead(lead_id: int, data: LeadUpdate, db: Session = Depends(get_db)):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(lead, key, value)

    db.commit()
    db.refresh(lead)
    return lead
