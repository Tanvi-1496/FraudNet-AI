"""Evaluation metrics for imbalanced binary classification.

Accuracy is deliberately *not* the headline metric: with ~8 % fraud, predicting
"legitimate" for everything scores ~92 % accuracy and catches nothing. PR-AUC and
fraud-class recall are the primary metrics.
"""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)


def best_f1_threshold(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Threshold maximising fraud-class F1. Must only ever be called on *validation* data."""
    p, r, t = precision_recall_curve(y_true, y_score)
    f1 = 2 * p * r / np.clip(p + r, 1e-12, None)
    i = int(np.nanargmax(f1[:-1])) if len(t) else 0
    return float(t[i]) if len(t) else 0.5


def _downsample(xs: np.ndarray, ys: np.ndarray, n: int = 60) -> list[dict]:
    if len(xs) <= n:
        idx = np.arange(len(xs))
    else:
        idx = np.unique(np.linspace(0, len(xs) - 1, n).round().astype(int))
    return [{"x": round(float(xs[i]), 4), "y": round(float(ys[i]), 4)} for i in idx]


def evaluate(y_true: np.ndarray, y_score: np.ndarray, threshold: float) -> dict:
    y_true = np.asarray(y_true).astype(int)
    y_score = np.asarray(y_score, dtype=float)
    y_pred = (y_score >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    has_both = len(np.unique(y_true)) == 2
    p, r, _ = precision_recall_curve(y_true, y_score) if has_both else (np.array([1.0]), np.array([0.0]), None)
    fpr_c, tpr_c, _ = roc_curve(y_true, y_score) if has_both else (np.array([0.0]), np.array([0.0]), None)
    return {
        "n": int(len(y_true)),
        "positives": int(y_true.sum()),
        "threshold": round(float(threshold), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_score)), 4) if has_both else None,
        "roc_auc": round(float(roc_auc_score(y_true, y_score)), 4) if has_both else None,
        "false_positive_rate": round(float(fp / max(fp + tn, 1)), 4),
        "false_negative_rate": round(float(fn / max(fn + tp, 1)), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "baseline_pr_auc": round(float(y_true.mean()), 4),  # PR-AUC of a random classifier
        "pr_curve": _downsample(r[::-1], p[::-1]),
        "roc_curve": _downsample(fpr_c, tpr_c),
    }
