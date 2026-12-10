from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_actor
from app.models.entities import DemandPost

router = APIRouter(prefix="/demand", tags=["Live requests"], dependencies=[Depends(get_current_actor)])


class PostOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    discovery_run_id: int | None = None
    source: str | None = None
    url: str
    title: str | None = None
    body: str | None = None
    author: str | None = None
    budget: str | None = None
    location: str | None = None
    posted_at: datetime | None = None
    match_score: int | None = 0
    match_reason: str | None = None
    status: str | None = "new"
    created_at: datetime | None = None


class PostUpdate(BaseModel):
    status: Literal["new", "saved", "contacted", "hidden"]


@router.get("")
def list_posts(status: str | None = None, source: str | None = None, campaign_id: int | None = None,
               search: str | None = None, skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
               db: Session = Depends(get_db)):
    q = db.query(DemandPost)
    q = q.filter(DemandPost.status == status) if status else q.filter(DemandPost.status != "hidden")
    if source:
        q = q.filter(DemandPost.source == source)
    if campaign_id:
        q = q.filter(DemandPost.discovery_run_id == campaign_id)
    if search:
        q = q.filter(or_(DemandPost.title.ilike(f"%{search}%"), DemandPost.body.ilike(f"%{search}%")))
    rows = q.order_by(DemandPost.match_score.desc(), DemandPost.id.desc()).offset(skip).limit(limit).all()
    sources = [s for (s,) in db.query(DemandPost.source).distinct().order_by(DemandPost.source)]
    return {"total": q.count(), "sources": sources, "posts": [PostOut.model_validate(r) for r in rows]}


@router.patch("/{post_id}", response_model=PostOut)
def update_post(post_id: int, payload: PostUpdate, db: Session = Depends(get_db)):
    post = db.get(DemandPost, post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    post.status = payload.status
    db.commit()
    db.refresh(post)
    return post
