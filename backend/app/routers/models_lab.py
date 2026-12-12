"""Model comparison laboratory and drift monitoring."""

from __future__ import annotations

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Feedback, User
from app.security import get_current_user
from app.utils import not_found, require_engine
from fraudnet.features import FEATURE_DESCRIPTIONS

router = APIRouter(prefix="/api/models", tags=["models"])


@router.get("")
def models(_: User = Depends(get_current_user)):
    eng = require_engine()
    m = eng.predictor.metrics
    items = []
    for name, r in m["models"].items():
        items.append(
            {
                "name": name,
                "label": r["label"],
                "family": r["family"],
                "features": r["features"],
                "imbalance": r["imbalance"],
                "threshold": r["threshold"],
                "train_seconds": r["train_seconds"],
                "hyperparameters": r.get("hyperparameters"),
                "validation": {k: v for k, v in r["validation"].items() if k not in ("pr_curve", "roc_curve")},
                "test": r["test"],
                "feature_importance": r.get("feature_importance"),
                "training_history": r.get("training_history"),
                "search_space": r.get("search_space"),
            }
        )
    return {
        "run_id": m["run_id"],
        "created_at": m["created_at"],
        "data_is_synthetic": m.get("data_is_synthetic", True),
        "splits": m["splits"],
        "selection_rule": m["selection_rule"],
        "production_model": eng.settings["production_model"],
        "trained_production_model": m["production_model"],
        "ring_detection": m.get("ring_detection"),
        "config": m["config"],
        "data": m.get("data"),
        "models": items,
    }


def psi(ref: np.ndarray, cur: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index with quantile bins from the reference distribution."""
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    r = np.histogram(ref, edges)[0] / max(len(ref), 1)
    c = np.histogram(cur, edges)[0] / max(len(cur), 1)
    r, c = np.clip(r, 1e-4, None), np.clip(c, 1e-4, None)
    return float(np.sum((c - r) * np.log(c / r)))


@router.get("/drift")
def drift(_: User = Depends(get_current_user)):
    """Feature drift: training-snapshot distribution vs accounts active in the last 30 days of data."""
    eng = require_engine()
    ref = pd.read_csv(get_settings().artifact_dir / "train_reference.csv", index_col=0)
    tx = eng.tables.transactions
    end = tx["timestamp"].max()
    recent_ids = set(tx.loc[tx["timestamp"] >= end - pd.Timedelta(days=30), "src_account"].dropna())
    cur = eng.result.features.loc[eng.result.features.index.intersection(list(recent_ids))]
    rows = []
    for col in ref.columns:
        if col not in cur.columns:
            continue
        v = psi(ref[col].to_numpy(float), cur[col].to_numpy(float))
        rows.append(
            {
                "feature": col,
                "description": FEATURE_DESCRIPTIONS.get(col, col),
                "psi": round(v, 4),
                "status": "significant" if v >= 0.25 else "moderate" if v >= 0.1 else "stable",
                "reference_mean": round(float(ref[col].mean()), 4),
                "current_mean": round(float(cur[col].mean()), 4),
            }
        )
    rows.sort(key=lambda r: -r["psi"])
    return {
        "reference_accounts": int(len(ref)),
        "current_accounts": int(len(cur)),
        "window_days": 30,
        "features": rows,
        "rule": "PSI < 0.1 stable, 0.1-0.25 moderate, >= 0.25 significant drift",
        "note": "Some drift is expected: reference accounts have up to 100 days of history, recent accounts are scored on their full history.",
    }


@router.get("/feedback-summary")
def feedback_summary(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Feedback.label, func.count()).group_by(Feedback.label)).all()
    return {"counts": {k: int(v) for k, v in rows}, "note": "Analyst feedback is stored for the next retraining cycle; it does not change scores immediately."}


@router.get("/{name}")
def model_detail(name: str, _: User = Depends(get_current_user)):
    eng = require_engine()
    m = eng.predictor.metrics["models"].get(name)
    if m is None:
        raise not_found("Model", name)
    return m
