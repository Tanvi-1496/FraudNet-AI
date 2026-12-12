"""Inference: load trained artifacts, score accounts and transactions.

Account risk comes from the trained models. Transaction risk combines the risk of the
accounts involved with transparent, per-transaction rule signals so an analyst can see
*why* a single payment was flagged.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import torch

from fraudnet.features import BEHAVIOUR_FEATURES, Tables, all_features
from fraudnet.graph.build import GraphSnapshot, build_hetero_graph
from fraudnet.models.gnn import HeteroGNN
from fraudnet.training.train import MODEL_INFO, TABULAR_COLUMNS, gnn_scores, tabular_scores

GNN_MODELS = ("graphsage", "gat")
ALL_MODELS = tuple(MODEL_INFO)


@dataclass
class ScoreResult:
    features: pd.DataFrame
    scores: pd.DataFrame  # one column per model, indexed by account_id
    snapshot: GraphSnapshot
    attention: dict | None


def required_artifacts() -> list[str]:
    """Files a complete training run writes; weights are not committed to git."""
    return ["metrics.json", "gnn_preprocessor.joblib", *(f"{n}.joblib" for n in TABULAR_COLUMNS), *(f"{n}.pt" for n in GNN_MODELS)]


def artifacts_complete(artifact_dir: str | Path) -> bool:
    d = Path(artifact_dir)
    return all((d / f).exists() for f in required_artifacts())


class Predictor:
    def __init__(self, artifact_dir: str | Path):
        self.dir = Path(artifact_dir)
        self.metrics = json.loads((self.dir / "metrics.json").read_text())
        self.tabular = {n: joblib.load(self.dir / f"{n}.joblib") for n in TABULAR_COLUMNS}
        self.gnn_pre = joblib.load(self.dir / "gnn_preprocessor.joblib")
        self.gnn: dict[str, HeteroGNN] = {}
        for name in GNN_MODELS:
            ck = torch.load(self.dir / f"{name}.pt", weights_only=False)
            hp = ck["hyperparameters"]
            m = HeteroGNN(
                ck["in_dims"],
                [tuple(e) for e in ck["edge_types"]],
                hidden=hp["hidden"],
                num_layers=hp["num_layers"],
                conv=ck["kind"],
                heads=hp["heads"],
                dropout=hp["dropout"],
            )
            m.load_state_dict(ck["state_dict"])
            m.eval()
            self.gnn[name] = m
        self.max_entity_degree = self.metrics["config"]["rings"]["max_entity_degree"]

    @property
    def production_model(self) -> str:
        return self.metrics["production_model"]

    def threshold(self, model: str) -> float:
        return float(self.metrics["models"][model]["threshold"])

    def score(self, t: Tables) -> ScoreResult:
        feats = all_features(t, None, self.max_entity_degree)
        scores = pd.DataFrame(index=feats.index)
        for name, bundle in self.tabular.items():
            scores[name] = tabular_scores(bundle, feats)
        snap = build_hetero_graph(t, None, self.gnn_pre.frame(feats[BEHAVIOUR_FEATURES]))
        scores["graphsage"] = gnn_scores(self.gnn["graphsage"], snap)
        gat, att = gnn_scores(self.gnn["gat"], snap, return_attention=True)
        scores["gat"] = gat
        return ScoreResult(features=feats, scores=scores, snapshot=snap, attention=att)


# ---------------------------------------------------------------- transaction risk
TX_RULES = {
    "sender_risk": "Sender account has high model risk",
    "receiver_risk": "Receiving account has high model risk",
    "amount_anomaly": "Amount far above the sender's usual amounts",
    "new_device": "First time the sender used this device",
    "anonymising_ip": "Sent from a VPN / hosting IP address",
    "high_risk_merchant": "Payment to a high-risk merchant category",
    "night_time": "Initiated between 00:00 and 05:59",
    "rapid_pass_through": "Moves on funds received in the previous 24 hours",
    "structuring": "Cash deposit just under the 1,000 reporting level",
}
RULE_WEIGHTS = {
    "amount_anomaly": 0.25,
    "new_device": 0.15,
    "anonymising_ip": 0.2,
    "high_risk_merchant": 0.2,
    "night_time": 0.1,
    "rapid_pass_through": 0.3,
    "structuring": 0.2,
}


def score_transactions(t: Tables, account_risk: pd.Series, risk_cut: float = 0.5) -> pd.DataFrame:
    """Vectorised transaction risk for every transaction in ``t``.

    risk = 0.55 * max(sender risk, receiver risk) + 0.45 * min(1, sum of fired rule weights)
    Rules only use information available *at or before* the transaction's timestamp.
    """
    tx = t.transactions.sort_values("timestamp", kind="stable").copy()
    src_r = tx["src_account"].map(account_risk).fillna(0.0)
    dst_r = tx["dst_account"].map(account_risk).fillna(0.0)
    flags = pd.DataFrame(index=tx.index)
    flags["sender_risk"] = src_r >= risk_cut
    flags["receiver_risk"] = (tx["tx_type"] == "transfer") & (dst_r >= risk_cut)

    # amount anomaly vs sender's own *previous* outgoing amounts (expanding, shifted: no look-ahead)
    out = tx[tx["src_account"].notna()]
    la = np.log1p(out["amount"])
    g = la.groupby(out["src_account"])
    n_prev = g.cumcount()
    mean_prev = (g.cumsum() - la) / n_prev.replace(0, np.nan)
    sq_prev = ((la**2).groupby(out["src_account"]).cumsum() - la**2) / n_prev.replace(0, np.nan)
    std_prev = np.sqrt((sq_prev - mean_prev**2).clip(lower=0)).clip(lower=0.35)
    z = (la - mean_prev) / std_prev
    flags["amount_anomaly"] = ((z > 2.5) & (n_prev >= 5)).reindex(tx.index, fill_value=False)

    actor = tx["src_account"].where(tx["src_account"].notna(), tx["dst_account"])
    has_dev = tx["device_id"].notna()
    first_pair = ~pd.DataFrame({"a": actor, "d": tx["device_id"]}).duplicated()
    prior = actor.groupby(actor).cumcount()
    flags["new_device"] = has_dev & first_pair & (prior >= 5)

    ip_type = tx["ip_id"].map(t.ips.set_index("ip_id")["ip_type"])
    flags["anonymising_ip"] = ip_type.isin(["vpn", "hosting"])
    hr = set(t.merchants.loc[t.merchants["is_high_risk"], "merchant_id"])
    flags["high_risk_merchant"] = tx["merchant_id"].isin(hr)
    flags["night_time"] = tx["src_account"].notna() & (tx["timestamp"].dt.hour < 6)
    flags["structuring"] = (tx["tx_type"] == "deposit") & (tx["channel"] == "cash") & tx["amount"].between(900, 999.99)

    # rapid pass-through: outgoing tx preceded by an incoming transfer (>= this amount * 0.7) within 24h
    ins = (
        tx[(tx["tx_type"] == "transfer")][["dst_account", "timestamp", "amount"]]
        .rename(columns={"dst_account": "acct", "timestamp": "in_ts", "amount": "in_amt"})
        .sort_values("in_ts")
    )
    outs = out[["src_account", "timestamp", "amount"]].rename(columns={"src_account": "acct"}).reset_index().sort_values("timestamp")
    m = pd.merge_asof(
        outs, ins, left_on="timestamp", right_on="in_ts", by="acct", direction="backward", tolerance=pd.Timedelta(hours=24), allow_exact_matches=False
    )
    rp = m["in_ts"].notna() & (m["amount"] >= 0.7 * m["in_amt"])
    flags["rapid_pass_through"] = pd.Series(rp.to_numpy(), index=m["index"]).reindex(tx.index, fill_value=False)

    rule = sum(flags[k].astype(float) * w for k, w in RULE_WEIGHTS.items()).clip(upper=1.0)
    acct = np.maximum(src_r, dst_r.where(tx["tx_type"] == "transfer", 0.0))
    risk = 0.55 * acct + 0.45 * rule
    mask = np.zeros(len(tx), dtype=np.int64)
    for bit, k in enumerate(TX_RULES):
        mask |= flags[k].to_numpy().astype(np.int64) << bit
    out_df = pd.DataFrame({"transaction_id": tx["transaction_id"], "risk_score": risk.round(4).to_numpy(), "reason_mask": mask})
    return out_df.set_index("transaction_id")


def decode_reasons(mask: int) -> list[dict]:
    return [{"code": k, "label": v} for bit, (k, v) in enumerate(TX_RULES.items()) if int(mask) >> bit & 1]


def risk_tier(score: float, high: float, critical: float = 0.85, medium_ratio: float = 0.5) -> str:
    if score >= critical:
        return "critical"
    if score >= high:
        return "high"
    if score >= high * medium_ratio:
        return "medium"
    return "low"
