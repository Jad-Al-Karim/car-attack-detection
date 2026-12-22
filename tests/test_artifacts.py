"""Regression tests for the saved bundle and pins (B10)."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest
from sklearn.tree import DecisionTreeClassifier

from can_ids import artifacts, config, features

ROOT = Path(__file__).resolve().parents[1]


def _report():
    return {"versions": {"x": "1"}, "seed": config.SEED, "run_id": "t",
            "final": {"model": "Decision Tree", "params": {"max_depth": 3}, "trained_on": "train_full"}}


def test_label_encoding_round_trips():
    codes = artifacts.encode_labels(config.CLASSES)
    assert codes.tolist() == [0, 1, 2, 3, 4]  # same codes as the old LabelEncoder
    assert artifacts.decode_labels(codes).tolist() == config.CLASSES


def test_bundle_round_trip(tmp_path):
    rng = np.random.default_rng(0)
    X = rng.normal(size=(100, len(features.FEATURES))).astype(np.float32)
    y = rng.integers(0, 5, 100)
    model = DecisionTreeClassifier(random_state=0).fit(X, y)
    path = artifacts.save_bundle(model, tmp_path / "m.joblib", _report())
    b = artifacts.load_bundle(path)
    assert b["features"] == features.FEATURES and b["classes"] == config.CLASSES
    assert np.array_equal(b["model"].predict(X[:10]), model.predict(X[:10]))
    assert artifacts.predict_labels(b, X[:3]).tolist() == artifacts.decode_labels(model.predict(X[:3])).tolist()


def test_bundle_with_other_features_is_refused(tmp_path, monkeypatch):
    path = artifacts.save_bundle(DecisionTreeClassifier(), tmp_path / "m.joblib", _report())
    monkeypatch.setattr(features, "FEATURES", features.FEATURES + ["extra"])
    with pytest.raises(ValueError, match="feature definition"):
        artifacts.load_bundle(path)


@pytest.mark.parametrize("name", ["requirements.txt", "requirements-dev.txt"])
def test_requirements_are_pinned(name):
    lines = [ln.strip() for ln in (ROOT / name).read_text().splitlines() if ln.strip() and not ln.startswith(("#", "-r"))]
    assert lines and all(re.fullmatch(r"[A-Za-z0-9_.\-]+==[0-9][A-Za-z0-9.]*", ln) for ln in lines), lines
