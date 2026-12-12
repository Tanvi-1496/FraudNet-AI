from __future__ import annotations

import platform

import sklearn
import torch
import torch_geometric
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db import get_db
from app.engine import engine
from app.models import Account, Alert, AuditLog, Case, FraudRing, Transaction, User
from app.security import audit, get_current_user, require_role
from app.utils import iso, paginate, require_engine

router = APIRouter(tags=["system"])


@router.get("/api/health")
def health(db: Session = Depends(get_db)):
    """Liveness/readiness probe (no auth). Status 200 even while models load."""
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "engine_ready": engine.ready}


@router.get("/api/system/status")
def status(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    counts = {
        name: int(db.scalar(select(func.count()).select_from(m)))
        for name, m in (("accounts", Account), ("transactions", Transaction), ("rings", FraudRing), ("alerts", Alert), ("cases", Case), ("users", User))
    }
    dialect = db.get_bind().dialect.name
    m = engine.predictor.metrics if engine.predictor else {}
    return {
        "engine_ready": engine.ready,
        "engine_loaded_at": iso(engine.loaded_at),
        "last_batch": engine.last_batch,
        "database": dialect,
        "counts": counts,
        "model_run": {"run_id": m.get("run_id"), "created_at": m.get("created_at"), "training_seconds": m.get("seconds")},
        "versions": {
            "python": platform.python_version(),
            "torch": torch.__version__,
            "torch_geometric": torch_geometric.__version__,
            "scikit_learn": sklearn.__version__,
        },
        "processing_mode": "Near-real-time micro-batch scoring (no streaming broker)",
    }


@router.get("/api/settings")
def get_settings_(_: User = Depends(get_current_user)):
    eng = require_engine()
    return {"settings": eng.settings, "models": {n: {"label": r["label"], "threshold": r["threshold"]} for n, r in eng.predictor.metrics["models"].items()}}


class SettingsIn(BaseModel):
    production_model: str | None = Field(None, pattern="^(logistic_regression|random_forest|random_forest_graph|graphsage|gat)$")
    high_threshold: float | None = Field(None, gt=0, lt=1)
    critical_threshold: float | None = Field(None, gt=0, lt=1)
    alert_threshold: float | None = Field(None, gt=0, lt=1)
    ring_candidate_threshold: float | None = Field(None, gt=0, lt=1)
    ring_score_threshold: float | None = Field(None, gt=0, le=100)


@router.put("/api/settings")
def put_settings(body: SettingsIn, request: Request, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    eng = require_engine()
    values = body.model_dump(exclude_none=True)
    merged = {**eng.settings, **values}
    if merged["critical_threshold"] <= merged["high_threshold"] and "production_model" not in values:
        raise HTTPException(400, detail="critical_threshold must be greater than high_threshold")
    saved = eng.save_settings(db, values)
    audit(db, request, user, "settings_updated", "settings", "risk", **values)
    db.commit()
    return {"settings": saved}


@router.get("/api/audit")
def audit_log(action: str | None = None, page: int = 1, page_size: int = 50, _: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    rows, meta = paginate(db, stmt.order_by(AuditLog.timestamp.desc(), AuditLog.id.desc()), page, page_size)
    return {
        "items": [
            {
                "id": r.id,
                "timestamp": iso(r.timestamp),
                "user": r.user_email,
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "details": r.details,
                "ip_address": r.ip_address,
            }
            for r in rows
        ],
        **meta,
    }
