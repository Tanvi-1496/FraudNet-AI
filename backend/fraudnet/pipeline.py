"""End-to-end ML pipeline without the web stack.

    python -m fraudnet.pipeline --out artifacts

Generates the seeded synthetic dataset, trains and evaluates all models, scores every
account, detects fraud rings, evaluates them against ground truth and writes
``metrics.json`` / ``rings.json`` to ``--out``. The API's bootstrap command runs the same
steps but reads and writes the database.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import pandas as pd

from fraudnet.config import DEFAULT_CONFIG, ExperimentConfig
from fraudnet.data.synthetic import generate
from fraudnet.features import Tables
from fraudnet.rings.detector import detect_rings, evaluate_rings
from fraudnet.scoring import Predictor
from fraudnet.training.train import first_activity, train_all

log = logging.getLogger("fraudnet.pipeline")


def tables_from_dataset(ds) -> Tables:
    return Tables(ds.accounts, ds.customers, ds.devices, ds.ips, ds.merchants, ds.transactions)


def ring_evaluation(t: Tables, groups: list[dict], cfg: ExperimentConfig) -> dict:
    """Ring metrics overall and restricted to test-period rings (never seen in training)."""
    start = t.transactions["timestamp"].min().normalize()
    first = first_activity(t.transactions)
    test_accounts = set(first[first >= start + pd.Timedelta(days=cfg.split.val_end_day)].index)
    return {
        "all_rings": evaluate_rings(groups, t.accounts),
        "test_period_rings": evaluate_rings(groups, t.accounts, focus_accounts=test_accounts),
        "note": "Ground truth exists only because the data is synthetic. 'all_rings' includes accounts whose "
                "scores are in-sample for the models; 'test_period_rings' only covers out-of-sample accounts.",
    }


def run(out: Path, cfg: ExperimentConfig = DEFAULT_CONFIG) -> dict:
    ds = generate(cfg.synthetic)
    t = tables_from_dataset(ds)
    metrics = train_all(t, cfg, out, ds.summary())
    pred = Predictor(out)
    res = pred.score(t)
    risk = res.scores[pred.production_model]
    groups = detect_rings(t, risk, cfg.rings, seed=cfg.seed)
    metrics["ring_detection"] = ring_evaluation(t, groups, cfg)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str))
    (out / "rings.json").write_text(json.dumps(groups, indent=2, default=str))
    return metrics


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("artifacts"))
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    m = run(args.out)
    for name, r in m["models"].items():
        t = r["test"]
        print(f"{r['label']:32s} PR-AUC={t['pr_auc']}  ROC-AUC={t['roc_auc']}  P={t['precision']}  R={t['recall']}  F1={t['f1']}")
    print("Ring detection:", json.dumps(m["ring_detection"], indent=2))


if __name__ == "__main__":
    main()
