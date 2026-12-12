from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Alert, User
from app.security import audit, get_current_user, require_role
from app.utils import csv_response, iso, not_found, paginate

router = APIRouter(prefix="/api/alerts", tags=["alerts"])
STATUSES = "^(new|acknowledged|escalated|resolved|false_positive)$"


def alert_out(a: Alert) -> dict:
    return {
        "id": a.id,
        "created_at": iso(a.created_at),
        "updated_at": iso(a.updated_at),
        "alert_type": a.alert_type,
        "severity": a.severity,
        "title": a.title,
        "description": a.description,
        "risk_score": round(a.risk_score, 4),
        "transaction_id": a.transaction_id,
        "account_id": a.account_id,
        "ring_id": a.ring_id,
        "status": a.status,
        "assigned_to": a.assigned_to,
        "source": a.source,
    }


def _filtered(status, severity, alert_type, source, q):
    stmt = select(Alert)
    if status == "open":
        stmt = stmt.where(Alert.status.in_(["new", "acknowledged", "escalated"]))
    elif status:
        stmt = stmt.where(Alert.status == status)
    if severity:
        stmt = stmt.where(Alert.severity == severity)
    if alert_type:
        stmt = stmt.where(Alert.alert_type == alert_type)
    if source:
        stmt = stmt.where(Alert.source == source)
    if q:
        like = f"%{q.strip()[:64]}%"
        stmt = stmt.where(Alert.title.ilike(like) | Alert.account_id.ilike(like))
    return stmt


@router.get("")
def list_alerts(
    status: str | None = Query(None, pattern="^(open|new|acknowledged|escalated|resolved|false_positive)$"),
    severity: str | None = Query(None, pattern="^(low|medium|high|critical)$"),
    alert_type: str | None = Query(None, pattern="^(transaction|account|ring)$"),
    source: str | None = Query(None, pattern="^(batch|live)$"),
    q: str | None = None,
    page: int = 1,
    page_size: int = 25,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = _filtered(status, severity, alert_type, source, q).order_by(Alert.created_at.desc(), Alert.id.desc())
    rows, meta = paginate(db, stmt, page, page_size)
    return {"items": [alert_out(a) for a in rows], **meta}


@router.get("/stats")
def alert_stats(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    by_status = dict(db.execute(select(Alert.status, func.count()).group_by(Alert.status)).all())
    by_sev = dict(db.execute(select(Alert.severity, func.count()).where(Alert.status.in_(["new", "acknowledged", "escalated"])).group_by(Alert.severity)).all())
    by_type = dict(db.execute(select(Alert.alert_type, func.count()).group_by(Alert.alert_type)).all())
    day = func.date(Alert.created_at)
    daily = db.execute(select(day, func.count()).group_by(day).order_by(day.desc()).limit(30)).all()
    return {"by_status": by_status, "open_by_severity": by_sev, "by_type": by_type, "daily": [{"date": str(d), "alerts": int(c)} for d, c in reversed(daily)]}


@router.get("/export.csv")
def export(status: str | None = None, request: Request = None, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    rows = [alert_out(a) for a in db.scalars(_filtered(status, None, None, None, None).order_by(Alert.created_at.desc()).limit(10_000))]
    audit(db, request, user, "export_alerts", rows=len(rows))
    db.commit()
    return csv_response(rows, "fraudnet_alerts.csv")


class AlertUpdate(BaseModel):
    status: str | None = Field(None, pattern=STATUSES)
    assigned_to: int | None = None


@router.patch("/{alert_id}")
def update_alert(alert_id: int, body: AlertUpdate, request: Request, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    a = db.get(Alert, alert_id)
    if a is None:
        raise not_found("Alert", str(alert_id))
    changes = {}
    if body.status and body.status != a.status:
        changes["status"] = [a.status, body.status]
        a.status = body.status
    if body.assigned_to is not None and db.get(User, body.assigned_to):
        changes["assigned_to"] = [a.assigned_to, body.assigned_to]
        a.assigned_to = body.assigned_to
    audit(db, request, user, "alert_updated", "alert", str(alert_id), **changes)
    db.commit()
    return alert_out(a)
