"""Bootstrap an empty deployment: data -> models -> scores -> rings -> alerts -> users.

    python -m app.cli bootstrap [--retrain] [--force]

Idempotent: if the database already holds accounts it only (re)creates missing users,
unless ``--force`` is given (drops and reloads all data).
"""

from __future__ import annotations

import json
import logging
import time

import pandas as pd
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import Base
from app.db import engine as db_engine
from app.engine import load_tables, write_rings
from app.models import Account, Alert, AppSetting, Customer, Device, IPAddress, Merchant, ModelRun, Transaction, User, utcnow
from app.security import hash_password
from fraudnet.config import DEFAULT_CONFIG
from fraudnet.data.synthetic import generate
from fraudnet.features import Tables
from fraudnet.pipeline import ring_evaluation
from fraudnet.rings.detector import detect_rings
from fraudnet.scoring import Predictor, artifacts_complete, risk_tier, score_transactions
from fraudnet.training.train import first_activity, train_all

log = logging.getLogger("fraudnet.bootstrap")


def _chunks(rows: list[dict], n: int = 5000):
    for i in range(0, len(rows), n):
        yield rows[i : i + n]


def _records(df: pd.DataFrame) -> list[dict]:
    df = df.astype(object).where(df.notna(), None)
    out = df.to_dict("records")
    for r in out:
        for k, v in r.items():
            if isinstance(v, pd.Timestamp):
                r[k] = v.to_pydatetime()
    return out


def ensure_users(db: Session) -> list[str]:
    s = get_settings()
    created = []
    for email, pw, role, name in (
        (s.admin_email, s.admin_password, "admin", "Admin User"),
        (s.analyst_email, s.analyst_password, "analyst", "Fraud Analyst"),
        (s.viewer_email, s.viewer_password, "viewer", "Read-only Viewer"),
    ):
        if not pw:
            log.warning("No password set for %s (env var missing) - user not created", email)
            continue
        if db.scalar(select(User).where(User.email == email)) is None:
            db.add(User(email=email, full_name=name, hashed_password=hash_password(pw), role=role))
            created.append(email)
    db.commit()
    return created


def clear_data(db: Session) -> None:
    Base.metadata.drop_all(db_engine)
    Base.metadata.create_all(db_engine)


def bootstrap(db: Session, retrain: bool = False, force: bool = False) -> dict:
    s = get_settings()
    t0 = time.time()
    if force:
        clear_data(db)
    if db.scalar(select(func.count()).select_from(Account)):
        log.info("database already populated - skipping data load")
        return {"skipped": True, "users_created": ensure_users(db)}

    cfg = DEFAULT_CONFIG
    log.info("generating synthetic dataset (seed=%d)", cfg.synthetic.seed)
    ds = generate(cfg.synthetic)
    t = Tables(ds.accounts, ds.customers, ds.devices, ds.ips, ds.merchants, ds.transactions)

    if retrain or not artifacts_complete(s.artifact_dir):
        log.info("training models -> %s", s.artifact_dir)
        train_all(t, cfg, s.artifact_dir, ds.summary())
    pred = Predictor(s.artifact_dir)
    res = pred.score(t)
    prod = pred.production_model
    high = pred.threshold(prod)
    risk = res.scores[prod]
    tx_scores = score_transactions(t, risk, risk_cut=high)

    # splits for display
    start = t.transactions["timestamp"].min().normalize()
    first = first_activity(t.transactions)
    split = pd.Series("train", index=first.index)
    split[first >= start + pd.Timedelta(days=cfg.split.train_end_day)] = "val"
    split[first >= start + pd.Timedelta(days=cfg.split.val_end_day)] = "test"

    log.info("writing data to the database")
    db.execute(insert(Customer), _records(ds.customers[["customer_id", "name", "segment", "kyc_score", "joined_at"]].assign(data_source="synthetic")))
    db.execute(insert(Device), _records(ds.devices))
    db.execute(insert(IPAddress), _records(ds.ips))
    db.execute(insert(Merchant), _records(ds.merchants))
    acc = ds.accounts.rename(columns={"is_fraud": "gt_is_fraud", "ring_id": "gt_ring_id", "fraud_type": "gt_fraud_type"})
    acc["risk_score"] = acc["account_id"].map(risk).fillna(0.0)
    acc["risk_tier"] = acc["risk_score"].map(lambda v: risk_tier(v, high))
    sc = res.scores.round(4)
    acc["model_scores"] = acc["account_id"].map(lambda a: sc.loc[a].to_dict() if a in sc.index else {})
    acc["split"] = acc["account_id"].map(split)
    acc["scored_at"] = utcnow()
    acc["data_source"] = "synthetic"
    db.execute(insert(Account), _records(acc))
    tx = ds.transactions.rename(columns={"is_fraud": "gt_is_fraud"}).drop(columns=["ring_id"])
    tx = tx.join(tx_scores, on="transaction_id")
    tx["scored_at"] = utcnow()
    tx["data_source"] = "synthetic"
    for chunk in _chunks(_records(tx)):
        db.execute(insert(Transaction), chunk)
    db.commit()

    log.info("detecting fraud rings")
    groups = detect_rings(t, risk, cfg.rings, seed=cfg.seed)
    write_rings(db, groups, risk)
    metrics = json.loads((s.artifact_dir / "metrics.json").read_text())
    metrics["ring_detection"] = ring_evaluation(t, groups, cfg)
    (s.artifact_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str))
    db.add(ModelRun(run_id=metrics["run_id"], production_model=prod, metrics={k: v for k, v in metrics.items() if k != "config"}))
    db.add(
        AppSetting(
            key="risk",
            value={
                "production_model": prod,
                "high_threshold": round(high, 4),
                "critical_threshold": 0.85,
                "alert_threshold": 0.6,
                "ring_candidate_threshold": cfg.rings.candidate_threshold,
                "ring_score_threshold": cfg.rings.ring_score_threshold,
            },
        )
    )

    # initial alert queue: recent high-risk transactions, critical accounts, detected rings
    end = t.transactions["timestamp"].max()
    recent = tx[(tx["timestamp"] >= end - pd.Timedelta(days=21)) & (tx["risk_score"] >= 0.6)].nlargest(250, "risk_score")
    alerts = []
    for r in recent.itertuples(index=False):
        a = r.src_account if isinstance(r.src_account, str) else r.dst_account
        alerts.append(
            {
                "created_at": r.timestamp.to_pydatetime(),
                "updated_at": r.timestamp.to_pydatetime(),
                "alert_type": "transaction",
                "severity": risk_tier(r.risk_score, high) if r.risk_score >= high else "medium",
                "title": f"High-risk {r.tx_type} {r.transaction_id}",
                "description": f"{r.tx_type.title()} of {r.amount:,.2f} USD scored {r.risk_score:.0%}.",
                "risk_score": float(r.risk_score),
                "transaction_id": r.transaction_id,
                "account_id": a,
                "status": "new",
                "source": "batch",
            }
        )
    for g in groups:
        if g["status"] == "ring":
            ts = pd.Timestamp(g["last_seen"]).to_pydatetime() if g["last_seen"] else utcnow()
            alerts.append(
                {
                    "created_at": ts,
                    "updated_at": ts,
                    "alert_type": "ring",
                    "severity": g["severity"],
                    "title": f"{g['ring_id']}: {g['size']}-account fraud ring detected",
                    "description": "; ".join(v["summary"] for v in g["typologies"].values())[:900],
                    "risk_score": g["score"] / 100,
                    "ring_id": g["ring_id"],
                    "account_id": g["members"][0],
                    "status": "new",
                    "source": "batch",
                }
            )
    if alerts:
        db.execute(insert(Alert), alerts)
    db.commit()
    users = ensure_users(db)
    summary = {
        "accounts": len(acc),
        "transactions": len(tx),
        "rings": sum(g["status"] == "ring" for g in groups),
        "watchlist": sum(g["status"] != "ring" for g in groups),
        "alerts": len(alerts),
        "users_created": users,
        "production_model": prod,
        "seconds": round(time.time() - t0, 1),
    }
    log.info("bootstrap complete: %s", summary)
    return summary


def reload_tables(db: Session) -> Tables:  # used by tests
    return load_tables(db)
