"""Sampling, tuning and evaluation (B2, B3, B6, B9, N6; FIX_PLAN decisions 4, 6, 6b; defaults D2, D5).

- Normal is undersampled in the train part only; validation and test keep natural ratios (B3).
- Every model is trained on the same seeded sample of the undersampled train part.
- Each configuration is scored on the same seeded subsample of the validation part (D2).
- The test part is predicted only after all choices are made, and never feeds back (B2).
"""

from __future__ import annotations

import math
import time

import numpy as np

from . import config, evaluate, models
from .split import TEST, TRAIN, VAL

NORMAL = config.CLASSES.index(config.NORMAL)


class LeakageError(RuntimeError):
    pass


def undersample_normal(idx: np.ndarray, y: np.ndarray, seed: int = config.SEED) -> np.ndarray:
    """Keep every attack frame of `idx`; keep as many Normal frames as there are attack frames."""
    rng = np.random.default_rng(seed)
    attack = idx[y[idx] != NORMAL]
    normal = idx[y[idx] == NORMAL]
    keep = rng.choice(normal, size=min(len(normal), len(attack)), replace=False)
    return np.sort(np.concatenate([attack, keep]))


def sample(idx: np.ndarray, n: int, seed: int = config.SEED) -> np.ndarray:
    if len(idx) <= n:
        return np.sort(idx)
    return np.sort(np.random.default_rng(seed).choice(idx, size=n, replace=False))


def make_index_sets(part: np.ndarray, y: np.ndarray, cap: int, val_cap: int, seed: int = config.SEED) -> dict:
    train_full = undersample_normal(np.flatnonzero(part == TRAIN), y, seed)
    sets = {
        "train_full": train_full,
        "train_sample": sample(train_full, cap, seed),
        "val_sample": sample(np.flatnonzero(part == VAL), val_cap, seed),
        "test": np.flatnonzero(part == TEST),
    }
    check_no_leakage(sets, part)
    return sets


def check_no_leakage(sets: dict, part: np.ndarray) -> None:
    """Tuning/training rows must never be test rows (B2)."""
    test = set(sets["test"].tolist()) if len(sets["test"]) < 50_000 else None
    for name in ("train_full", "train_sample", "val_sample"):
        idx = sets[name]
        if np.any(part[idx] == TEST) or (test is not None and test & set(idx.tolist())):
            raise LeakageError(f"{name} contains test rows")
    if np.any(part[sets["train_sample"]] != TRAIN) or np.any(part[sets["val_sample"]] != VAL):
        raise LeakageError("train/val samples drawn from the wrong part")


def probe_svc_cap(X, y, pool: np.ndarray, caps: list[int], budget_s: float, seed: int = config.SEED) -> dict:
    """Largest cap at which one SVC fit is predicted to take <= budget_s (decision 6).

    Times the slowest grid point on two small samples of the training pool and extrapolates.
    """
    spec = models.SPEC_BY_NAME["SVM (RBF)"]
    params = {"C": max(p["C"] for p in spec.grid), "gamma": "scale"}
    sizes = [min(10_000, len(pool)), min(20_000, len(pool))]
    times = []
    for n in sizes:
        idx = sample(pool, n, seed)
        t = time.perf_counter()
        spec.make(params).fit(X[idx], y[idx])
        times.append(max(time.perf_counter() - t, 1e-3))
    exponent = 2.0
    if sizes[1] > sizes[0]:
        exponent = min(max(math.log(times[1] / times[0]) / math.log(sizes[1] / sizes[0]), 1.0), 3.0)
    predicted = {c: times[1] * (c / sizes[1]) ** exponent for c in caps}
    ok = [c for c in caps if predicted[c] <= budget_s]
    chosen = max(ok) if ok else min(caps)
    return {"params": params, "sizes": sizes, "fit_s": times, "exponent": exponent,
            "predicted_fit_s": {str(c): p for c, p in predicted.items()}, "budget_s": budget_s, "chosen_cap": chosen}


def _fit_predict(model, X_tr, y_tr, X_ev):
    t = time.perf_counter()
    model.fit(X_tr, y_tr)
    fit_s = time.perf_counter() - t
    t = time.perf_counter()
    pred = model.predict(X_ev)
    return pred, fit_s, time.perf_counter() - t


def tune(spec: models.ModelSpec, X, y, sets: dict, log=print) -> tuple[object, dict, list[dict]]:
    """Fit every grid point on the train sample, score macro-F1 on the val sample.

    Ties keep the earlier grid point (deterministic). Returns (best fitted model, best params, rows).
    """
    tr, va = sets["train_sample"], sets["val_sample"]
    rows, best, best_score, best_params = [], None, -1.0, None
    for params in spec.grid:
        model = spec.make(params)
        pred, fit_s, pred_s = _fit_predict(model, X[tr], y[tr], X[va])
        score = evaluate.evaluate(y[va], pred)["macro_f1"]
        rows.append({"model": spec.name, "params": _jsonable(params), "val_macro_f1": score,
                     "fit_s": fit_s, "val_predict_s": pred_s})
        log(f"  {spec.name} {params}: val macro-F1 {score:.5f} (fit {fit_s:.1f}s)")
        if score > best_score:
            best, best_score, best_params = model, score, params
    return best, best_params, rows


def test_report(model, X, y, sets: dict, source: np.ndarray, X_normal_run: np.ndarray, feature_cols=None) -> dict:
    te = sets["test"]
    Xte = X[te] if feature_cols is None else X[te][:, feature_cols]
    t = time.perf_counter()
    pred = model.predict(Xte)
    pred_s = time.perf_counter() - t
    Xnr = X_normal_run if feature_cols is None else X_normal_run[:, feature_cols]
    fuzzy = source[te] == config.SOURCE_CODES["Fuzzy"]
    rep = evaluate.evaluate(y[te], pred)
    rep["fuzzy_slice"] = evaluate.fuzzy_slice(y[te][fuzzy], pred[fuzzy])
    rep["normal_run_false_alarm_rate"] = evaluate.false_alarm_rate(model.predict(Xnr)) if len(Xnr) else None
    rep["latency_ms_per_1000_frames"] = 1000 * pred_s / max(len(te), 1) * 1000
    return rep


def payload_overlap(fr, part: np.ndarray) -> float:
    """Share of test frames whose exact (ID, DLC, D0-D7) also occurs in the train part."""
    cols = np.column_stack([fr.can_id, fr.dlc, fr.data]).astype(np.uint64) + np.uint64(1)
    key = np.zeros(len(cols), dtype=np.uint64)
    with np.errstate(over="ignore"):
        for j in range(cols.shape[1]):
            key = key * np.uint64(1_000_003) + cols[:, j]
    train_keys = np.unique(key[part == TRAIN])
    test_keys = key[part == TEST]
    return float(np.isin(test_keys, train_keys).mean()) if len(test_keys) else 0.0


def _jsonable(params: dict) -> dict:
    return {k: (list(v) if isinstance(v, tuple) else v) for k, v in params.items()}
