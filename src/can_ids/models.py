"""The 10 compared models and the ID-only baseline (FIX_PLAN decision 6, default D1).

Every model gets exactly 6 configurations. Scaled models get a StandardScaler fit on the
training sample only. LogisticRegression has no n_jobs argument (B7).
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Callable

import numpy as np
from sklearn.ensemble import AdaBoostClassifier, ExtraTreesClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier

from .config import SEED

GRID_SIZE = 6


@dataclass(frozen=True)
class ModelSpec:
    name: str
    build: Callable[..., object]
    grid: list[dict]
    scaled: bool
    refit_on_full_train: bool = True  # False for SVC/KNN (default D5)

    def make(self, params: dict):
        est = self.build(**params)
        return make_pipeline(StandardScaler(), est) if self.scaled else est


def _grid(**axes) -> list[dict]:
    keys = list(axes)
    return [dict(zip(keys, vals, strict=True)) for vals in product(*axes.values())]


SPECS: list[ModelSpec] = [
    ModelSpec(
        "AdaBoost",
        lambda max_depth, learning_rate: AdaBoostClassifier(
            estimator=DecisionTreeClassifier(max_depth=max_depth, random_state=SEED),
            n_estimators=100, learning_rate=learning_rate, random_state=SEED,
        ),
        _grid(max_depth=[1, 2, 3], learning_rate=[0.5, 1.0]),
        scaled=False,
    ),
    ModelSpec(
        "Naive Bayes",
        lambda var_smoothing: GaussianNB(var_smoothing=var_smoothing),
        _grid(var_smoothing=[float(v) for v in np.logspace(-9, -4, 6)]),
        scaled=False,
    ),
    ModelSpec(
        "Decision Tree",
        lambda max_depth, min_samples_leaf: DecisionTreeClassifier(
            max_depth=max_depth, min_samples_leaf=min_samples_leaf, random_state=SEED
        ),
        _grid(max_depth=[8, 16, None], min_samples_leaf=[1, 50]),
        scaled=False,
    ),
    ModelSpec(
        "XGBoost",
        lambda max_depth, learning_rate: XGBClassifier(
            n_estimators=300, max_depth=max_depth, learning_rate=learning_rate, tree_method="hist",
            random_state=SEED, n_jobs=-1, eval_metric="mlogloss",
        ),
        _grid(max_depth=[4, 6, 8], learning_rate=[0.1, 0.3]),
        scaled=False,
    ),
    ModelSpec(
        "SVM (RBF)",
        lambda C, gamma: SVC(kernel="rbf", C=C, gamma=gamma, random_state=SEED),
        _grid(C=[1, 10, 100], gamma=["scale", 0.1]),
        scaled=True,
        refit_on_full_train=False,
    ),
    ModelSpec(
        "Random Forest",
        lambda max_depth, max_features: RandomForestClassifier(
            n_estimators=200, max_depth=max_depth, max_features=max_features, random_state=SEED, n_jobs=-1
        ),
        _grid(max_depth=[10, 20, None], max_features=["sqrt", 0.5]),
        scaled=False,
    ),
    ModelSpec(
        "Logistic Regression",
        lambda C: LogisticRegression(C=C, max_iter=1000, random_state=SEED),
        _grid(C=[0.01, 0.1, 1, 10, 100, 1000]),
        scaled=True,
    ),
    ModelSpec(
        "KNN",
        lambda n_neighbors, weights: KNeighborsClassifier(n_neighbors=n_neighbors, weights=weights, n_jobs=-1),
        _grid(n_neighbors=[1, 5, 15], weights=["uniform", "distance"]),
        scaled=True,
        refit_on_full_train=False,
    ),
    ModelSpec(
        "Neural Network (MLP)",
        lambda hidden_layer_sizes, alpha: MLPClassifier(
            hidden_layer_sizes=hidden_layer_sizes, alpha=alpha, max_iter=300, early_stopping=True,
            validation_fraction=0.1, random_state=SEED,
        ),
        _grid(hidden_layer_sizes=[(64,), (128, 64), (256, 128)], alpha=[1e-4, 1e-2]),
        scaled=True,
    ),
    ModelSpec(
        "Extra Trees",
        lambda max_depth, max_features: ExtraTreesClassifier(
            n_estimators=200, max_depth=max_depth, max_features=max_features, random_state=SEED, n_jobs=-1
        ),
        _grid(max_depth=[10, 20, None], max_features=["sqrt", 0.5]),
        scaled=False,
    ),
]

SPEC_BY_NAME = {s.name: s for s in SPECS}

BASELINE_NAME = "ID-only baseline"


def make_baseline() -> DecisionTreeClassifier:
    """Decision tree on the CAN ID column only (N6): shows what the ID alone explains."""
    return DecisionTreeClassifier(random_state=SEED)


def final_estimator(model):
    return model.steps[-1][1] if isinstance(model, Pipeline) else model
