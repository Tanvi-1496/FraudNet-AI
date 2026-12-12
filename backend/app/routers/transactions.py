from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Transaction, Upload, User
from app.security import audit, get_current_user, require_role
from app.utils import csv_response, iso, not_found, paginate, require_engine
from fraudnet.data.validation import TX_TYPES, dataset_quality, validate_transactions
from fraudnet.scoring import decode_reasons

router = APIRouter(prefix="/api/transactions", tags=["transactions"])
SORTS = {"timestamp": Transaction.timestamp, "amount": Transaction.amount, "risk_score": Transaction.risk_score}


def tx_out(t: Transaction, tier=None) -> dict:
    return {
        "transaction_id": t.transaction_id,
        "timestamp": iso(t.timestamp),
        "tx_type": t.tx_type,
        "src_account": t.src_account,
        "dst_account": t.dst_account,
        "merchant_id": t.merchant_id,
        "amount": t.amount,
        "currency": t.currency,
        "channel": t.channel,
        "device_id": t.device_id,
        "ip_id": t.ip_id,
        "data_source": t.data_source,
        "risk_score": round(t.risk_score, 4),
        "risk_tier": tier(t.risk_score) if tier else None,
        "reasons": decode_reasons(t.reason_mask),
        "scored_at": iso(t.scored_at),
    }


def _filtered(q, tx_type, min_risk, max_risk, account, date_from, date_to, source):
    stmt = select(Transaction)
    if q:
        like = f"%{q.strip()[:64]}%"
        stmt = stmt.where(
            or_(
                Transaction.transaction_id.ilike(like),
                Transaction.src_account.ilike(like),
                Transaction.dst_account.ilike(like),
                Transaction.merchant_id.ilike(like),
            )
        )
    if tx_type:
        stmt = stmt.where(Transaction.tx_type == tx_type)
    if min_risk is not None:
        stmt = stmt.where(Transaction.risk_score >= min_risk)
    if max_risk is not None:
        stmt = stmt.where(Transaction.risk_score <= max_risk)
    if account:
        stmt = stmt.where(or_(Transaction.src_account == account, Transaction.dst_account == account))
    if date_from:
        stmt = stmt.where(Transaction.timestamp >= date_from)
    if date_to:
        stmt = stmt.where(Transaction.timestamp <= date_to)
    if source:
        stmt = stmt.where(Transaction.data_source == source)
    return stmt


@router.get("")
def list_transactions(
    q: str | None = None,
    tx_type: str | None = Query(None, pattern="^(transfer|payment|deposit|withdrawal)$"),
    min_risk: float | None = Query(None, ge=0, le=1),
    max_risk: float | None = Query(None, ge=0, le=1),
    account: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    source: str | None = Query(None, pattern="^(synthetic|upload|live)$"),
    sort: str = Query("timestamp", pattern="^(timestamp|amount|risk_score)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = 1,
    page_size: int = 25,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    eng = require_engine()
    col = SORTS[sort]
    stmt = _filtered(q, tx_type, min_risk, max_risk, account, date_from, date_to, source).order_by(
        col.desc() if order == "desc" else col.asc(), Transaction.transaction_id
    )
    rows, meta = paginate(db, stmt, page, page_size)
    return {"items": [tx_out(t, eng.tier) for t in rows], **meta}


@router.get("/export.csv")
def export_transactions(
    q: str | None = None,
    tx_type: str | None = None,
    min_risk: float | None = Query(None, ge=0, le=1),
    account: str | None = None,
    request: Request = None,
    user: User = Depends(require_role("analyst")),
    db: Session = Depends(get_db),
):
    stmt = _filtered(q, tx_type, min_risk, None, account, None, None, None).order_by(Transaction.risk_score.desc()).limit(10_000)
    rows = [
        {k: v for k, v in tx_out(t).items() if k not in ("reasons", "risk_tier")} | {"reasons": "; ".join(r["label"] for r in decode_reasons(t.reason_mask))}
        for t in db.scalars(stmt)
    ]
    audit(db, request, user, "export_transactions", rows=len(rows))
    db.commit()
    return csv_response(rows, "fraudnet_transactions.csv")


@router.get("/stats")
def stats(_: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Dataset statistics and data-quality report."""
    n, first, last, total, mean, mx = db.execute(
        select(
            func.count(),
            func.min(Transaction.timestamp),
            func.max(Transaction.timestamp),
            func.sum(Transaction.amount),
            func.avg(Transaction.amount),
            func.max(Transaction.amount),
        )
    ).one()
    by_type = db.execute(
        select(Transaction.tx_type, func.count(), func.sum(Transaction.amount), func.avg(Transaction.amount)).group_by(Transaction.tx_type)
    ).all()
    by_source = dict(db.execute(select(Transaction.data_source, func.count()).group_by(Transaction.data_source)).all())
    by_channel = dict(db.execute(select(Transaction.channel, func.count()).group_by(Transaction.channel)).all())
    week = func.strftime("%Y-%W", Transaction.timestamp) if db.get_bind().dialect.name == "sqlite" else func.to_char(Transaction.timestamp, "IYYY-IW")
    weekly = db.execute(select(week, func.count(), func.sum(Transaction.amount), func.min(Transaction.timestamp)).group_by(week).order_by(week)).all()
    missing = db.execute(
        select(
            func.sum(case((Transaction.device_id.is_(None), 1), else_=0)),
            func.sum(case((Transaction.ip_id.is_(None), 1), else_=0)),
            func.sum(case(((Transaction.tx_type == "transfer") & Transaction.dst_account.is_(None), 1), else_=0)),
        )
    ).one()
    buckets = [0, 50, 100, 250, 500, 1000, 2500, 5000, 10_000, 1e12]
    amount_hist = []
    for lo, hi in zip(buckets, buckets[1:], strict=False):
        c = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.amount >= lo, Transaction.amount < hi))
        amount_hist.append({"range": f"{lo:,.0f}+" if hi >= 1e12 else f"{lo:,.0f}-{hi:,.0f}", "count": int(c)})
    uploads = db.scalars(select(Upload).order_by(Upload.created_at.desc()).limit(10)).all()
    return {
        "data_is_synthetic": by_source.get("synthetic", 0) > 0,
        "transactions": int(n),
        "first": iso(first),
        "last": iso(last),
        "total_value": round(float(total or 0), 2),
        "mean_amount": round(float(mean or 0), 2),
        "max_amount": round(float(mx or 0), 2),
        "by_type": [{"type": t, "count": int(c), "value": round(float(v or 0), 2), "mean": round(float(m or 0), 2)} for t, c, v, m in by_type],
        "by_source": by_source,
        "by_channel": by_channel,
        "weekly": [
            {"week": str(w), "start": iso(s) if isinstance(s, datetime) else str(s)[:10], "count": int(c), "value": round(float(v or 0), 2)}
            for w, c, v, s in weekly
        ],
        "amount_histogram": amount_hist,
        "quality": {"missing_device": int(missing[0] or 0), "missing_ip": int(missing[1] or 0), "transfers_without_receiver": int(missing[2] or 0)},
        "uploads": [
            {
                "id": u.id,
                "filename": u.filename,
                "rows_received": u.rows_received,
                "rows_valid": u.rows_valid,
                "created_at": iso(u.created_at),
                "uploaded_by": u.uploaded_by,
            }
            for u in uploads
        ],
    }


@router.get("/template.csv", response_class=PlainTextResponse)
def template():
    return PlainTextResponse(
        "transaction_id,timestamp,tx_type,src_account,dst_account,merchant_id,amount,currency,channel,device_id,ip_address\n"
        "TXU-0001,2026-06-29 10:15:00,transfer,ACC-000101,ACC-000202,,450.00,USD,online,DEV-00011,10.1.0.12\n"
        "TXU-0002,2026-06-29 10:40:00,payment,ACC-000202,,MER-0007,89.90,USD,card,DEV-00012,10.1.0.13\n",
        headers={"Content-Disposition": 'attachment; filename="fraudnet_template.csv"'},
    )


class TxIn(BaseModel):
    transaction_id: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_.:\-]+$")
    timestamp: datetime | None = None
    tx_type: str = Field(..., pattern="^(transfer|payment|deposit|withdrawal)$")
    src_account: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_.:\-]+$")
    dst_account: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_.:\-]+$")
    merchant_id: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_.:\-]+$")
    amount: float = Field(..., gt=0, le=10_000_000)
    channel: str | None = Field("online", max_length=20)
    device_id: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_.:\-]+$")
    ip_address: str | None = Field(None, max_length=45, pattern=r"^[0-9a-fA-F:.]{3,45}$")


@router.post("/score")
def score_transaction(body: TxIn, request: Request, user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    """Submit one transaction and score it in a micro-batch (near-real-time)."""
    eng = require_engine()
    row = body.model_dump()
    if row["timestamp"] is None:
        row["timestamp"] = eng.tables.transactions["timestamp"].max() + pd.Timedelta(minutes=1)
    clean, report = validate_transactions(pd.DataFrame([row]))
    if not report.ok or clean.empty:
        raise HTTPException(422, detail="; ".join(report.errors + [r["reason"] for r in report.rejected]) or "invalid transaction")
    result = eng.ingest(db, clean, source="live")
    audit(db, request, user, "transaction_scored", "transaction", result["transactions"][0]["transaction_id"] if result["transactions"] else None)
    db.commit()
    if result["inserted"] == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="transaction_id already exists")
    tx = result["transactions"][0]
    tx["reasons"] = decode_reasons(tx.pop("reason_mask"))
    return {**result, "transaction": tx}


@router.post("/upload")
async def upload_csv(request: Request, file: UploadFile = File(...), user: User = Depends(require_role("analyst")), db: Session = Depends(get_db)):
    """Upload a CSV of transactions: validated, cleaned, persisted and scored."""
    s = get_settings()
    eng = require_engine()
    name = (file.filename or "upload.csv").replace("\\", "/").split("/")[-1][:200]
    if not name.lower().endswith(".csv") or (file.content_type or "text/csv") not in (
        "text/csv",
        "application/vnd.ms-excel",
        "application/octet-stream",
        "text/plain",
    ):
        raise HTTPException(400, detail="Only .csv files are accepted")
    limit = s.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, detail=f"File exceeds {s.max_upload_mb} MB")
    try:
        raw = pd.read_csv(io.BytesIO(data), dtype=str, nrows=s.max_upload_rows + 1, keep_default_na=True)
    except Exception:
        raise HTTPException(400, detail="Could not parse the file as CSV") from None
    if len(raw) > s.max_upload_rows:
        raise HTTPException(413, detail=f"File exceeds {s.max_upload_rows:,} rows")
    clean, report = validate_transactions(raw)
    result = {"inserted": 0, "alerts": [], "transactions": []}
    if report.ok and not clean.empty:
        result = eng.ingest(db, clean, source="upload")
    rep = report.to_dict()
    db.add(Upload(filename=name, uploaded_by=user.email, rows_received=rep["rows_received"], rows_valid=rep["rows_valid"], report=rep))
    audit(db, request, user, "csv_upload", "upload", name, rows=rep["rows_received"], valid=rep["rows_valid"])
    db.commit()
    for tx in result.get("transactions", []):
        tx["reasons"] = decode_reasons(tx.pop("reason_mask", 0))
    return {"validation": rep, "quality": dataset_quality(clean) if len(clean) else None, "result": result, "accepted_types": list(TX_TYPES)}


@router.get("/{transaction_id}")
def get_transaction(transaction_id: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    eng = require_engine()
    t = db.get(Transaction, transaction_id)
    if t is None:
        raise not_found("Transaction", transaction_id)
    out = tx_out(t, eng.tier)
    risk = eng.risk
    out["src_risk"] = round(float(risk.get(t.src_account, 0)), 4) if t.src_account else None
    out["dst_risk"] = round(float(risk.get(t.dst_account, 0)), 4) if t.dst_account else None
    return out
