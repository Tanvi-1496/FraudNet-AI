"""Small shared helpers for routers."""

from __future__ import annotations

import csv
import io
from datetime import datetime

from fastapi import HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine import engine

MAX_PAGE_SIZE = 200


def require_engine():
    if not engine.ready:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Scoring engine is still loading. Try again shortly.")
    return engine


def paginate(db: Session, stmt, page: int, page_size: int):
    page = max(page, 1)
    page_size = min(max(page_size, 1), MAX_PAGE_SIZE)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return rows, {"page": page, "page_size": page_size, "total": int(total or 0), "pages": max(1, -(-int(total or 0) // page_size))}


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def row_dict(obj, exclude: set[str] | None = None) -> dict:
    exclude = exclude or set()
    out = {}
    for c in obj.__table__.columns:
        if c.name in exclude or c.name.startswith("gt_"):
            continue
        v = getattr(obj, c.name)
        out[c.name] = v.isoformat() if isinstance(v, datetime) else v
    return out


def csv_response(rows: list[dict], filename: str) -> StreamingResponse:
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            # neutralise spreadsheet formula injection
            w.writerow({k: (f"'{v}" if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v) for k, v in r.items()})
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def not_found(what: str, ident: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail=f"{what} '{ident}' not found")
