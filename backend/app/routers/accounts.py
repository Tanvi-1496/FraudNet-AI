from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, Customer, Feedback, FraudRing, RingMember, Transaction, User
from app.routers.transactions import tx_out
from app.security import audit, get_current_user, require_role
from app.utils import iso, not_found, paginate, require_engine
from fraudnet.explain.explainer import account_flow_summary
from fraudnet.graph.analytics import entity_subgraph
from fraudnet.graph.paths import trace_downstream

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


def acc_out(a: Account) -> dict:
    return {
        "account_id": a.account_id,
        "customer_id": a.customer_id,
        "account_type": a.account_type,
        "opened_at": iso(a.opened_at),
        "risk_score": round(a.risk_score, 4),
        "risk_tier": a.risk_tier,
        "model_scores": a.model_scores,
        "split": a.split,
        "data_source": a.data_source,
        "scored_at": iso(a.scored_at),
    }


def ring_summary(db: Session, account_id: str) -> dict | None:
    rm = db.scalars(select(RingMember).where(RingMember.account_id == account_id)).first()
    if not rm:
        return None
    r = db.get(FraudRing, rm.ring_id)
    return {"ring_id": r.ring_id, "status": r.status, "size": r.size, "score": r.score, "severity": r.severity, "typologies": r.evidence.get("typologies", {})}


@router.get("")
def list_accounts(
    q: str | None = None,
    tier: str | None = Query(None, pattern="^(low|medium|high|critical)$"),
    account_type: str | None = Query(None, pattern="^(personal|business)$"),
    sort: str = Query("risk_score", pattern="^(risk_score|opened_at|account_id)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = 1,
    page_size: int = 25,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Account)
    if q:
        stmt = stmt.where(or_(Account.account_id.ilike(f"%{q.strip()[:64]}%"), Account.customer_id.ilike(f"%{q.strip()[:64]}%")))
    if tier:
        stmt = stmt.where(Account.risk_tier == tier)
    if account_type:
        stmt = stmt.where(Account.account_type == account_type)
    col = getattr(Account, sort)
    stmt = stmt.order_by(col.desc() if order == "desc" else col.asc(), Account.account_id)
    rows, meta = paginate(db, stmt, page, page_size)
    return {"items": [acc_out(a) for a in rows], **meta}


@router.get("/{account_id}")
def account_profile(account_id: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    eng = require_engine()
    a = db.get(Account, account_id)
    if a is None:
        raise not_found("Account", account_id)
    cust = db.get(Customer, a.customer_id) if a.customer_id else None
    recent = db.scalars(
        select(Transaction)
        .where(or_(Transaction.src_account == account_id, Transaction.dst_account == account_id))
        .order_by(Transaction.timestamp.desc())
        .limit(40)
    ).all()
    day = func.date(Transaction.timestamp)
    timeline = db.execute(
        select(day, func.count(), func.sum(Transaction.amount), func.max(Transaction.risk_score))
        .where(or_(Transaction.src_account == account_id, Transaction.dst_account == account_id))
        .group_by(day)
        .order_by(day)
    ).all()
    fb = db.scalars(select(Feedback).where(Feedback.account_id == account_id).order_by(Feedback.created_at.desc())).all()
    feats = eng.result.features.loc[account_id].to_dict() if account_id in eng.result.features.index else {}
    return {
        **acc_out(a),
        "customer": {"customer_id": cust.customer_id, "name": cust.name, "segment": cust.segment, "kyc_score": cust.kyc_score, "joined_at": iso(cust.joined_at)}
        if cust
        else None,
        "flow": account_flow_summary(eng.tables, account_id),
        "ring": ring_summary(db, account_id),
        "timeline": [
            {"date": str(d), "transactions": int(n), "amount": round(float(v or 0), 2), "max_risk": round(float(r or 0), 4)} for d, n, v, r in timeline
        ],
        "recent_transactions": [tx_out(t, eng.tier) for t in recent],
        "feedback": [{"id": f.id, "label": f.label, "comment": f.comment, "created_at": iso(f.created_at), "model_score": f.model_score} for f in fb],
        "key_metrics": {k: round(float(v), 4) for k, v in feats.items()},
    }


@router.get("/{account_id}/explanation")
def explanation(
    account_id: str,
    model: str | None = Query(None, pattern="^(logistic_regression|random_forest|random_forest_graph|graphsage|gat)$"),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    eng = require_engine()
    try:
        return eng.explain(account_id, model, ring_summary(db, account_id))
    except KeyError:
        raise not_found("Account", account_id) from None


@router.get("/{account_id}/network")
def network(account_id: str, hops: int = Query(1, ge=0, le=2), entities: bool = True, _: User = Depends(get_current_user)):
    eng = require_engine()
    if account_id not in eng.risk.index:
        raise not_found("Account", account_id)
    return entity_subgraph(eng.tables, [account_id], eng.risk.to_dict(), include_entities=entities, expand_hops=hops, max_nodes=60)


@router.get("/{account_id}/trace")
def trace(account_id: str, depth: int = Query(3, ge=1, le=5), max_gap_hours: float = Query(72, gt=0, le=720), _: User = Depends(get_current_user)):
    eng = require_engine()
    if account_id not in eng.risk.index:
        raise not_found("Account", account_id)
    out = trace_downstream(eng.tables, account_id, depth=depth, max_gap_hours=max_gap_hours)
    for n in out["nodes"]:
        n["risk"] = round(float(eng.risk.get(n["id"], 0)), 4)
    return out


class FeedbackIn(BaseModel):
    label: str = Field(..., pattern="^(confirmed_fraud|false_positive)$")
    comment: str = Field("", max_length=2000)


@router.post("/{account_id}/feedback", status_code=201)
def feedback(account_id: str, body: FeedbackIn, request: Request, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    a = db.get(Account, account_id)
    if a is None:
        raise not_found("Account", account_id)
    if body.label == "false_positive" and a.risk_tier in ("low",):
        raise HTTPException(400, detail="Account is not flagged; nothing to mark as a false positive")
    f = Feedback(account_id=account_id, label=body.label, comment=body.comment, model_score=a.risk_score, user_id=user.id)
    db.add(f)
    audit(db, request, user, "analyst_feedback", "account", account_id, label=body.label)
    db.commit()
    return {"id": f.id, "label": f.label, "created_at": iso(f.created_at)}
