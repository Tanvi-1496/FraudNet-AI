"""Fund-flow tracing on the directed transfer graph.

``trace_paths`` finds simple transfer paths between two accounts. ``trace_downstream``
follows money forward from an account, respecting time: a hop is only followed if it
happens after the hop that brought the money in (within ``max_gap_hours``), so the
trace reflects how funds could actually have moved.
"""

from __future__ import annotations

import networkx as nx
import pandas as pd

from fraudnet.features import Tables


def transfer_digraph(t: Tables) -> nx.DiGraph:
    tr = t.transactions[t.transactions["tx_type"] == "transfer"]
    agg = tr.groupby(["src_account", "dst_account"])["amount"].agg(["size", "sum"]).reset_index()
    g = nx.DiGraph()
    for s, d, n, amt in agg.itertuples(index=False, name=None):
        g.add_edge(s, d, count=int(n), amount=float(amt))
    return g


def trace_paths(t: Tables, source: str, target: str, max_depth: int = 4, limit: int = 10, graph: nx.DiGraph | None = None) -> list[dict]:
    g = graph or transfer_digraph(t)
    if source not in g or target not in g:
        return []
    paths = []
    for p in nx.all_simple_paths(g, source, target, cutoff=max_depth):
        hops = [{"from": a, "to": b, "count": g[a][b]["count"], "amount": round(g[a][b]["amount"], 2)} for a, b in zip(p, p[1:], strict=False)]
        paths.append({"accounts": p, "length": len(p) - 1, "bottleneck_amount": min(h["amount"] for h in hops), "hops": hops})
        if len(paths) >= limit * 5:
            break
    paths.sort(key=lambda x: (x["length"], -x["bottleneck_amount"]))
    return paths[:limit]


def trace_downstream(t: Tables, account_id: str, depth: int = 3, max_gap_hours: float = 72.0, max_branch: int = 6) -> dict:
    tr = t.transactions[t.transactions["tx_type"] == "transfer"][["transaction_id", "timestamp", "src_account", "dst_account", "amount"]]
    by_src = {k: g.sort_values("timestamp") for k, g in tr.groupby("src_account")}
    nodes, edges = {account_id: {"id": account_id, "level": 0}}, []
    frontier = [(account_id, None)]
    for level in range(1, depth + 1):
        nxt = []
        for acc, since in frontier:
            g = by_src.get(acc)
            if g is None:
                continue
            if since is not None:
                g = g[(g["timestamp"] > since) & (g["timestamp"] <= since + pd.Timedelta(hours=max_gap_hours))]
            g = g.nlargest(max_branch, "amount")
            for r in g.itertuples(index=False):
                edges.append(
                    {
                        "transaction_id": r.transaction_id,
                        "from": acc,
                        "to": r.dst_account,
                        "amount": round(float(r.amount), 2),
                        "timestamp": r.timestamp.isoformat(),
                        "level": level,
                    }
                )
                if r.dst_account not in nodes:
                    nodes[r.dst_account] = {"id": r.dst_account, "level": level}
                    nxt.append((r.dst_account, r.timestamp))
        frontier = nxt
    return {"root": account_id, "nodes": list(nodes.values()), "edges": edges, "max_gap_hours": max_gap_hours}
