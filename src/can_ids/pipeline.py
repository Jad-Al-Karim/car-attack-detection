"""End-to-end pipeline: raw files -> cache -> features -> split -> tune -> test -> reports.

    python -m can_ids.pipeline                 # full run on the real data
    python -m can_ids.pipeline --models "Decision Tree" "XGBoost" --cap 100000
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import config, data, evaluate, features, models, split, train


def _versions() -> dict:
    import joblib
    import sklearn
    import xgboost

    return {"python": platform.python_version(), "numpy": np.__version__, "scikit-learn": sklearn.__version__,
            "xgboost": xgboost.__version__, "joblib": joblib.__version__}


def load_or_prepare(raw_dir: Path, processed_dir: Path, reports_dir: Path, strict: bool, reprepare: bool):
    files = [processed_dir / f for f in ("captures.npz", "normal_run.npz", "bursts.npz")]
    if reprepare or not all(f.exists() for f in files):
        ds = data.prepare(raw_dir, processed_dir, reports_dir, strict=strict)
        return ds.captures, ds.normal_run, ds.bursts
    with np.load(files[2]) as z:
        bursts = {k: z[k] for k in z.files}
    return data.Frames.load(files[0]), data.Frames.load(files[1]), bursts


def run(
    raw_dir: Path = config.DEFAULT_RAW_DIR,
    processed_dir: Path = config.PROCESSED_DIR,
    reports_dir: Path = config.REPORTS_DIR,
    artifacts_dir: Path = config.ARTIFACTS_DIR,
    cap: int = 500_000,
    val_cap: int = 300_000,
    model_names: list[str] | None = None,
    svc_budget_s: float = 1800.0,
    strict: bool = True,
    reprepare: bool = False,
    save_model: bool = True,
    log=print,
) -> dict:
    t0 = time.perf_counter()
    started = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    specs = [models.SPEC_BY_NAME[n] for n in model_names] if model_names else list(models.SPECS)

    captures, normal_run, bursts = load_or_prepare(raw_dir, processed_dir, reports_dir, strict, reprepare)
    log(f"frames: {len(captures):,} captures, {len(normal_run):,} normal_run")
    X = features.build_features(captures)
    X_nr = features.build_features(normal_run)
    y = captures.label.astype(np.int64)
    part = split.assign_parts(captures, bursts)
    split_info = split.split_summary(captures, part)
    log(f"split: {json.dumps({k: v['frames'] for k, v in split_info.items() if isinstance(v, dict)})}")

    probe = None
    if any(s.name == "SVM (RBF)" for s in specs):
        pool = train.undersample_normal(np.flatnonzero(part == split.TRAIN), y)
        caps = sorted({c for c in (cap, 300_000, 200_000, 100_000, 50_000) if c <= cap}, reverse=True)
        probe = train.probe_svc_cap(X, y, pool, caps, svc_budget_s)
        log(f"SVC probe: {probe['fit_s']} s at {probe['sizes']}, "
            f"exponent {probe['exponent']:.2f} -> cap {probe['chosen_cap']:,}")
        cap = probe["chosen_cap"]

    sets = train.make_index_sets(part, y, cap, val_cap)
    log("sets: " + ", ".join(f"{k} {len(v):,}" for k, v in sets.items()))

    results = {}
    # ID-only baseline (N6): same sample, only the can_id column
    id_col = [features.FEATURES.index("can_id")]
    base = models.make_baseline().fit(X[sets["train_sample"]][:, id_col], y[sets["train_sample"]])
    base_val = evaluate.evaluate(y[sets["val_sample"]], base.predict(X[sets["val_sample"]][:, id_col]))
    results[models.BASELINE_NAME] = {
        "params": {}, "val_macro_f1": base_val["macro_f1"],
        "test": train.test_report(base, X, y, sets, captures.source, X_nr, feature_cols=id_col),
    }

    tuning_rows, fitted = [], {}
    for spec in specs:
        log(f"tuning {spec.name}")
        best, params, rows = train.tune(spec, X, y, sets, log=log)
        tuning_rows += rows
        best_row = max(rows, key=lambda r: r["val_macro_f1"])
        results[spec.name] = {
            "params": train._jsonable(params),
            "val_macro_f1": best_row["val_macro_f1"],
            "fit_s_on_sample": best_row["fit_s"],
            "test": train.test_report(best, X, y, sets, captures.source, X_nr),
        }
        fitted[spec.name] = (best, params)
        log(f"  -> test macro-F1 {results[spec.name]['test']['macro_f1']:.5f}")

    # Final model: highest validation macro-F1 (never test); ties keep the earlier model in SPECS order.
    best_name = max((s.name for s in specs), key=lambda n: results[n]["val_macro_f1"])
    spec = models.SPEC_BY_NAME[best_name]
    model, params = fitted[best_name]
    trained_on = "train_sample"
    if spec.refit_on_full_train:
        model = spec.make(params).fit(X[sets["train_full"]], y[sets["train_full"]])
        trained_on = "train_full"
    final = {"model": best_name, "params": train._jsonable(params), "trained_on": trained_on,
             "train_rows": int(len(sets[trained_on])),
             "test": train.test_report(model, X, y, sets, captures.source, X_nr)}
    log(f"final: {best_name} on {trained_on}: test macro-F1 {final['test']['macro_f1']:.5f}")

    report = {
        "run_id": started,
        "seed": config.SEED,
        "versions": _versions(),
        "features": features.FEATURES,
        "classes": config.CLASSES,
        "cap": cap,
        "val_cap": val_cap,
        "svc_probe": probe,
        "set_sizes": {k: int(len(v)) for k, v in sets.items()},
        "split": split_info,
        "payload_overlap_test_in_train": train.payload_overlap(captures, part),
        "models": results,
        "tuning": tuning_rows,
        "final": final,
        "runtime_s": time.perf_counter() - t0,
    }
    if save_model:
        from . import artifacts

        saved = Path(artifacts.save_bundle(model, artifacts_dir / "model.joblib", report)).resolve()
        # record a project-relative path when possible, so committed reports hold no local paths
        report["artifact"] = (saved.relative_to(config.PROJECT_ROOT).as_posix()
                              if saved.is_relative_to(config.PROJECT_ROOT) else saved.name)
    (reports_dir / "runs").mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=2)
    (reports_dir / "runs" / f"run_{started}.json").write_text(text)
    (reports_dir / "metrics.json").write_text(text)
    log(f"done in {report['runtime_s']:.0f}s")
    return report


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw-dir", type=Path, default=config.DEFAULT_RAW_DIR)
    ap.add_argument("--processed-dir", type=Path, default=config.PROCESSED_DIR)
    ap.add_argument("--reports-dir", type=Path, default=config.REPORTS_DIR)
    ap.add_argument("--artifacts-dir", type=Path, default=config.ARTIFACTS_DIR)
    ap.add_argument("--cap", type=int, default=500_000)
    ap.add_argument("--val-cap", type=int, default=300_000)
    ap.add_argument("--models", nargs="*", default=None, choices=[s.name for s in models.SPECS])
    ap.add_argument("--svc-budget-s", type=float, default=1800.0)
    ap.add_argument("--no-strict", action="store_true", help="skip the real-data count checks")
    ap.add_argument("--reprepare", action="store_true", help="re-parse the raw files even if a cache exists")
    a = ap.parse_args(argv)
    run(a.raw_dir, a.processed_dir, a.reports_dir, a.artifacts_dir, a.cap, a.val_cap, a.models,
        a.svc_budget_s, strict=not a.no_strict, reprepare=a.reprepare)


if __name__ == "__main__":
    main()
