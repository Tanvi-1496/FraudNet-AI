"""Leak-free temporal training and evaluation of all five models.

Temporal protocol
-----------------
Accounts are assigned to a split by the day of their **first** transaction::

    train : first active before day 100     -> graph/features from transactions before day 108
    val   : first active in [100, 130)      -> graph/features from transactions before day 130
    test  : first active on/after day 130   -> graph/features from all transactions (to day 180)

Each split is scored on a snapshot that contains no transaction from after its cut-off,
so no model ever sees the future of the accounts it is judged on. The models are
*inductive*: they are trained once on the training snapshot and applied unchanged to the
later snapshots, exactly as they would be applied to tomorrow's new accounts.

Labels are "known at the cut-off": a fraud account counts as positive in a snapshot only
once it has taken part in at least one fraudulent transaction before that cut-off. Fraud
accounts with no fraudulent activity yet are excluded from that snapshot's loss and
metrics (they are indistinguishable from legitimate accounts at that time).

Thresholds are chosen on validation (max fraud-class F1) and then frozen for test.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import torch
from imblearn.over_sampling import SMOTE
from imblearn.pipeline import Pipeline as ImbPipeline
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score

from fraudnet.config import ExperimentConfig
from fraudnet.features import BEHAVIOUR_FEATURES, GRAPH_FEATURES, Tables, all_features
from fraudnet.graph.build import GraphSnapshot, build_hetero_graph
from fraudnet.models.gnn import FocalLoss, HeteroGNN
from fraudnet.models.preprocess import FeaturePreprocessor
from fraudnet.training.evaluate import best_f1_threshold, evaluate

log = logging.getLogger("fraudnet.train")

MODEL_INFO = {
    "logistic_regression": {
        "label": "Logistic Regression",
        "family": "Tabular baseline",
        "features": "behavioural",
        "imbalance": "SMOTE oversampling (training fold only)",
    },
    "random_forest": {"label": "Random Forest", "family": "Tabular baseline", "features": "behavioural", "imbalance": "class_weight=balanced_subsample"},
    "random_forest_graph": {
        "label": "Random Forest + Graph Features",
        "family": "Engineered graph features",
        "features": "behavioural + 8 graph features",
        "imbalance": "class_weight=balanced_subsample",
    },
    "graphsage": {
        "label": "GraphSAGE",
        "family": "Graph neural network",
        "features": "behavioural + learned neighbourhood",
        "imbalance": "focal loss (gamma=2, class-balanced alpha)",
    },
    "gat": {
        "label": "Graph Attention Network",
        "family": "Graph neural network",
        "features": "behavioural + attention-weighted neighbourhood",
        "imbalance": "focal loss (gamma=2, class-balanced alpha)",
    },
}
TABULAR_COLUMNS = {
    "logistic_regression": BEHAVIOUR_FEATURES,
    "random_forest": BEHAVIOUR_FEATURES,
    "random_forest_graph": BEHAVIOUR_FEATURES + GRAPH_FEATURES,
}


@dataclass
class Split:
    name: str
    cutoff: pd.Timestamp | None
    features: pd.DataFrame  # every account present in the snapshot
    eval_ids: pd.Index  # accounts evaluated in this split
    y: np.ndarray  # labels for eval_ids


def first_activity(tx: pd.DataFrame) -> pd.Series:
    s = pd.concat(
        [
            tx[["src_account", "timestamp"]].set_axis(["account_id", "timestamp"], axis=1),
            tx[["dst_account", "timestamp"]].set_axis(["account_id", "timestamp"], axis=1),
        ]
    ).dropna()
    return s.groupby("account_id")["timestamp"].min()


def labels_at(t: Tables, cutoff: pd.Timestamp | None) -> pd.Series:
    """1 = fraud account with fraudulent activity before cutoff, 0 = legitimate, NaN = not yet observable."""
    acc = t.accounts.set_index("account_id")["is_fraud"].astype(float)
    tx = t.snapshot_tx(cutoff)
    fr = tx[tx["is_fraud"] == 1]
    involved = set(fr["src_account"].dropna()) | set(fr["dst_account"].dropna())
    lab = acc.copy()
    pending = (acc == 1) & ~acc.index.isin(list(involved))
    lab[pending] = np.nan
    return lab


def prepare_splits(t: Tables, cfg: ExperimentConfig) -> dict[str, Split]:
    start = t.transactions["timestamp"].min().normalize()
    t1 = start + pd.Timedelta(days=cfg.split.train_end_day)
    t2 = start + pd.Timedelta(days=cfg.split.val_end_day)
    first = first_activity(t.transactions)
    bounds = {"train": (None, t1, t1), "val": (t1, t2, t2), "test": (t2, None, None)}
    splits = {}
    for name, (lo, hi, cutoff) in bounds.items():
        members = first[((first >= lo) if lo is not None else True) & ((first < hi) if hi is not None else True)].index
        lab = labels_at(t, cutoff).reindex(members)
        lab = lab.dropna()
        feats = all_features(t, cutoff, cfg.rings.max_entity_degree)
        ids = lab.index.intersection(feats.index)
        splits[name] = Split(name, cutoff, feats, ids, lab.loc[ids].to_numpy().astype(int))
        log.info("split %s: %d accounts, %d fraud (cutoff=%s)", name, len(ids), int(splits[name].y.sum()), cutoff)
    return splits


# ---------------------------------------------------------------- tabular baselines
def _fit_tabular(name: str, splits: dict[str, Split], seed: int):
    cols = TABULAR_COLUMNS[name]
    tr, va = splits["train"], splits["val"]
    pre = FeaturePreprocessor(cols).fit(tr.features.loc[tr.eval_ids])
    xtr, xva = pre.transform(tr.features.loc[tr.eval_ids]), pre.transform(va.features.loc[va.eval_ids])
    if name == "logistic_regression":
        grid = [{"C": c} for c in (0.05, 0.3, 1.0)]

        def make(hp):
            return ImbPipeline([("smote", SMOTE(random_state=seed)), ("clf", LogisticRegression(C=hp["C"], max_iter=3000))])
    else:
        grid = [{"max_depth": d, "min_samples_leaf": l} for d in (None, 12) for l in (1, 4)]

        def make(hp):
            return RandomForestClassifier(n_estimators=400, class_weight="balanced_subsample", n_jobs=-1, random_state=seed, **hp)

    best = None
    for hp in grid:
        m = make(hp).fit(xtr, tr.y)
        ap = average_precision_score(va.y, m.predict_proba(xva)[:, 1])
        log.info("%s %s val PR-AUC=%.4f", name, hp, ap)
        if best is None or ap > best[0]:
            best = (ap, hp, m)
    _, hp, model = best
    return {"pre": pre, "model": model, "columns": cols, "hyperparameters": hp, "grid": grid}


def tabular_scores(bundle: dict, features: pd.DataFrame) -> np.ndarray:
    return bundle["model"].predict_proba(bundle["pre"].transform(features))[:, 1]


def tabular_importance(name: str, bundle: dict) -> list[dict]:
    m = bundle["model"]
    if name == "logistic_regression":
        vals = m.named_steps["clf"].coef_[0]
        kind = "coefficient (standardised)"
    else:
        vals = m.feature_importances_
        kind = "mean decrease in impurity"
    order = np.argsort(-np.abs(vals))
    return [{"feature": bundle["columns"][i], "importance": round(float(vals[i]), 5), "kind": kind} for i in order]


# ---------------------------------------------------------------- GNNs
def build_snapshot(t: Tables, split: Split, pre: FeaturePreprocessor) -> GraphSnapshot:
    return build_hetero_graph(t, split.cutoff, pre.frame(split.features[BEHAVIOUR_FEATURES]))


def gnn_scores(model: HeteroGNN, snap: GraphSnapshot, return_attention: bool = False):
    model.eval()
    with torch.no_grad():
        out = model(snap.data.x_dict, snap.data.edge_index_dict, return_attention=return_attention)
    logits, att = out if return_attention else (out, None)
    probs = torch.sigmoid(logits).numpy()
    return (probs, att) if return_attention else probs


def _train_gnn(kind: str, snaps: dict[str, GraphSnapshot], splits: dict[str, Split], cfg: ExperimentConfig):
    g = cfg.gnn
    torch.manual_seed(cfg.seed)
    np.random.seed(cfg.seed)
    tr_snap, va_snap = snaps["train"], snaps["val"]
    in_dims = {nt: tr_snap.data[nt].x.shape[1] for nt in tr_snap.data.node_types}
    edge_types = list(tr_snap.data.edge_types)
    hp = {
        "hidden": g.hidden_dim,
        "num_layers": g.num_layers,
        "dropout": g.dropout,
        "heads": g.gat_heads,
        "lr": g.lr,
        "weight_decay": g.weight_decay,
        "focal_gamma": g.focal_gamma,
        "max_epochs": g.epochs,
        "patience": g.patience,
    }
    model = HeteroGNN(in_dims, edge_types, hidden=g.hidden_dim, num_layers=g.num_layers, conv=kind, heads=g.gat_heads, dropout=g.dropout)
    opt = torch.optim.Adam(model.parameters(), lr=g.lr, weight_decay=g.weight_decay)
    tr = splits["train"]
    idx = torch.tensor(tr_snap.account_pos(tr.eval_ids), dtype=torch.long)
    y = torch.tensor(tr.y, dtype=torch.float32)
    alpha = float(np.clip(1 - tr.y.mean(), 0.5, 0.95))
    hp["focal_alpha"] = round(alpha, 3)
    loss_fn = FocalLoss(alpha=alpha, gamma=g.focal_gamma)
    va = splits["val"]
    va_pos = va_snap.account_pos(va.eval_ids)
    best_ap, best_state, best_epoch, bad, history = -1.0, None, 0, 0, []
    for epoch in range(1, g.epochs + 1):
        model.train()
        opt.zero_grad()
        logits = model(tr_snap.data.x_dict, tr_snap.data.edge_index_dict)
        loss = loss_fn(logits[idx], y)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
        opt.step()
        if epoch % 5 == 0:
            ap = average_precision_score(va.y, gnn_scores(model, va_snap)[va_pos])
            history.append({"epoch": epoch, "loss": round(loss.item(), 5), "val_pr_auc": round(float(ap), 4)})
            if ap > best_ap + 1e-4:
                best_ap, best_epoch, bad = ap, epoch, 0
                best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            else:
                bad += 5
                if bad >= g.patience:
                    break
    model.load_state_dict(best_state)
    hp["best_epoch"] = best_epoch
    log.info("%s best val PR-AUC=%.4f at epoch %d", kind, best_ap, best_epoch)
    return model, {"in_dims": in_dims, "edge_types": edge_types, "hyperparameters": hp, "history": history}


# ---------------------------------------------------------------- orchestration
def train_all(t: Tables, cfg: ExperimentConfig, out_dir: Path, data_summary: dict | None = None) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    splits = prepare_splits(t, cfg)
    results: dict[str, dict] = {}

    def record(name: str, val_scores: np.ndarray, test_scores: np.ndarray, extra: dict, seconds: float):
        thr = best_f1_threshold(splits["val"].y, val_scores)
        results[name] = {
            **MODEL_INFO[name],
            "name": name,
            "threshold": round(thr, 4),
            "validation": evaluate(splits["val"].y, val_scores, thr),
            "test": evaluate(splits["test"].y, test_scores, thr),
            "train_seconds": round(seconds, 1),
            **extra,
        }
        log.info("%s test: %s", name, {k: results[name]["test"][k] for k in ("precision", "recall", "f1", "pr_auc", "roc_auc")})

    for name in TABULAR_COLUMNS:
        s = time.time()
        bundle = _fit_tabular(name, splits, cfg.seed)
        vs = tabular_scores(bundle, splits["val"].features.loc[splits["val"].eval_ids])
        ts = tabular_scores(bundle, splits["test"].features.loc[splits["test"].eval_ids])
        record(
            name,
            vs,
            ts,
            {"hyperparameters": bundle["hyperparameters"], "search_space": bundle["grid"], "feature_importance": tabular_importance(name, bundle)[:15]},
            time.time() - s,
        )
        bundle["threshold"] = results[name]["threshold"]
        joblib.dump(bundle, out_dir / f"{name}.joblib")

    gnn_pre = FeaturePreprocessor(BEHAVIOUR_FEATURES).fit(splits["train"].features.loc[splits["train"].eval_ids])
    snaps = {k: build_snapshot(t, s, gnn_pre) for k, s in splits.items()}
    joblib.dump(gnn_pre, out_dir / "gnn_preprocessor.joblib")
    for kind, name in (("sage", "graphsage"), ("gat", "gat")):
        s = time.time()
        model, meta = _train_gnn(kind, snaps, splits, cfg)
        vs = gnn_scores(model, snaps["val"])[snaps["val"].account_pos(splits["val"].eval_ids)]
        ts = gnn_scores(model, snaps["test"])[snaps["test"].account_pos(splits["test"].eval_ids)]
        record(name, vs, ts, {"hyperparameters": meta["hyperparameters"], "training_history": meta["history"]}, time.time() - s)
        torch.save(
            {
                "state_dict": model.state_dict(),
                "kind": kind,
                "in_dims": meta["in_dims"],
                "edge_types": meta["edge_types"],
                "hyperparameters": meta["hyperparameters"],
                "threshold": results[name]["threshold"],
            },
            out_dir / f"{name}.pt",
        )

    production = max(results, key=lambda n: results[n]["validation"]["pr_auc"] or 0)
    metrics = {
        "run_id": time.strftime("run-%Y%m%d-%H%M%S"),
        "created_at": pd.Timestamp.now("UTC").isoformat(),
        "seconds": round(time.time() - t0, 1),
        "config": cfg.to_dict(),
        "data": data_summary or {},
        "data_is_synthetic": True,
        "splits": {
            k: {
                "accounts": int(len(s.eval_ids)),
                "fraud": int(s.y.sum()),
                "fraud_rate": round(float(s.y.mean()), 4),
                "cutoff": None if s.cutoff is None else s.cutoff.isoformat(),
            }
            for k, s in splits.items()
        },
        "selection_rule": "Production model = highest validation PR-AUC; thresholds = max validation F1. Test set untouched by selection.",
        "production_model": production,
        "models": results,
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str))
    # drift reference: training-snapshot feature distribution
    splits["train"].features.loc[splits["train"].eval_ids].to_csv(out_dir / "train_reference.csv")
    return metrics
