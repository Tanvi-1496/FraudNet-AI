"""Account-level explanations.

Methods, matched to model type:

* **Random Forest** – exact TreeSHAP values (``shap.TreeExplainer``) for the fraud class.
* **Logistic Regression** – exact linear contributions ``coef_j * x_j`` in the standardised
  feature space (equal to SHAP values for a linear model with independent features).
* **GraphSAGE / GAT** – gradient × input on the account's own features: how much each
  feature, as the model sees it after message passing, pushes the fraud logit up or down.
* **GAT attention** – attention coefficients of the final layer, per relation, showing which
  neighbouring accounts, devices, IPs and merchants the model attended to.

Graph evidence (suspicious neighbours, shared infrastructure, ring typologies) is model-free
and comes from the transaction graph itself. The narrative combines all of it into plain
English for non-technical analysts.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from fraudnet.features import FEATURE_DESCRIPTIONS, Tables, account_entity_links
from fraudnet.graph.build import GraphSnapshot
from fraudnet.models.gnn import HeteroGNN

RELATION_LABELS = {
    "received_from": "sent money to this account",
    "transfers_to": "received money from this account",
    "device_of": "device used by this account",
    "ip_of": "IP address used by this account",
    "paid_by": "merchant paid by this account",
    "owns": "customer owning this account",
}


def _fmt(feature: str, value: float) -> str:
    if feature.endswith("_share") or feature in {"kyc_score"}:
        return f"{value:.0%}" if feature != "kyc_score" else f"{value:.2f}"
    if feature.startswith("log_"):
        return f"{np.expm1(value):,.0f}"
    if abs(value - round(value)) < 1e-9:
        return f"{value:,.0f}"
    return f"{value:,.2f}"


def _contrib_rows(columns, contrib, raw_row: pd.Series, top: int) -> list[dict]:
    order = np.argsort(-np.abs(contrib))[:top]
    return [
        {
            "feature": columns[i],
            "description": FEATURE_DESCRIPTIONS.get(columns[i], columns[i]),
            "value": round(float(raw_row[columns[i]]), 4),
            "display_value": _fmt(columns[i], float(raw_row[columns[i]])),
            "contribution": round(float(contrib[i]), 5),
            "direction": "increases risk" if contrib[i] > 0 else "decreases risk",
        }
        for i in order
    ]


@lru_cache(maxsize=4)
def _tree_explainer(model_id: int, model):
    import shap

    return shap.TreeExplainer(model)


def tabular_contributions(name: str, bundle: dict, raw_row: pd.DataFrame, top: int = 8) -> dict:
    cols = bundle["columns"]
    x = bundle["pre"].transform(raw_row)
    if name == "logistic_regression":
        clf = bundle["model"].named_steps["clf"]
        contrib = clf.coef_[0] * x[0]
        method = "Exact linear contribution (coefficient × standardised value), log-odds units"
    else:
        sv = _tree_explainer(id(bundle["model"]), bundle["model"]).shap_values(x)
        sv = np.asarray(sv)
        contrib = sv[0, :, 1] if sv.ndim == 3 else (sv[1][0] if isinstance(sv, list) else sv[0])
        method = "TreeSHAP (exact Shapley values for the fraud class), probability units"
    return {"method": method, "features": _contrib_rows(cols, contrib, raw_row.iloc[0], top)}


def gnn_saliency(model: HeteroGNN, snap: GraphSnapshot, pos: int, columns: list[str], raw_row: pd.Series, top: int = 8) -> dict:
    model.eval()
    x_dict = {k: v.clone() for k, v in snap.data.x_dict.items()}
    x_dict["account"].requires_grad_(True)
    logits = model(x_dict, snap.data.edge_index_dict)
    logits[pos].backward()
    grad = x_dict["account"].grad[pos].numpy()
    contrib = grad * x_dict["account"][pos].detach().numpy()
    return {
        "method": "Gradient × input on the account's own features (after graph message passing), logit units",
        "features": _contrib_rows(columns, contrib, raw_row, top),
    }


def attention_neighbours(attention: dict, snap: GraphSnapshot, pos: int, risk: pd.Series, top: int = 10) -> list[dict]:
    """Highest-attention neighbours of one account in the final GAT layer."""
    rows = []
    for (src_t, rel, dst_t), (ei, alpha) in attention.items():
        if dst_t != "account":
            continue
        m = ei[1] == pos
        if not bool(m.any()):
            continue
        srcs, a = ei[0][m].numpy(), alpha[m].numpy()
        ids = snap.index[src_t][srcs]
        for nid, w in zip(ids, a, strict=False):
            rows.append(
                {
                    "id": str(nid),
                    "type": src_t,
                    "relation": rel,
                    "relation_label": RELATION_LABELS.get(rel, rel),
                    "attention": round(float(w), 4),
                    "risk": round(float(risk.get(nid, 0.0)), 4) if src_t == "account" else None,
                }
            )
    rows.sort(key=lambda r: -r["attention"])
    return rows[:top]


def graph_evidence(t: Tables, account_id: str, risk: pd.Series, high: float, max_entity_degree: int = 15) -> dict:
    tx = t.transactions
    dev, ip = account_entity_links(tx)
    out = {}
    for links, key, name in ((dev, "device_id", "devices"), (ip, "ip_id", "ips")):
        mine = links.loc[links["account_id"] == account_id, key].unique()
        others = links[links[key].isin(mine) & (links["account_id"] != account_id)]
        deg = links[links[key].isin(mine)].groupby(key)["account_id"].nunique()
        items = []
        for e in mine:
            n = int(deg.get(e, 1))
            accs = others.loc[others[key] == e, "account_id"].unique().tolist()
            items.append(
                {
                    "id": e,
                    "accounts": n,
                    "hub": n > max_entity_degree,
                    "other_accounts": sorted(accs, key=lambda a: -risk.get(a, 0))[:8] if n <= max_entity_degree else [],
                }
            )
        out[name] = items
    tr = tx[(tx["tx_type"] == "transfer") & ((tx["src_account"] == account_id) | (tx["dst_account"] == account_id))]
    cp = pd.concat(
        [
            tr.loc[tr["src_account"] == account_id, ["dst_account", "amount"]].set_axis(["cp", "amount"], axis=1).assign(direction="out"),
            tr.loc[tr["dst_account"] == account_id, ["src_account", "amount"]].set_axis(["cp", "amount"], axis=1).assign(direction="in"),
        ]
    )
    agg = cp.groupby(["cp", "direction"])["amount"].agg(["size", "sum"]).reset_index()
    neighbours = []
    for r in agg.itertuples(index=False):
        neighbours.append(
            {
                "account_id": r.cp,
                "direction": r.direction,
                "transfers": int(r.size),
                "amount": round(float(r.sum), 2),
                "risk": round(float(risk.get(r.cp, 0.0)), 4),
            }
        )
    neighbours.sort(key=lambda r: -r["risk"])
    shared_with = {a for items in out.values() for it in items for a in it["other_accounts"]}
    out["transfer_counterparties"] = neighbours[:15]
    out["suspicious_neighbours"] = sorted(
        [{"account_id": a, "risk": round(float(risk.get(a, 0)), 4), "link": "shared device/IP"} for a in shared_with if risk.get(a, 0) >= high]
        + [{"account_id": n["account_id"], "risk": n["risk"], "link": f"transfers ({n['direction']})"} for n in neighbours if n["risk"] >= high],
        key=lambda r: -r["risk"],
    )[:12]
    return out


def narrative(
    account_id: str, score: float, tier: str, model_label: str, top_features: list[dict], evidence: dict, ring: dict | None, attention: list[dict]
) -> list[str]:
    """Plain-English explanation for analysts."""
    lines = [f"{account_id} has a {tier.upper()} fraud risk score of {score:.0%} from the {model_label} model."]
    ups = [f for f in top_features if f["contribution"] > 0][:3]
    if ups:
        parts = [f"{f['description'].lower()} ({f['display_value']})" for f in ups]
        lines.append("The biggest drivers of this score are: " + "; ".join(parts) + ".")
    downs = [f for f in top_features if f["contribution"] < 0][:2]
    if downs:
        lines.append("Factors lowering the risk: " + "; ".join(f"{f['description'].lower()} ({f['display_value']})" for f in downs) + ".")
    shared_dev = [d for d in evidence.get("devices", []) if not d["hub"] and d["accounts"] > 1]
    if shared_dev:
        n_acc = len({a for d in shared_dev for a in d["other_accounts"]})
        lines.append(f"It shares {len(shared_dev)} device(s) with {n_acc} other account(s), which is unusual outside a household.")
    sus = evidence.get("suspicious_neighbours", [])
    if sus:
        ids = list(dict.fromkeys(s["account_id"] for s in sus))
        lines.append(f"It is directly connected to {len(ids)} other high-risk account(s), e.g. {', '.join(ids[:3])}.")
    if ring:
        typ = ", ".join(v["label"].lower() for v in ring.get("typologies", {}).values())
        lines.append(f"It belongs to {ring['ring_id']} ({ring['size']} accounts, ring score {ring['score']:.0f}/100) showing: {typ}.")
    acc_att = [a for a in attention if a["type"] == "account"][:2]
    if acc_att:
        lines.append("The graph attention model focused most on " + ", ".join(f"{a['id']} ({a['relation_label']})" for a in acc_att) + ".")
    if tier in ("low", "medium") and not sus and not ring:
        lines.append("No strong network evidence links this account to known suspicious activity.")
    lines.append("This is decision support, not a verdict: an analyst should review the evidence before taking action.")
    return lines


def account_flow_summary(t: Tables, account_id: str) -> dict:
    tx = t.transactions
    mine = tx[(tx["src_account"] == account_id) | (tx["dst_account"] == account_id)]
    return {
        "transactions": int(len(mine)),
        "money_in": round(float(mine.loc[mine["dst_account"] == account_id, "amount"].sum()), 2),
        "money_out": round(float(mine.loc[mine["src_account"] == account_id, "amount"].sum()), 2),
        "first_seen": None if mine.empty else mine["timestamp"].min().isoformat(),
        "last_seen": None if mine.empty else mine["timestamp"].max().isoformat(),
    }
