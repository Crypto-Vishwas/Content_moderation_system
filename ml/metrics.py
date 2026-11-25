"""Metric helpers shared by the DistilBERT evaluation and the TF-IDF baseline."""

import time
from typing import Callable, Dict, List, Sequence

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)


def classification_metrics(y_true: Sequence[int], scores: Sequence[float], threshold: float = 0.5) -> Dict:
    y_true = np.asarray(y_true).astype(int)
    scores = np.asarray(scores, dtype=float)
    y_pred = (scores >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    out = {
        "threshold": threshold,
        "n": int(len(y_true)),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, zero_division=0)),
        "false_positive_rate": float(fp / (fp + tn)) if (fp + tn) else 0.0,
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }
    if len(np.unique(y_true)) == 2:
        out["roc_auc"] = float(roc_auc_score(y_true, scores))
        out["pr_auc"] = float(average_precision_score(y_true, scores))
    return out


def threshold_sweep(y_true: Sequence[int], scores: Sequence[float], thresholds=None) -> List[Dict]:
    """Precision/recall/F1 at several thresholds — used to choose moderation cut-offs on validation data."""
    thresholds = thresholds if thresholds is not None else [round(t, 2) for t in np.arange(0.1, 0.95, 0.05)]
    rows = []
    for t in thresholds:
        m = classification_metrics(y_true, scores, threshold=t)
        rows.append({k: m[k] for k in ("threshold", "precision", "recall", "f1", "false_positive_rate")})
    return rows


def measure_latency(predict_one: Callable[[str], object], texts: Sequence[str], warmup: int = 3) -> Dict:
    """Single-message latency (what the moderation pipeline sees per e-mail)."""
    texts = list(texts)
    for t in texts[:warmup]:
        predict_one(t)
    times_ms = []
    for t in texts:
        start = time.perf_counter()
        predict_one(t)
        times_ms.append((time.perf_counter() - start) * 1000.0)
    arr = np.asarray(times_ms)
    return {
        "n": int(len(arr)),
        "mean_ms": float(arr.mean()),
        "p50_ms": float(np.percentile(arr, 50)),
        "p95_ms": float(np.percentile(arr, 95)),
        "max_ms": float(arr.max()),
    }
