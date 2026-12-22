"""Model bundle: everything needed to load the final model and score new frames.

artifacts/model.joblib holds everything needed to score frames:
model, class names (the label encoding), feature list, feature settings, versions and run id.
Only load bundles you created yourself: joblib uses pickle.
"""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np

from . import config, features

BUNDLE_KEYS = {"model", "classes", "features", "feature_config", "versions", "seed", "model_name", "params",
               "trained_on", "run_id"}


def feature_config() -> dict:
    return {"pad_value": config.PAD_VALUE, "window_s": features.WINDOW_S, "mean_n": features.MEAN_N,
            "segment_gap_s": config.SEGMENT_GAP_S}


def encode_labels(names) -> np.ndarray:
    idx = {c: i for i, c in enumerate(config.CLASSES)}
    return np.array([idx[n] for n in names], dtype=np.int64)


def decode_labels(codes, classes: list[str] = config.CLASSES) -> np.ndarray:
    return np.asarray(classes, dtype=object)[np.asarray(codes, dtype=np.int64)]


def save_bundle(model, path: Path, report: dict) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    bundle = {
        "model": model,
        "classes": list(config.CLASSES),
        "features": list(features.FEATURES),
        "feature_config": feature_config(),
        "versions": report["versions"],
        "seed": report["seed"],
        "model_name": report["final"]["model"],
        "params": report["final"]["params"],
        "trained_on": report["final"]["trained_on"],
        "run_id": report["run_id"],
    }
    joblib.dump(bundle, path, compress=3)
    return path


def load_bundle(path: Path) -> dict:
    bundle = joblib.load(path)
    missing = BUNDLE_KEYS - set(bundle)
    if missing:
        raise ValueError(f"bundle is missing {sorted(missing)}")
    if bundle["features"] != features.FEATURES or bundle["feature_config"] != feature_config():
        raise ValueError("bundle was built with a different feature definition")
    return bundle


def predict_labels(bundle: dict, X: np.ndarray) -> np.ndarray:
    return decode_labels(bundle["model"].predict(X), bundle["classes"])
