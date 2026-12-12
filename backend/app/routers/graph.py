from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import RingMember, User
from app.security import get_current_user
from app.utils import require_engine
from fraudnet.graph.analytics import entity_subgraph, graph_statistics
from fraudnet.graph.build import graph_schema
from fraudnet.graph.paths import trace_paths

router = APIRouter(prefix="/api/graph", tags=["graph"])
_stats_cache: dict = {}


@router.get("/schema")
def schema(_: User = Depends(get_current_user)):
    return graph_schema()


@router.get("/stats")
def stats(_: User = Depends(get_current_user)):
    eng = require_engine()
    key = (len(eng.tables.transactions), len(eng.tables.accounts))
    if _stats_cache.get("key") != key:
        with eng.lock:
            _stats_cache.update(key=key, value=graph_statistics(eng.tables, eng.predictor.max_entity_degree))
    return _stats_cache["value"]


@router.get("/subgraph")
def subgraph(
    accounts: str = Query(..., max_length=2000, description="Comma-separated account ids"),
    hops: int = Query(0, ge=0, le=2),
    entities: bool = True,
    max_nodes: int = Query(120, ge=5, le=250),
    _: User = Depends(get_current_user),
):
    eng = require_engine()
    ids = [a.strip() for a in accounts.split(",") if a.strip()][:60]
    unknown = [a for a in ids if a not in eng.risk.index]
    if unknown:
        raise HTTPException(404, detail=f"Unknown account(s): {', '.join(unknown[:5])}")
    return entity_subgraph(eng.tables, ids, eng.risk.to_dict(), include_entities=entities, expand_hops=hops, max_nodes=max_nodes)


@router.get("/overview")
def overview(
    mode: str = Query("rings", pattern="^(rings|top_risk)$"),
    limit: int = Query(40, ge=5, le=120),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Default network explorer view: members of the top rings, or the highest-risk accounts."""
    eng = require_engine()
    if mode == "rings":
        members = db.execute(select(RingMember.account_id).order_by(RingMember.risk_score.desc())).scalars().all()
        ids = list(dict.fromkeys(members))[:limit]
    else:
        ids = eng.risk.sort_values(ascending=False).index[:limit].tolist()
    return entity_subgraph(eng.tables, ids, eng.risk.to_dict(), include_entities=True, expand_hops=0, max_nodes=limit * 3)


@router.get("/paths")
def paths(source: str, target: str, max_depth: int = Query(4, ge=1, le=6), _: User = Depends(get_current_user)):
    eng = require_engine()
    for a in (source, target):
        if a not in eng.risk.index:
            raise HTTPException(404, detail=f"Unknown account: {a}")
    with eng.lock:
        found = trace_paths(eng.tables, source, target, max_depth=max_depth)
    for p in found:
        p["risks"] = [round(float(eng.risk.get(a, 0)), 4) for a in p["accounts"]]
    return {"source": source, "target": target, "paths": found}
