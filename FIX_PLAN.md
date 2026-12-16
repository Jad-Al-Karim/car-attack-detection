# FIX_PLAN.md: Car Attack Detection

Status: **draft, waiting for approval**. Nothing has been edited yet.
Inputs: `../BUG_REPORT.md` Part B (B1–B12) and `VERIFICATION_REPORT.md` (this folder; it wins on facts).
Scope: this project only. No Kafka/FastAPI/MLflow/Streamlit. The goal is a reproducible pipeline, a saved model with encoder and feature list, and honest metrics.

---

## 1. Picture in one paragraph

A **5-class frame classifier** (DoS, Fuzzy, Gear, RPM, Normal) for a future real-time CAN IDS. The headline metric is **macro-F1** on a test set that keeps the **natural class ratio**. It is evaluated with a **time-ordered split by attack burst** inside each capture. **Normal** means the `R` rows of the four captures, with the shared tail counted once. `normal_run_data.txt` is parsed correctly and used only as an extra false-alarm test. Features are payload plus causal per-ID timing, with no `Timestamp`. All **10 models plus an ID-only baseline** are trained on the same seeded sample, with an equal 6-config grid chosen on validation. The best model is refit and saved as a joblib bundle.

## 2. Decisions (your answers)

| # | Topic | Decision |
|---|---|---|
| 1 | Task / metric | 5-class model. Headline = **macro-F1** on the test set. Also reported: per-class precision/recall/F1, confusion matrix, error counts, binary attack-vs-normal (attack = any non-Normal prediction) recall/precision, **Normal false-positive rate**. |
| 2 | Split | Per capture, chronological by burst: bursts **1–210 train, 211–255 validation, 256–300 test**. Each cut lies in an inter-burst gap (~3 s), and the `R` rows in that gap are dropped (guard). Rows before burst 1 go to train; `R` rows after burst 300 (before the jump into the tail) go to test. The shared tail (one copy) is split 70/15/15 by time with 3 s guards. Val/test keep natural ratios. |
| 3 | Features | `ID` (integer), `DLC`, `D0–D7` (**-1 for absent bytes**), plus causal timing computed per segment: `dt_same_id`, `dt_same_id_mean10`, `n_same_id_100ms`, `n_all_100ms`. **No `Timestamp`.** 14 features. |
| 4 | Imbalance | **Undersample Normal in train only** (seeded) to equal the total attack rows in train. No class weights. Val/test untouched. |
| 5 | Duplicates | Keep the shared tail **once** (drop 3 copies, count asserted). Keep naturally repeating frames. Report train/test payload overlap as a number. |
| 6 | Models | All 10 (AdaBoost, Naive Bayes, Decision Tree, XGBoost, SVC-RBF, Random Forest, Logistic Regression, KNN, MLP, Extra Trees) **+ ID-only baseline**. Every model is trained on the **same seeded sample of the (undersampled) train part, cap 500k**. If SVC cannot train within ~30 min, the cap is **lowered for all models** (probe timed on train only, logged). The best model (by validation macro-F1) is refit on the full train part. |
| 6b | Tuning | **Equal grid of 6 configs per model**, selected by **validation** macro-F1. The test set is never used for any choice. Seed 42 everywhere. |
| 7 | Normal | `R` rows of the 4 captures. `normal_run_data.txt` parsed by its token labels (`Timestamp:`, `ID:`, `DLC:`) and used **only** as a held-out false-alarm test (different day, 506 s). |
| 8 | ID shortcut (N6) | Keep `ID` as a feature. Report an **ID-only baseline** next to every model, plus a **Fuzzy-vs-Normal slice** (Fuzzy recall and Normal FPR inside the Fuzzy capture's test part). |
| 9 | Parsing (N2) | Explicit line parser: `Timestamp, ID, DLC, DLC bytes, Flag at index 3+DLC`. Asserts **kept + rejected == file lines** for every file. Rejects go to a file. |
| 10 | Code | Package **`src/can_ids/`** with CLI `python -m can_ids.pipeline`. Notebooks are thin reports. **Python 3.12.** Exact `==` pins in `requirements.txt` and `requirements-dev.txt`. |
| 11 | Artifacts | `artifacts/model.joblib` = `{model, classes, features, feature_config, versions, seed}`, git-ignored. Metrics and run log as JSON in `reports/`, tracked. MLflow belongs to the service project. |
| 12 | Cache | Processed frames and features as NumPy `.npz` in `data/processed/` (git-ignored). No new dependency. |
| 13 | Tests / CI | pytest on small synthetic CAN files. Real-data checks behind a `data` marker, run locally. CI: quoted matrix `"3.11"`, `"3.12"`; `actions/checkout@v4`, `setup-python@v5`; **ruff** lint; pytest step. |
| 14 | Old results | **Removed from README.** They appear only in `FIX_REPORT.md`'s before/after table. |
| 15 | License | Re-add **MIT** (`LICENSE`, 2026, your name as on GitHub: Jad-Al-Karim). |
| 16 | Notebooks | Replace the 3 old notebooks with `notebooks/01_data_report.ipynb` and `notebooks/02_model_report.ipynb` (git history keeps the old ones). |
| 17 | Data layout | Raw files stay where they are and are never modified. `--raw-dir` defaults to the project root. Outputs go to `data/processed/`, rejects to `data/processed/rejects.csv`. The 5 old intermediate CSVs stay on disk and are named obsolete in the README. |
| 18 | Docs files | Delete `SETUP_COMPLETE.md`. Commit `VERIFICATION_REPORT.md`, `FIX_PLAN.md`, `FIX_REPORT.md` in the project root. |
| 19 | Renames | None. |

### Defaults I set (not asked; change any of them at approval)

- **D1 Grids** (6 configs each): LR `C ∈ {0.01, 0.1, 1, 10, 100, 1000}`; NB `var_smoothing ∈ {1e-9 … 1e-4}` (6 log steps); DT `max_depth {8, 16, None} × min_samples_leaf {1, 50}`; RF and ET `n_estimators=200`, `max_depth {10, 20, None} × max_features {sqrt, 0.5}`; XGBoost `n_estimators=300`, `max_depth {4, 6, 8} × learning_rate {0.1, 0.3}`; AdaBoost `n_estimators=100`, base depth `{1, 2, 3} × lr {0.5, 1.0}`; SVC `C {1, 10, 100} × gamma {scale, 0.1}`; KNN `k {1, 5, 15} × weights {uniform, distance}`; MLP `hidden {(64,), (128, 64), (256, 128)} × alpha {1e-4, 1e-2}`, early stopping. Scaling (StandardScaler fit on the training sample) for SVC, LR, KNN, MLP.
- **D2 Validation subsample:** SVC/KNN prediction on ~2M validation rows × 6 configs is too slow. Every model is therefore scored on the **same seeded 300k-row random subsample of validation** (natural ratio preserved in expectation). The **test set is scored in full** for all models.
- **D3 Segments:** a new segment starts wherever the time gap to the previous frame is > 1 s (bus traffic never pauses that long; this catches the jump into the tail, N12). Timing features reset per segment. The first frame of an ID in a segment gets `dt_same_id = -1`.
- **D4 Causal features across split cuts:** features are computed on the full stream before splitting, from past frames only. Near a cut, validation features may use timestamps of earlier training-period frames, never labels. This is what a live system sees.
- **D5 Final model:** if the best model is SVC or KNN (cannot be refit on ~3M rows), its sample-trained version is saved instead, and this is stated.
- **D6 Rejects:** `rejects.csv` columns `file, line_no, reason, raw_line`; per-file counts also go to `reports/data_summary.json`.
- **D7 Dataset citation:** HCRL Car-Hacking Dataset (Hacking and Countermeasure Research Lab, Korea University), link to the HCRL page; cite E. Seo, H. M. Song, H. K. Kim, "GIDS: GAN based Intrusion Detection System for In-Vehicle Network", PST 2018 (the paper the HCRL page asks users to cite). The README says the data is not redistributed here.
- **D8 Dependencies:** runtime = numpy, pandas, scikit-learn, xgboost, joblib, matplotlib (pinned to the versions in the current `.venv`). **seaborn and jupyter are dropped** (plots use matplotlib only). Dev = pytest, ruff, pyyaml, nbclient, nbconvert, ipykernel.
- **D9 Shared tail:** taken from one capture after asserting it is byte-identical in all four (by line hash).
- **D10 Inference latency** per 1,000 frames is reported. Training time is reported but **never** used to rank.

## 3. Steps (dependency order; each ends with checks, a 3-line summary and a local commit)

Branch: `fix/bug-report` from `main`. No push. Data, `.venv`, artifacts and caches never committed.

| Step | Findings | Files | Verification |
|---|---|---|---|
| 0. Branch + plan | – | `FIX_PLAN.md`, `VERIFICATION_REPORT.md` | `git status`, commit |
| 1. Load and clean | B4, B5, N1, N2, N3, N4, N7, N12, N13 | `src/can_ids/{__init__,config,data}.py`, `pyproject.toml` (src layout, no build deps beyond setuptools), `tests/test_data.py`, `tests/conftest.py` (synthetic files), `.gitignore` | Unit tests. Real-data run: kept + rejected == lines per file; DLC distribution equals VERIFICATION §B5 table; `T` counts DoS 587,521 / Fuzzy 491,847 / Gear 597,252 / RPM 654,897; tail identical ×4, kept once; 300 bursts per capture; all 5 classes; normal_run 988,871 frames + 1 rejected truncated line |
| 2. Split + features | B1, B3 (val/test ratio), N5, N6 (feature side), dedupe | `src/can_ids/{split,features}.py`, `tests/test_split.py`, `tests/test_features.py` | No `Timestamp` in features; parts time-ordered with guard ≥ inter-burst gap; no burst crosses a part; every class in every part; val/test class ratio equals the raw ratio of their windows; features are causal (altering a future frame leaves past features unchanged); reset at segment jumps |
| 3. Train + evaluate + claims | B2, B3 (train), B6, B7, B9, N6 (baseline), N10, B8, N11 | `src/can_ids/{models,train,evaluate,pipeline}.py`, `tests/test_models.py`, `tests/test_evaluate.py` | Tuning rows ⊂ train/val and never in test; Normal undersampled in train only; LR has no `n_jobs`; no `filterwarnings('ignore')`; macro-F1, FPR and baseline present in `reports/metrics.json`; full pipeline run logged in `reports/runs/` |
| 4. Artifacts + reproducibility | B10 | `src/can_ids/artifacts.py`, `requirements.txt`, `requirements-dev.txt`, `tests/test_artifacts.py` | Bundle round-trips: load, predict on 10 frames, classes and features equal; label encoder round-trips; pins are `==` only |
| 5. Tests + CI | B11 | `.github/workflows/python-ci.yml`, `tests/test_ci.py`, ruff config in `pyproject.toml` | `yaml.safe_load` gives string versions `"3.11"`, `"3.12"`; workflow has a pytest step; `ruff check` and `pytest` pass locally |
| 6. Docs + license + notebooks | B12, B8, N8, N9, N11 | `README.md`, `LICENSE`, delete `SETUP_COMPLETE.md` and the 3 old notebooks, `notebooks/01_data_report.ipynb`, `notebooks/02_model_report.ipynb` | Notebooks executed top to bottom via nbconvert, 0 errors, outputs saved; README claims checked against `reports/metrics.json` |
| 7. Verify (Phase 5) | all | – | Fresh venv from pins; full pipeline from raw; re-run every VERIFICATION check, marked Fixed / Not fixed / N/A; pytest; parse CI file; `git status`; commit list |
| 8. Report (Phase 6) | – | `FIX_REPORT.md` | Per-finding status, before/after table, reproduce commands, draft CV wording |

Regression tests planned (one or more per finding): all 5 classes present / missing file raises (B4); short frames parsed and padded with -1, flag at 3+DLC (B5, N3); kept + rejected == lines, including a file whose short row would start a pandas chunk (N2); normal_run token parse keeps byte 7 and the first line (N1); tail kept once (N4); `Timestamp` not a feature (B1); split time-ordered, no overlap, attacks in every part (N5); tuning rows never in test (B2); natural ratio in test, undersampling only in train (B3, B6); LR without `n_jobs` (B7); macro and binary metrics computed correctly on a hand-made confusion matrix (B9); bundle and encoder round-trip (B10); CI versions are strings and pytest runs (B11).

## 4. Out of scope

Real-time service (Kafka, FastAPI, MLflow, Streamlit); any change to `ETL_pipline/` or `both/`; moving or modifying raw data; deleting the old intermediate CSVs; pushing to GitHub; repo renames; model families beyond the 10; deep-learning sequence models.

## 5. What I expect the metrics to do

- **The old 100% numbers will not survive as a headline.** The old test set was balanced (81% attacks) and random-split. The new one is time-ordered with natural ratios (~14% attacks). Accuracy is no longer the headline, and accuracy on the new test set is not comparable with the old.
- **DoS, Gear and RPM will likely stay near perfect**, because the ID shortcut (N6) and the timing features make them easy. The ID-only baseline will show how much of that is trivial.
- **Fuzzy will be the hard class.** Correct parsing triples the Fuzzy data (156k to ~492k rows) and puts it in realistic proportion to Normal. Expect lower Fuzzy recall and precision than the old 97–99.7%, and a Normal false-positive rate that is no longer zero.
- **macro-F1 will probably drop**, possibly noticeably. The false-alarm rate on `normal_run_data.txt` (another day) may be clearly worse than on in-capture Normal. Both are honest results and will be reported plainly; nothing will be tuned to bring "100%" back.
- **Model ranking may change**, and several models may tie. Ties will be shown as ties, not broken by training time.

## 6. Risks

- Memory: ~14M frames × 14 features fit in 15.6 GB as float32 (~0.8 GB). Peak use during parsing is watched.
- Runtime: SVC/KNN are the slow ones. Decision 6 handles the cap; the full-test prediction for SVC/KNN may take tens of minutes.
- If any real-data check in step 1 disagrees with the VERIFICATION numbers, I stop and report before continuing.
