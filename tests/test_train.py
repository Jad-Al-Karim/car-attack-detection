"""Regression tests for models, metrics, sampling and the pipeline (B2, B3, B6, B7, B9, N6, N10)."""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import numpy as np
import pytest

from can_ids import config, evaluate, models, pipeline, split, train

N = config.CLASSES.index("Normal")
DOS, FUZZY = config.CLASSES.index("DoS"), config.CLASSES.index("Fuzzy")
SRC = Path(__file__).resolve().parents[1] / "src" / "can_ids"


# ---------------------------------------------------------------- models (B7, N10, decision 6b)


def test_every_model_has_an_equal_grid():
    assert len(models.SPECS) == 10
    assert all(len(s.grid) == models.GRID_SIZE for s in models.SPECS)


def test_logistic_regression_has_no_n_jobs():  # B7: removed in scikit-learn 1.10
    lr = models.final_estimator(models.SPEC_BY_NAME["Logistic Regression"].make({"C": 1}))
    assert lr.get_params().get("n_jobs") is None
    assert "n_jobs" not in inspect.getsource(models).split('"Logistic Regression"')[1].split("ModelSpec(")[0]


def test_warnings_are_not_silenced():  # N10
    for f in SRC.glob("*.py"):
        assert "filterwarnings" not in f.read_text(encoding="utf-8"), f.name


def test_all_models_fit_and_predict_on_a_tiny_problem():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(300, 14)).astype(np.float32)
    y = np.repeat(np.arange(5), 60)
    X[:, 0] += y * 3  # separable
    for spec in models.SPECS:
        m = spec.make(spec.grid[0]).fit(X, y)
        assert m.predict(X[:5]).shape == (5,)


# ---------------------------------------------------------------- metrics (B9)


def test_metrics_on_a_hand_made_confusion_matrix():
    cm = np.zeros((5, 5), dtype=int)
    cm[DOS, DOS] = 10
    cm[FUZZY, FUZZY], cm[FUZZY, N] = 6, 4  # 4 missed Fuzzy
    cm[N, N], cm[N, FUZZY] = 98, 2  # 2 false alarms
    r = evaluate.metrics_from_confusion(cm)
    assert r["errors"] == 6 and r["frames"] == 120
    assert r["binary"]["normal_fpr"] == pytest.approx(0.02)
    assert r["binary"]["attack_recall"] == pytest.approx(16 / 20)
    assert r["binary"]["attack_precision"] == pytest.approx(16 / 18)
    f1_fuzzy = 2 * (6 / 8) * (6 / 10) / (6 / 8 + 6 / 10)
    f1_normal = 2 * (98 / 102) * (98 / 100) / (98 / 102 + 98 / 100)
    assert r["macro_f1"] == pytest.approx((1.0 + f1_fuzzy + f1_normal) / 3)  # only classes present
    assert r["per_class"]["Fuzzy"]["recall"] == pytest.approx(0.6)


def test_false_alarm_rate_and_fuzzy_slice():
    assert evaluate.false_alarm_rate(np.array([N, N, DOS, N])) == 0.25
    s = evaluate.fuzzy_slice(np.array([FUZZY, FUZZY, N, N]), np.array([FUZZY, N, N, FUZZY]))
    assert s["fuzzy_recall"] == 0.5 and s["normal_fpr"] == 0.5


# ---------------------------------------------------------------- sampling (B2, B3, B6)


def _toy_parts():
    part = np.array([split.TRAIN] * 60 + [split.VAL] * 20 + [split.TEST] * 20, dtype=np.int8)
    y = np.full(100, N)
    y[::5] = DOS  # 20% attack everywhere
    return part, y


def test_undersampling_touches_train_only():  # B3, B6
    part, y = _toy_parts()
    sets = train.make_index_sets(part, y, cap=1_000, val_cap=1_000)
    tr = sets["train_full"]
    assert np.sum(y[tr] == N) == np.sum(y[tr] != N) == 12
    assert np.array_equal(sets["val_sample"], np.flatnonzero(part == split.VAL))  # natural ratio kept
    assert np.array_equal(sets["test"], np.flatnonzero(part == split.TEST))


def test_tuning_rows_never_in_test():  # B2
    part, y = _toy_parts()
    sets = train.make_index_sets(part, y, cap=10, val_cap=5)
    test = set(sets["test"].tolist())
    for k in ("train_full", "train_sample", "val_sample"):
        assert not test & set(sets[k].tolist())
    bad = dict(sets, val_sample=np.r_[sets["val_sample"], sets["test"][:1]])
    with pytest.raises(train.LeakageError):
        train.check_no_leakage(bad, part)


def test_sampling_is_seeded():
    idx = np.arange(1000)
    assert np.array_equal(train.sample(idx, 50), train.sample(idx, 50))


# ---------------------------------------------------------------- end to end on synthetic data


def test_pipeline_end_to_end(raw_template, tmp_path):
    rep = pipeline.run(
        raw_dir=raw_template, processed_dir=tmp_path / "p", reports_dir=tmp_path / "r",
        artifacts_dir=tmp_path / "a", cap=4_000, val_cap=2_000,
        model_names=["Decision Tree", "Naive Bayes"], strict=False, save_model=False, log=lambda *_: None,
    )
    saved = json.loads((tmp_path / "r" / "metrics.json").read_text())
    assert saved["final"]["model"] == max(["Decision Tree", "Naive Bayes"], key=lambda n: rep["models"][n]["val_macro_f1"])
    assert "ts" not in saved["features"] and len(saved["features"]) == 14
    assert models.BASELINE_NAME in saved["models"]
    t = saved["final"]["test"]
    assert {"macro_f1", "binary", "fuzzy_slice", "normal_run_false_alarm_rate"} <= set(t)
    assert saved["set_sizes"]["train_sample"] <= 4_000
    assert len(list((tmp_path / "r" / "runs").glob("run_*.json"))) == 1
