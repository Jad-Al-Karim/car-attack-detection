"""Metrics (B9). Headline = macro-F1. Never ranked by training time.

Binary view: a frame counts as "attack" when the model predicts any class other than Normal.
"""

from __future__ import annotations

import numpy as np

from . import config

NORMAL = config.CLASSES.index(config.NORMAL)


def confusion(y_true: np.ndarray, y_pred: np.ndarray, k: int = len(config.CLASSES)) -> np.ndarray:
    codes = np.asarray(y_true, dtype=np.int64) * k + np.asarray(y_pred, dtype=np.int64)
    return np.bincount(codes, minlength=k * k).reshape(k, k)


def metrics_from_confusion(cm: np.ndarray) -> dict:
    cm = np.asarray(cm, dtype=np.int64)
    tp = np.diag(cm).astype(float)
    support = cm.sum(axis=1).astype(float)
    predicted = cm.sum(axis=0).astype(float)
    precision = np.divide(tp, predicted, out=np.zeros_like(tp), where=predicted > 0)
    recall = np.divide(tp, support, out=np.zeros_like(tp), where=support > 0)
    denom = precision + recall
    f1 = np.divide(2 * precision * recall, denom, out=np.zeros_like(tp), where=denom > 0)
    present = support > 0  # macro over classes present in y_true
    total = cm.sum()

    is_attack = np.ones(len(cm), dtype=bool)
    is_attack[NORMAL] = False
    attack_rows = cm[is_attack]
    normal_row = cm[NORMAL]
    tp_bin = attack_rows[:, is_attack].sum()
    fn_bin = attack_rows[:, NORMAL].sum()
    fp_bin = normal_row[is_attack].sum()
    return {
        "frames": int(total),
        "accuracy": float(tp.sum() / total) if total else 0.0,
        "macro_f1": float(f1[present].mean()) if present.any() else 0.0,
        "errors": int(total - tp.sum()),
        "per_class": {
            c: {"precision": float(precision[i]), "recall": float(recall[i]), "f1": float(f1[i]), "support": int(support[i])}
            for i, c in enumerate(config.CLASSES)
        },
        "binary": {
            "attack_recall": float(tp_bin / (tp_bin + fn_bin)) if tp_bin + fn_bin else None,
            "attack_precision": float(tp_bin / (tp_bin + fp_bin)) if tp_bin + fp_bin else None,
            "normal_fpr": float(fp_bin / normal_row.sum()) if normal_row.sum() else None,
            "false_alarms": int(fp_bin),
            "missed_attacks": int(fn_bin),
        },
        "confusion_matrix": cm.tolist(),
    }


def evaluate(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    return metrics_from_confusion(confusion(y_true, y_pred))


def false_alarm_rate(y_pred_on_normal: np.ndarray) -> float:
    """Share of Normal-only frames (e.g. normal_run_data.txt) predicted as any attack."""
    y = np.asarray(y_pred_on_normal)
    return float(np.mean(y != NORMAL)) if len(y) else 0.0


def fuzzy_slice(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    """Fuzzy-vs-Normal inside the Fuzzy capture's test frames (N6: the non-trivial pair)."""
    fz = config.CLASSES.index("Fuzzy")
    is_f, is_n = y_true == fz, y_true == NORMAL
    return {
        "fuzzy_recall": float(np.mean(y_pred[is_f] == fz)) if is_f.any() else None,
        "fuzzy_frames": int(is_f.sum()),
        "normal_fpr": float(np.mean(y_pred[is_n] != NORMAL)) if is_n.any() else None,
        "normal_frames": int(is_n.sum()),
    }
