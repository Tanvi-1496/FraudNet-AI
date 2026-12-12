"""Dashboard aggregates - every number is computed from the database at request time."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.engine import engine
from app.models import Account, Alert, FraudRing, Transaction, User
from app.security import get_current_user
from app.utils import iso

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/summary")
def summary(days: int = 90, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    days = min(max(days, 7), 365)
    susp = engine.settings.get("alert_threshold", 0.6)
    n_tx, tx_value, n_susp, susp_value = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(Transaction.amount), 0),
            func.coalesce(func.sum(case((Transaction.risk_score >= susp, 1), else_=0)), 0),
            func.coalesce(func.sum(case((Transaction.risk_score >= susp, Transaction.amount), else_=0)), 0),
        )
    ).one()
    n_acc = db.scalar(select(func.count()).select_from(Account))
    tiers = dict(db.execute(select(Account.risk_tier, func.count()).group_by(Account.risk_tier)).all())
    n_rings = db.scalar(select(func.count()).select_from(FraudRing).where(FraudRing.status == "ring"))
    ring_value = db.scalar(select(func.coalesce(func.sum(FraudRing.suspicious_value), 0)).where(FraudRing.status == "ring"))
    open_alerts = db.scalar(select(func.count()).select_from(Alert).where(Alert.status.in_(["new", "acknowledged", "escalated"])))

    # risk distribution: 10 equal-width bins of account risk
    b = func.min(func.floor(Account.risk_score * 10), 9)
    bins = dict(db.execute(select(b, func.count()).group_by(b)).all())
    distribution = [{"bin": f"{i * 10}-{i * 10 + 10}%", "accounts": int(bins.get(i, 0) or bins.get(float(i), 0))} for i in range(10)]

    # daily trend over the last `days` days of data
    last = db.scalar(select(func.max(Transaction.timestamp)))
    trend = []
    if last:
        since = last - timedelta(days=days)
        day = func.date(Transaction.timestamp)
        rows = db.execute(
            select(
                day,
                func.count(),
                func.sum(case((Transaction.risk_score >= susp, 1), else_=0)),
                func.sum(case((Transaction.risk_score >= susp, Transaction.amount), else_=0)),
                func.sum(Transaction.amount),
            )
            .where(Transaction.timestamp >= since)
            .group_by(day)
            .order_by(day)
        ).all()
        trend = [
            {"date": str(d), "transactions": int(n), "suspicious": int(s or 0), "suspicious_value": round(float(sv or 0), 2), "value": round(float(v or 0), 2)}
            for d, n, s, sv, v in rows
        ]

    by_type = [
        {"type": t, "count": int(c), "suspicious": int(s or 0)}
        for t, c, s in db.execute(
            select(Transaction.tx_type, func.count(), func.sum(case((Transaction.risk_score >= susp, 1), else_=0))).group_by(Transaction.tx_type)
        ).all()
    ]

    top_accounts = db.scalars(select(Account).order_by(Account.risk_score.desc()).limit(8)).all()
    recent = db.scalars(select(Alert).order_by(Alert.created_at.desc(), Alert.id.desc()).limit(8)).all()
    rings = db.scalars(select(FraudRing).where(FraudRing.status == "ring").order_by(FraudRing.score.desc()).limit(5)).all()

    model = None
    if engine.predictor:
        prod = engine.settings["production_model"]
        m = engine.predictor.metrics["models"][prod]
        model = {
            "name": prod,
            "label": m["label"],
            "test": {k: m["test"][k] for k in ("precision", "recall", "f1", "pr_auc", "roc_auc")},
            "comparison": [
                {"name": n, "label": r["label"], "pr_auc": r["test"]["pr_auc"], "recall": r["test"]["recall"]}
                for n, r in engine.predictor.metrics["models"].items()
            ],
        }

    return {
        "data_is_synthetic": True,
        "kpis": {
            "transactions": int(n_tx),
            "transaction_value": round(float(tx_value), 2),
            "accounts": int(n_acc),
            "suspicious_transactions": int(n_susp),
            "suspicious_value": round(float(susp_value), 2),
            "fraud_rings": int(n_rings),
            "ring_value": round(float(ring_value or 0), 2),
            "open_alerts": int(open_alerts),
            "high_risk_accounts": int(tiers.get("high", 0) + tiers.get("critical", 0)),
            "suspicious_threshold": susp,
        },
        "risk_tiers": {k: int(tiers.get(k, 0)) for k in ("low", "medium", "high", "critical")},
        "risk_distribution": distribution,
        "trend": trend,
        "by_type": by_type,
        "top_accounts": [
            {"account_id": a.account_id, "risk_score": round(a.risk_score, 4), "risk_tier": a.risk_tier, "account_type": a.account_type} for a in top_accounts
        ],
        "recent_alerts": [
            {
                "id": a.id,
                "title": a.title,
                "severity": a.severity,
                "status": a.status,
                "alert_type": a.alert_type,
                "created_at": iso(a.created_at),
                "account_id": a.account_id,
                "ring_id": a.ring_id,
            }
            for a in recent
        ],
        "top_rings": [
            {"ring_id": r.ring_id, "score": r.score, "size": r.size, "severity": r.severity, "suspicious_value": r.suspicious_value, "typologies": r.typologies}
            for r in rings
        ],
        "model": model,
    }
