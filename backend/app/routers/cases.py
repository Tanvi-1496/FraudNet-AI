"""Investigation case management."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, Alert, Case, CaseNote, FraudRing, User
from app.security import audit, get_current_user, require_role
from app.utils import iso, not_found, paginate

router = APIRouter(prefix="/api/cases", tags=["cases"])


def case_out(c: Case, users: dict[int, str] | None = None, notes: bool = False) -> dict:
    users = users or {}
    out = {
        "id": c.id,
        "title": c.title,
        "description": c.description,
        "status": c.status,
        "priority": c.priority,
        "account_id": c.account_id,
        "ring_id": c.ring_id,
        "alert_id": c.alert_id,
        "resolution": c.resolution,
        "created_by": users.get(c.created_by),
        "assigned_to": c.assigned_to,
        "assignee": users.get(c.assigned_to),
        "created_at": iso(c.created_at),
        "updated_at": iso(c.updated_at),
    }
    if notes:
        out["notes"] = [{"id": n.id, "body": n.body, "author": users.get(n.author_id), "created_at": iso(n.created_at)} for n in c.notes]
    return out


def _users(db: Session) -> dict[int, str]:
    return {u.id: u.full_name for u in db.scalars(select(User))}


class CaseIn(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field("", max_length=5000)
    priority: str = Field("medium", pattern="^(low|medium|high|critical)$")
    account_id: str | None = Field(None, max_length=64)
    ring_id: str | None = Field(None, max_length=32)
    alert_id: int | None = None
    assigned_to: int | None = None


class CaseUpdate(BaseModel):
    status: str | None = Field(None, pattern="^(open|in_progress|closed)$")
    priority: str | None = Field(None, pattern="^(low|medium|high|critical)$")
    assigned_to: int | None = None
    resolution: str | None = Field(None, pattern="^(confirmed_fraud|false_positive|inconclusive)$")


class NoteIn(BaseModel):
    body: str = Field(..., min_length=1, max_length=5000)


@router.get("")
def list_cases(
    status: str | None = Query(None, pattern="^(open|in_progress|closed)$"),
    page: int = 1,
    page_size: int = 25,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Case)
    if status:
        stmt = stmt.where(Case.status == status)
    rows, meta = paginate(db, stmt.order_by(Case.updated_at.desc()), page, page_size)
    users = _users(db)
    counts = dict(db.execute(select(Case.status, func.count()).group_by(Case.status)).all())
    return {"items": [case_out(c, users) for c in rows], "counts": counts, **meta}


@router.post("", status_code=201)
def create_case(body: CaseIn, request: Request, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    if body.account_id and db.get(Account, body.account_id) is None:
        raise HTTPException(404, detail="Account not found")
    if body.ring_id and db.get(FraudRing, body.ring_id) is None:
        raise HTTPException(404, detail="Ring not found")
    if body.alert_id:
        alert = db.get(Alert, body.alert_id)
        if alert is None:
            raise HTTPException(404, detail="Alert not found")
        if alert.status == "new":
            alert.status = "escalated"
    c = Case(**body.model_dump(), created_by=user.id)
    db.add(c)
    db.flush()
    audit(db, request, user, "case_created", "case", str(c.id), title=body.title)
    db.commit()
    return case_out(c, _users(db), notes=True)


@router.get("/{case_id}")
def get_case(case_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.get(Case, case_id)
    if c is None:
        raise not_found("Case", str(case_id))
    return case_out(c, _users(db), notes=True)


@router.patch("/{case_id}")
def update_case(case_id: int, body: CaseUpdate, request: Request, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    c = db.get(Case, case_id)
    if c is None:
        raise not_found("Case", str(case_id))
    changes = body.model_dump(exclude_none=True)
    if changes.get("status") == "closed" and not (changes.get("resolution") or c.resolution):
        raise HTTPException(400, detail="A resolution is required to close a case")
    for k, v in changes.items():
        setattr(c, k, v)
    audit(db, request, user, "case_updated", "case", str(case_id), **changes)
    db.commit()
    return case_out(c, _users(db), notes=True)


@router.post("/{case_id}/notes", status_code=201)
def add_note(case_id: int, body: NoteIn, request: Request, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    c = db.get(Case, case_id)
    if c is None:
        raise not_found("Case", str(case_id))
    c.notes.append(CaseNote(body=body.body, author_id=user.id))
    c.updated_at = func.now()
    audit(db, request, user, "case_note", "case", str(case_id))
    db.commit()
    db.refresh(c)
    return case_out(c, _users(db), notes=True)
