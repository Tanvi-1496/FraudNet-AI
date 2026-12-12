from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, FraudRing, RingMember, Transaction, User
from app.routers.transactions import tx_out
from app.security import audit, get_current_user, require_role
from app.utils import csv_response, iso, not_found, require_engine
from fraudnet.graph.analytics import entity_subgraph
from fraudnet.rings.detector import LIMITATIONS, TYPOLOGY_LABELS, TYPOLOGY_WEIGHTS, ring_links

router = APIRouter(prefix="/api/rings", tags=["rings"])


def ring_out(r: FraudRing) -> dict:
    ev = r.evidence or {}
    return {
        "ring_id": r.ring_id,
        "status": r.status,
        "severity": r.severity,
        "score": r.score,
        "size": r.size,
        "suspicious_transactions": r.suspicious_transactions,
        "suspicious_value": r.suspicious_value,
        "mean_member_risk": r.mean_member_risk,
        "typologies": r.typologies,
        "typology_labels": [TYPOLOGY_LABELS.get(t, t) for t in r.typologies],
        "first_seen": iso(r.first_seen),
        "last_seen": iso(r.last_seen),
        "detected_at": iso(r.detected_at),
        "review_status": r.review_status,
        "internal_transfers": ev.get("internal_transfers"),
        "pattern_strength": ev.get("pattern_strength"),
        "internal_density": ev.get("internal_density"),
    }


@router.get("")
def list_rings(
    status: str | None = Query("ring", pattern="^(ring|watchlist|all)$"),
    severity: str | None = Query(None, pattern="^(low|medium|high|critical)$"),
    review_status: str | None = Query(None, pattern="^(open|investigating|confirmed|dismissed)$"),
    typology: str | None = None,
    sort: str = Query("score", pattern="^(score|size|suspicious_value|last_seen)$"),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(FraudRing)
    if status and status != "all":
        stmt = stmt.where(FraudRing.status == status)
    if severity:
        stmt = stmt.where(FraudRing.severity == severity)
    if review_status:
        stmt = stmt.where(FraudRing.review_status == review_status)
    rows = db.scalars(stmt.order_by(getattr(FraudRing, sort).desc())).all()
    if typology:
        rows = [r for r in rows if typology in r.typologies]
    return {
        "items": [ring_out(r) for r in rows],
        "total": len(rows),
        "typologies": [{"code": k, "label": v, "weight": TYPOLOGY_WEIGHTS[k]} for k, v in TYPOLOGY_LABELS.items()],
        "limitations": LIMITATIONS,
    }


@router.get("/links")
def links(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Ring-to-ring relationships (shared infrastructure or money moving between rings)."""
    eng = require_engine()
    rings = db.scalars(select(FraudRing).where(FraudRing.status == "ring")).all()
    groups = [{"ring_id": r.ring_id, "members": db.scalars(select(RingMember.account_id).where(RingMember.ring_id == r.ring_id)).all()} for r in rings]
    with eng.lock:
        found = ring_links(eng.tables, groups, eng.predictor.max_entity_degree)
    return {"rings": [{"ring_id": r.ring_id, "score": r.score, "size": r.size, "severity": r.severity} for r in rings], "links": found}


@router.get("/export.csv")
def export(request: Request, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    rows = []
    for r in db.scalars(select(FraudRing).order_by(FraudRing.score.desc())):
        members = db.scalars(select(RingMember.account_id).where(RingMember.ring_id == r.ring_id)).all()
        rows.append(
            {
                "ring_id": r.ring_id,
                "status": r.status,
                "severity": r.severity,
                "score": r.score,
                "size": r.size,
                "suspicious_transactions": r.suspicious_transactions,
                "suspicious_value": r.suspicious_value,
                "typologies": "; ".join(TYPOLOGY_LABELS.get(t, t) for t in r.typologies),
                "members": " ".join(members),
                "first_seen": iso(r.first_seen),
                "last_seen": iso(r.last_seen),
                "review_status": r.review_status,
            }
        )
    audit(db, request, user, "export_rings", rows=len(rows))
    db.commit()
    return csv_response(rows, "fraudnet_rings.csv")


@router.post("/detect")
def rerun(request: Request, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    eng = require_engine()
    out = eng.run_ring_detection(db)
    audit(db, request, user, "ring_detection_run", **out)
    db.commit()
    return out


@router.get("/{ring_id}")
def ring_detail(ring_id: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    eng = require_engine()
    r = db.get(FraudRing, ring_id)
    if r is None:
        raise not_found("Ring", ring_id)
    members = db.scalars(select(RingMember).where(RingMember.ring_id == ring_id).order_by(RingMember.risk_score.desc())).all()
    accs = {a.account_id: a for a in db.scalars(select(Account).where(Account.account_id.in_([m.account_id for m in members])))}
    ids = (r.evidence or {}).get("suspicious_transaction_ids", [])[:150]
    txs = db.scalars(select(Transaction).where(Transaction.transaction_id.in_(ids)).order_by(Transaction.timestamp)).all() if ids else []
    member_ids = [m.account_id for m in members]
    net = entity_subgraph(eng.tables, member_ids, eng.risk.to_dict(), include_entities=True, max_nodes=80)
    ev = {k: v for k, v in (r.evidence or {}).items() if k not in ("suspicious_transaction_ids",)}
    return {
        **ring_out(r),
        "members": [
            {
                "account_id": m.account_id,
                "risk_score": round(accs[m.account_id].risk_score, 4) if m.account_id in accs else m.risk_score,
                "risk_tier": accs[m.account_id].risk_tier if m.account_id in accs else None,
                "account_type": accs[m.account_id].account_type if m.account_id in accs else None,
                "opened_at": iso(accs[m.account_id].opened_at) if m.account_id in accs else None,
            }
            for m in members
        ],
        "evidence": ev,
        "transactions": [tx_out(t, eng.tier) for t in txs],
        "network": net,
        "limitations": LIMITATIONS,
    }


class RingReview(BaseModel):
    review_status: str = Field(..., pattern="^(open|investigating|confirmed|dismissed)$")


@router.patch("/{ring_id}")
def review(ring_id: str, body: RingReview, request: Request, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    r = db.get(FraudRing, ring_id)
    if r is None:
        raise not_found("Ring", ring_id)
    old = r.review_status
    r.review_status = body.review_status
    audit(db, request, user, "ring_review", "ring", ring_id, old=old, new=body.review_status)
    db.commit()
    return ring_out(r)
