"""Graph analytics on the transaction network (NetworkX).

The *account evidence graph* is an undirected, weighted account–account projection:

* shared device (device used by 2..max_entity_degree accounts): +3 per device
* shared IP (IP used by 2..max_entity_degree accounts): +1 per IP
* transfers in either direction: +1 + log1p(#transfers)

Devices / IPs used by more than ``max_entity_degree`` accounts (carrier-grade NAT, VPN
exit nodes, internet cafés) are treated as hubs and ignored: linking every customer of a
mobile carrier would create meaningless giant components.
"""

from __future__ import annotations

import math

import networkx as nx
import numpy as np
import pandas as pd

from fraudnet.features import Tables, account_entity_links


def evidence_edges(t: Tables, cutoff=None, max_entity_degree: int = 15) -> pd.DataFrame:
    """Return weighted account pairs with the evidence that links them."""
    tx = t.snapshot_tx(cutoff)
    dev, ip = account_entity_links(tx)
    parts = []
    for links, key, weight, kind in ((dev, "device_id", 3.0, "shared_device"), (ip, "ip_id", 1.0, "shared_ip")):
        deg = links.groupby(key)["account_id"].nunique()
        ok = deg[(deg >= 2) & (deg <= max_entity_degree)].index
        sub = links[links[key].isin(ok)][["account_id", key]].drop_duplicates()
        pairs = sub.merge(sub, on=key)
        pairs = pairs[pairs["account_id_x"] < pairs["account_id_y"]]
        g = pairs.groupby(["account_id_x", "account_id_y"]).size().rename("n").reset_index()
        g["weight"] = g["n"] * weight
        g["kind"] = kind
        parts.append(g)
    tr = tx[tx["tx_type"] == "transfer"][["src_account", "dst_account"]].dropna()
    a = np.minimum(tr["src_account"], tr["dst_account"])
    b = np.maximum(tr["src_account"], tr["dst_account"])
    g = pd.DataFrame({"account_id_x": a, "account_id_y": b}).groupby(["account_id_x", "account_id_y"]).size().rename("n").reset_index()
    g["weight"] = 1 + np.log1p(g["n"])
    g["kind"] = "transfer"
    parts.append(g)
    e = pd.concat(parts, ignore_index=True).rename(columns={"account_id_x": "u", "account_id_y": "v"})
    return e


def evidence_graph(t: Tables, cutoff=None, max_entity_degree: int = 15) -> nx.Graph:
    e = evidence_edges(t, cutoff, max_entity_degree)
    agg = e.groupby(["u", "v"]).agg(weight=("weight", "sum")).reset_index()
    kinds = e.groupby(["u", "v"])["kind"].agg(lambda s: sorted(set(s))).reset_index()
    agg = agg.merge(kinds, on=["u", "v"])
    g = nx.Graph()
    for u, v, w, k in agg.itertuples(index=False, name=None):
        g.add_edge(u, v, weight=float(w), kinds=k)
    return g


def graph_statistics(t: Tables, max_entity_degree: int = 15, seed: int = 42) -> dict:
    """Whole-network statistics shown on the network explorer page."""
    tx = t.transactions
    dev, ip = account_entity_links(tx)
    transfers = tx[tx["tx_type"] == "transfer"]
    pays = tx[tx["tx_type"] == "payment"]
    n_transfer_edges = transfers.groupby(["src_account", "dst_account"]).ngroups
    node_counts = {
        "account": int(t.accounts["account_id"].nunique()),
        "customer": int(t.customers["customer_id"].nunique()),
        "device": int(dev["device_id"].nunique()),
        "ip": int(ip["ip_id"].nunique()),
        "merchant": int(pays["merchant_id"].nunique()),
    }
    edge_counts = {
        "owns": int(len(t.accounts)),
        "uses_device": int(len(dev)),
        "uses_ip": int(len(ip)),
        "transfers_to": int(n_transfer_edges),
        "pays": int(pays.groupby(["src_account", "merchant_id"]).ngroups),
    }
    eg = evidence_graph(t, None, max_entity_degree)
    comps = sorted((len(c) for c in nx.connected_components(eg)), reverse=True)
    communities = nx.community.louvain_communities(eg, weight="weight", seed=seed) if eg.number_of_edges() else []
    deg = dict(eg.degree())
    betw = nx.betweenness_centrality(eg, k=min(300, eg.number_of_nodes()), seed=seed, weight=None) if eg.number_of_nodes() > 2 else {}
    top_b = sorted(betw.items(), key=lambda kv: kv[1], reverse=True)[:10]
    device_deg = dev.groupby("device_id")["account_id"].nunique()
    ip_deg = ip.groupby("ip_id")["account_id"].nunique()
    n_nodes = sum(node_counts.values())
    n_edges = sum(edge_counts.values())
    return {
        "node_counts": node_counts,
        "edge_counts": edge_counts,
        "total_nodes": n_nodes,
        "total_edges": n_edges,
        "average_degree": round(2 * n_edges / max(n_nodes, 1), 2),
        "evidence_graph": {
            "accounts_linked": eg.number_of_nodes(),
            "links": eg.number_of_edges(),
            "density": round(nx.density(eg), 6) if eg.number_of_nodes() > 1 else 0.0,
            "connected_components": len(comps),
            "largest_component": comps[0] if comps else 0,
            "louvain_communities": len(communities),
            "louvain_modularity": round(nx.community.modularity(eg, communities, weight="weight"), 4) if communities else 0.0,
            "communities_size_ge_3": sum(1 for c in communities if len(c) >= 3),
        },
        "shared_infrastructure": {
            "devices_shared_by_2plus": int((device_deg >= 2).sum()),
            "ips_shared_by_2plus": int((ip_deg >= 2).sum()),
            "hub_ips_ignored": int((ip_deg > max_entity_degree).sum()),
            "max_accounts_on_one_device": int(device_deg.max()) if len(device_deg) else 0,
        },
        "top_degree_accounts": [{"account_id": a, "degree": d} for a, d in sorted(deg.items(), key=lambda kv: kv[1], reverse=True)[:10]],
        "top_betweenness_accounts": [{"account_id": a, "betweenness": round(b, 5)} for a, b in top_b],
        "betweenness_note": "Approximated with 300 sampled source nodes (exact betweenness is O(V·E)).",
    }


def entity_subgraph(
    t: Tables,
    account_ids: list[str],
    risk: dict[str, float] | None = None,
    include_entities: bool = True,
    expand_hops: int = 0,
    max_nodes: int = 160,
    max_entity_degree: int = 15,
    seed: int = 7,
) -> dict:
    """Heterogeneous subgraph around ``account_ids`` with a force-directed layout.

    Returns ``{"nodes": [...], "edges": [...]}`` ready for React Flow. Accounts are
    optionally expanded by transfer / shared-infrastructure neighbours.
    """
    risk = risk or {}
    tx = t.transactions
    accs = list(dict.fromkeys(account_ids))
    if expand_hops:
        eg = evidence_graph(t, None, max_entity_degree)
        frontier = set(a for a in accs if a in eg)
        seen = set(accs)
        for _ in range(expand_hops):
            nxt = set()
            for a in frontier:
                nbrs = sorted(eg.neighbors(a), key=lambda n: -eg[a][n]["weight"])[:12]
                nxt.update(n for n in nbrs if n not in seen)
            seen |= nxt
            frontier = nxt
        accs = accs + sorted(seen - set(accs), key=lambda a: -risk.get(a, 0))
    accs = accs[:max_nodes]
    acc_set = set(accs)
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    acct = t.accounts.set_index("account_id")
    for a in accs:
        nodes[a] = {
            "id": a,
            "type": "account",
            "label": a,
            "risk": round(float(risk.get(a, 0.0)), 4),
            "seed": a in account_ids,
            "account_type": str(acct["account_type"].get(a, "personal")),
        }

    tr = tx[(tx["tx_type"] == "transfer") & tx["src_account"].isin(acc_set) & tx["dst_account"].isin(acc_set)]
    for (s, d), g in tr.groupby(["src_account", "dst_account"]):
        edges.append({"id": f"t:{s}>{d}", "source": s, "target": d, "type": "transfers_to", "count": int(len(g)), "amount": round(float(g["amount"].sum()), 2)})
    if include_entities:
        dev, ip = account_entity_links(tx[tx["src_account"].isin(acc_set) | tx["dst_account"].isin(acc_set)])
        all_dev, all_ip = account_entity_links(tx)
        dev_deg = all_dev.groupby("device_id")["account_id"].nunique()
        ip_deg = all_ip.groupby("ip_id")["account_id"].nunique()
        ip_addr = t.ips.set_index("ip_id")["ip_address"] if "ip_address" in t.ips else None
        ip_type = t.ips.set_index("ip_id")["ip_type"]
        for links, key, etype, degs in ((dev, "device_id", "device", dev_deg), (ip, "ip_id", "ip", ip_deg)):
            links = links[links["account_id"].isin(acc_set)]
            shared = links.groupby(key)["account_id"].nunique()
            keep = shared[(shared >= 2) & (degs.reindex(shared.index) <= max_entity_degree)].index
            for e in keep:
                label = e if etype == "device" or ip_addr is None else str(ip_addr.get(e, e))
                nodes[e] = {
                    "id": e,
                    "type": etype,
                    "label": label,
                    "risk": 0.0,
                    "accounts": int(degs.get(e, 0)),
                    "ip_type": str(ip_type.get(e, "")) if etype == "ip" else None,
                }
                for a in links.loc[links[key] == e, "account_id"].unique():
                    edges.append({"id": f"{etype}:{a}:{e}", "source": a, "target": e, "type": f"uses_{etype}", "count": 1, "amount": 0.0})

    g = nx.Graph()
    g.add_nodes_from(nodes)
    g.add_edges_from((e["source"], e["target"]) for e in edges)
    for k, (x, y) in _packed_layout(g, seed).items():
        nodes[k]["x"] = round(x, 1)
        nodes[k]["y"] = round(y, 1)
    return {"nodes": list(nodes.values()), "edges": edges}


def _packed_layout(g: nx.Graph, seed: int) -> dict[str, tuple[float, float]]:
    """Force-directed layout per connected component, components packed in rows.

    A single spring layout over many disconnected rings pushes them far apart, so each
    component is laid out on its own and placed on a shelf, largest first.
    """
    comps = sorted(nx.connected_components(g), key=lambda c: (-len(c), min(c)))
    boxes = []
    for comp in comps:
        n = len(comp)
        radius = 70 * math.sqrt(n) if n > 1 else 0.0
        if n > 1:
            pos = nx.spring_layout(g.subgraph(comp), seed=seed, k=1.6 / math.sqrt(n), iterations=120)
            pos = {k: (float(x) * radius, float(y) * radius) for k, (x, y) in pos.items()}
        else:
            pos = {next(iter(comp)): (0.0, 0.0)}
        boxes.append((pos, 2 * radius + 90))
    total = sum(d * d for _, d in boxes)
    width = max([d for _, d in boxes] + [math.sqrt(total) * 1.6]) if boxes else 0
    out: dict[str, tuple[float, float]] = {}
    x = y = row_h = 0.0
    for pos, d in boxes:
        if x > 0 and x + d > width:
            x, y, row_h = 0.0, y + row_h, 0.0
        cx, cy = x + d / 2, y + d / 2
        out.update({k: (cx + px, cy + py) for k, (px, py) in pos.items()})
        x += d
        row_h = max(row_h, d)
    return out
