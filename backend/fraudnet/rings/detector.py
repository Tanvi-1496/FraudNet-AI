"""Fraud-ring detection.

Pipeline
--------
1. **Candidate pool** – accounts whose model risk is at least ``candidate_threshold``,
   plus lower-risk accounts tied to a candidate through a shared (non-hub) device.
2. **Evidence graph** – account–account links from shared devices, shared IPs and
   transfers (see :mod:`fraudnet.graph.analytics`). Hub devices/IPs are ignored.
3. **Community detection** – weighted Louvain on the candidate sub-graph; communities with
   fewer than ``min_ring_size`` accounts are dropped.
4. **Typology detectors** – each community is tested for concrete, explainable patterns
   (shared devices, circular flows, rapid pass-through, fan-out, collection hubs,
   structuring, high-risk cash-out). Every hit carries its evidence.
5. **Ring risk score** (0–100) = 40 % mean model risk + 50 % typology strength
   + 10 % internal transfer density.
6. **Decision** – a community is reported as a *fraud ring* only if its score is at least
   ``ring_score_threshold`` **and** at least ``min_typologies`` independent typologies fired.
   Other communities are kept as a lower-priority *watchlist*, never called rings.

Limitations (also surfaced in the UI)
-------------------------------------
* Depends on model risk for the candidate pool: a ring whose members all score low is missed.
* Louvain can split one large ring in two or merge two rings sharing infrastructure.
* Typology thresholds are heuristic and were set on synthetic data.
* "Careful" rings that avoid shared infrastructure rely on transfer patterns alone.
"""

from __future__ import annotations

from dataclasses import asdict

import networkx as nx
import numpy as np
import pandas as pd

from fraudnet.config import RingConfig
from fraudnet.features import Tables, account_entity_links
from fraudnet.graph.analytics import evidence_graph

TYPOLOGY_WEIGHTS = {
    "circular_flow": 0.6,
    "shared_device": 0.5,
    "rapid_pass_through": 0.5,
    "fan_out": 0.4,
    "collection_hub": 0.4,
    "structuring": 0.4,
    "high_risk_cash_out": 0.3,
    "shared_ip": 0.25,
}
TYPOLOGY_LABELS = {
    "circular_flow": "Circular money flow",
    "shared_device": "Shared devices",
    "rapid_pass_through": "Rapid pass-through of funds",
    "fan_out": "Fan-out to mule accounts",
    "collection_hub": "Collection hub (many external senders)",
    "structuring": "Structured cash deposits",
    "high_risk_cash_out": "Cash-out via high-risk channels",
    "shared_ip": "Shared IP addresses",
}
LIMITATIONS = [
    "Candidate pool depends on model risk; rings whose members all score low can be missed.",
    "Louvain community detection can split one large ring or merge rings that share infrastructure.",
    "Typology thresholds are heuristics calibrated on synthetic data and need tuning on real data.",
    "Rings that avoid shared devices/IPs are detected from transfer patterns alone, so evidence is weaker.",
]


def severity(score: float) -> str:
    return "critical" if score >= 80 else "high" if score >= 65 else "medium" if score >= 50 else "low"


def analyse_group(t: Tables, members: list[str], risk: pd.Series, cfg: RingConfig, links: tuple | None = None) -> dict:
    """Run every typology detector on a group of accounts and score it.

    ``links`` = precomputed ``account_entity_links(t.transactions)`` (saves time when many groups are analysed).
    """
    mset = set(members)
    tx = t.transactions
    mtx = tx[tx["src_account"].isin(mset) | tx["dst_account"].isin(mset)]
    transfers = mtx[mtx["tx_type"] == "transfer"]
    internal = transfers[transfers["src_account"].isin(mset) & transfers["dst_account"].isin(mset)]
    inbound_ext = transfers[transfers["dst_account"].isin(mset) & ~transfers["src_account"].isin(mset)]
    hits: dict[str, dict] = {}

    # shared infrastructure (hubs excluded)
    dev, ip = links if links is not None else account_entity_links(tx)
    for links, key, name in ((dev, "device_id", "shared_device"), (ip, "ip_id", "shared_ip")):
        deg = links.groupby(key)["account_id"].nunique()
        ml = links[links["account_id"].isin(mset)]
        shared = ml.groupby(key)["account_id"].nunique()
        shared = shared[(shared >= 2) & (deg.reindex(shared.index) <= cfg.max_entity_degree)]
        if len(shared):
            items = [{"id": k, "members_using": int(v), "total_accounts": int(deg[k])} for k, v in shared.sort_values(ascending=False).items()]
            if name == "shared_ip":
                types = t.ips.set_index("ip_id")["ip_type"]
                for it in items:
                    it["ip_type"] = str(types.get(it["id"], ""))
            hits[name] = {
                "count": len(items),
                "entities": items[:10],
                "summary": f"{len(items)} {'device' if name == 'shared_device' else 'IP address'}(es) used by 2+ members",
            }

    # circular flows on the internal directed transfer graph
    if len(internal):
        dg = nx.DiGraph()
        dg.add_edges_from(internal[["src_account", "dst_account"]].itertuples(index=False, name=None))
        cycles = []
        for c in nx.simple_cycles(dg, length_bound=cfg.max_cycle_length):
            if len(c) >= 3:
                cycles.append(c)
            if len(cycles) >= 25:
                break
        if cycles:
            cycles.sort(key=len, reverse=True)
            hits["circular_flow"] = {
                "count": len(cycles),
                "cycles": cycles[:5],
                "summary": f"{len(cycles)} transfer cycle(s), longest {len(cycles[0])} accounts",
            }

    # rapid pass-through: incoming transfer moved on (>=70% of amount) within 24h
    outs = (
        mtx[mtx["src_account"].isin(mset)][["src_account", "timestamp", "amount"]]
        .rename(columns={"src_account": "account_id", "timestamp": "out_ts", "amount": "out_amt"})
        .sort_values("out_ts")
    )
    ins = (
        transfers[transfers["dst_account"].isin(mset)][["dst_account", "timestamp", "amount"]]
        .rename(columns={"dst_account": "account_id"})
        .sort_values("timestamp")
    )
    if len(ins) and len(outs):
        m = pd.merge_asof(
            ins, outs, left_on="timestamp", right_on="out_ts", by="account_id", direction="forward", tolerance=pd.Timedelta(hours=24), allow_exact_matches=False
        )
        fast = m[m["out_ts"].notna() & (m["out_amt"] >= 0.7 * m["amount"])]
        accs = fast["account_id"].unique()
        if len(accs) >= 2:
            med = float((fast["out_ts"] - fast["timestamp"]).dt.total_seconds().median() / 3600)
            hits["rapid_pass_through"] = {
                "count": int(len(fast)),
                "accounts": sorted(accs.tolist())[:10],
                "median_hours": round(med, 1),
                "summary": f"{len(accs)} members forwarded incoming funds within 24h (median {med:.1f}h)",
            }

    # fan-out: one member pays 3+ other members within 48h
    if len(internal):
        best = None
        for src, g in internal.sort_values("timestamp").groupby("src_account"):
            ts = g["timestamp"].to_numpy()
            dsts = g["dst_account"].to_numpy()
            for i in range(len(g)):
                w = (ts >= ts[i]) & (ts <= ts[i] + np.timedelta64(48, "h"))
                n = len(set(dsts[w]))
                if n >= 3 and (best is None or n > best[1]):
                    best = (src, n)
        if best:
            hits["fan_out"] = {"hub": best[0], "recipients": best[1], "summary": f"{best[0]} sent funds to {best[1]} members within 48h"}

    # collection hub: member receives from 3+ external accounts
    if len(inbound_ext):
        ext = inbound_ext.groupby("dst_account")["src_account"].nunique()
        hubs = ext[ext >= 3]
        if len(hubs):
            h = hubs.idxmax()
            hits["collection_hub"] = {
                "hub": h,
                "external_senders": int(hubs.max()),
                "summary": f"{h} received transfers from {int(hubs.max())} outside accounts",
            }

    # structuring: several sub-1,000 cash deposits on 2+ members
    cash = mtx[(mtx["tx_type"] == "deposit") & (mtx["channel"] == "cash") & mtx["amount"].between(300, 999.99) & mtx["dst_account"].isin(mset)]
    per = cash.groupby("dst_account").size()
    per = per[per >= 2]
    if len(per) >= 2:
        hits["structuring"] = {
            "accounts": int(len(per)),
            "deposits": int(per.sum()),
            "summary": f"{int(per.sum())} cash deposits just under 1,000 across {len(per)} members",
        }

    # high-risk cash-out
    out_all = mtx[mtx["src_account"].isin(mset) & mtx["tx_type"].isin(["payment", "withdrawal", "transfer"])]
    hr_merchants = set(t.merchants.loc[t.merchants["is_high_risk"], "merchant_id"])
    cash_out = out_all[(out_all["tx_type"] == "withdrawal") | out_all["merchant_id"].isin(hr_merchants)]
    out_val = float(out_all["amount"].sum())
    co_share = float(cash_out["amount"].sum()) / out_val if out_val else 0.0
    hr_pay = cash_out[cash_out["merchant_id"].isin(hr_merchants)]
    if co_share >= 0.3 and len(hr_pay) >= 2:
        hits["high_risk_cash_out"] = {
            "share": round(co_share, 3),
            "transactions": int(len(cash_out)),
            "summary": f"{co_share:.0%} of outgoing value left via withdrawals / high-risk merchants",
        }

    # scoring
    member_risk = risk.reindex(members).fillna(0.0)
    n = len(members)
    density = len(internal.groupby(["src_account", "dst_account"])) / max(n * (n - 1), 1)
    pattern = min(1.0, sum(TYPOLOGY_WEIGHTS[k] for k in hits) / 1.5)
    score = 100 * (0.4 * float(member_risk.mean()) + 0.5 * pattern + 0.1 * min(1.0, density * 3))

    susp = pd.concat([internal, inbound_ext[inbound_ext["dst_account"].isin([hits.get("collection_hub", {}).get("hub")])], cash, hr_pay]).drop_duplicates(
        "transaction_id"
    )
    span = (susp["timestamp"].min(), susp["timestamp"].max()) if len(susp) else (None, None)
    entities = {
        "devices": hits.get("shared_device", {}).get("entities", []),
        "ips": hits.get("shared_ip", {}).get("entities", []),
        "high_risk_merchants": sorted(hr_pay["merchant_id"].dropna().unique().tolist())[:10],
        "external_counterparties": int(inbound_ext["src_account"].nunique()),
    }
    return {
        "members": sorted(members, key=lambda a: -member_risk.get(a, 0)),
        "size": n,
        "score": round(score, 1),
        "mean_member_risk": round(float(member_risk.mean()), 4),
        "max_member_risk": round(float(member_risk.max()), 4),
        "pattern_strength": round(pattern, 3),
        "internal_density": round(density, 4),
        "typologies": {k: {**v, "label": TYPOLOGY_LABELS[k], "weight": TYPOLOGY_WEIGHTS[k]} for k, v in hits.items()},
        "n_typologies": len(hits),
        "internal_transfers": int(len(internal)),
        "suspicious_transactions": int(len(susp)),
        "suspicious_value": round(float(susp["amount"].sum()), 2),
        "suspicious_transaction_ids": susp.sort_values("timestamp")["transaction_id"].tolist()[:500],
        "first_seen": None if span[0] is None else span[0].isoformat(),
        "last_seen": None if span[1] is None else span[1].isoformat(),
        "connected_entities": entities,
    }


def detect_rings(t: Tables, risk: pd.Series, cfg: RingConfig | None = None, seed: int = 42) -> list[dict]:
    cfg = cfg or RingConfig()
    eg = evidence_graph(t, None, cfg.max_entity_degree)
    cand = set(risk[risk >= cfg.candidate_threshold].index) & set(eg.nodes)
    # pull in lower-risk accounts strongly tied (shared device) to a candidate
    extra = set()
    for a in cand:
        for nb in eg.neighbors(a):
            if nb not in cand and "shared_device" in eg[a][nb]["kinds"] and risk.get(nb, 0) >= cfg.candidate_threshold / 3:
                extra.add(nb)
    sub = eg.subgraph(cand | extra).copy()
    sub.remove_nodes_from([n for n in list(sub.nodes) if sub.degree(n) == 0])
    if sub.number_of_edges() == 0:
        return []
    communities = nx.community.louvain_communities(sub, weight="weight", resolution=1.0, seed=seed)
    groups = []
    links = account_entity_links(t.transactions)
    for comm in communities:
        if len(comm) < cfg.min_ring_size:
            continue
        info = analyse_group(t, sorted(comm), risk, cfg, links)
        info["status"] = "ring" if (info["score"] >= cfg.ring_score_threshold and info["n_typologies"] >= cfg.min_typologies) else "watchlist"
        info["severity"] = severity(info["score"])
        groups.append(info)
    groups.sort(key=lambda g: (g["status"] != "ring", -g["score"]))
    ri = wi = 0
    for g in groups:
        if g["status"] == "ring":
            ri += 1
            g["ring_id"] = f"RING-{ri:03d}"
        else:
            wi += 1
            g["ring_id"] = f"WATCH-{wi:03d}"
    return groups


def ring_links(t: Tables, groups: list[dict], max_entity_degree: int = 15) -> list[dict]:
    """Ring-to-ring relationships: shared infrastructure or money moving between rings."""
    owner = {a: g["ring_id"] for g in groups for a in g["members"]}
    links: dict[tuple[str, str], dict] = {}
    dev, ip = account_entity_links(t.transactions)
    for df, key, kind in ((dev, "device_id", "shared_device"), (ip, "ip_id", "shared_ip")):
        df = df[df["account_id"].isin(owner)]
        deg = df.groupby(key)["account_id"].nunique()
        df = df[df[key].isin(deg[deg <= max_entity_degree].index)].assign(ring=lambda d: d["account_id"].map(owner))
        for _ent, g in df.groupby(key):
            rings = sorted(set(g["ring"]))
            for i in range(len(rings)):
                for j in range(i + 1, len(rings)):
                    l = links.setdefault(
                        (rings[i], rings[j]),
                        {"source": rings[i], "target": rings[j], "shared_devices": 0, "shared_ips": 0, "transfers": 0, "transfer_value": 0.0},
                    )
                    l["shared_devices" if kind == "shared_device" else "shared_ips"] += 1
    tr = t.transactions[(t.transactions["tx_type"] == "transfer") & t.transactions["src_account"].isin(owner) & t.transactions["dst_account"].isin(owner)]
    tr = tr.assign(rs=tr["src_account"].map(owner), rd=tr["dst_account"].map(owner))
    tr = tr[tr["rs"] != tr["rd"]]
    for (a, b), g in tr.groupby(["rs", "rd"]):
        k = tuple(sorted((a, b)))
        l = links.setdefault(k, {"source": k[0], "target": k[1], "shared_devices": 0, "shared_ips": 0, "transfers": 0, "transfer_value": 0.0})
        l["transfers"] += int(len(g))
        l["transfer_value"] += round(float(g["amount"].sum()), 2)
    return list(links.values())


def evaluate_rings(groups: list[dict], accounts: pd.DataFrame, focus_accounts: set[str] | None = None) -> dict:
    """Compare detected rings with ground-truth rings (synthetic data only).

    A detected ring *matches* a true ring when their member Jaccard similarity >= 0.5.
    ``focus_accounts`` restricts the true rings to those mostly made of the given accounts
    (e.g. test-period accounts, whose scores were never seen in training).
    """
    gt = accounts[accounts["ring_id"].notna()].groupby("ring_id")["account_id"].apply(set).to_dict()
    if focus_accounts is not None:
        gt = {k: v for k, v in gt.items() if len(v & focus_accounts) >= 0.5 * len(v)}
    rings = [set(g["members"]) for g in groups if g["status"] == "ring"]
    fraud = set(accounts.loc[accounts["is_fraud"] == 1, "account_id"])

    def jacc(a, b):
        return len(a & b) / len(a | b)

    all_flagged = set().union(*rings) if rings else set()
    matched_true = {k for k, v in gt.items() if any(jacc(v, r) >= 0.5 for r in rings)}
    if focus_accounts is not None:  # precision is judged on detected rings made mostly of focus accounts
        rings = [r for r in rings if len(r & focus_accounts) >= 0.5 * len(r)]
    all_gt = accounts[accounts["ring_id"].notna()].groupby("ring_id")["account_id"].apply(set).to_list()
    matched_det = sum(1 for r in rings if any(jacc(v, r) >= 0.5 for v in all_gt))
    flagged = set().union(*rings) if rings else set()
    gt_members = set().union(*gt.values()) if gt else set()
    return {
        "true_rings": len(gt),
        "detected_rings": len(rings),
        "ring_precision": round(matched_det / len(rings), 4) if rings else None,
        "ring_recall": round(len(matched_true) / len(gt), 4) if gt else None,
        "member_precision": round(len(flagged & fraud) / len(flagged), 4) if flagged else None,
        "member_recall": round(len(all_flagged & gt_members) / len(gt_members), 4) if gt_members else None,
        "match_rule": "Jaccard(member sets) >= 0.5",
    }


def config_dict(cfg: RingConfig) -> dict:
    return asdict(cfg)
