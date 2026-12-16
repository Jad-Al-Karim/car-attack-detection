# Car Attack Detection

Frame-level classification of CAN bus traffic into **Normal**, **DoS**, **Fuzzy**, **Gear** and **RPM** on the HCRL Car-Hacking dataset.
Ten scikit-learn / XGBoost models are compared against an ID-only baseline. Every model uses the same training sample and gets the same small search budget. The split is time-ordered.

The code is a small Python package, `can_ids`, plus two report notebooks that only read its outputs.

## Attacks in the data

| Class | What it is |
|---|---|
| DoS | Flooding: frames with the highest-priority ID `0x000` injected at a very high rate |
| Fuzzy | Fuzzing: frames with random IDs and random payloads injected (a random-injection attack, not "fuzzy logic") |
| Gear | Spoofing: forged frames for the gear ID `0x43F` |
| RPM | Spoofing: forged frames for the engine-RPM ID `0x316` |
| Normal | Frames flagged `R` in the four attack captures |

`normal_run_data.txt` is attack-free traffic recorded on another day. It is not used for training or model selection. It is only used to measure the false-alarm rate on unseen normal traffic.

## Results

Run `20261216T114012Z` (seed 42). Full log: [`reports/runs/run_20261216T114012Z.json`](reports/runs/run_20261216T114012Z.json); summary: [`reports/metrics.json`](reports/metrics.json).

**Setup**
- **Test set:** the last 45 of 300 attack bursts in each capture, plus the last 15% of the shared normal tail. That is 2,153,391 frames at their natural class ratio (15.7% attack frames).
- **Training:** each model trains on the same seeded 500,000-row sample of the training part. Normal is undersampled in training only.
- **Selection:** settings and the final model are chosen on validation macro-F1. The test set was scored after all choices were made.

| Model (best of 6 settings) | Val macro-F1 | Test macro-F1 | Test errors | Fuzzy recall | Normal FPR (test) | False alarms on `normal_run` |
|---|---|---|---|---|---|---|
| ID-only baseline | 0.8597 | 0.8479 | 199,147 | 0.9856 | 0.1092 | 10.2% |
| AdaBoost | 1.0000 | 0.99999 | 8 | 1.0000 | 0.00000 | 6.6% |
| Extra Trees | 1.0000 | 0.99996 | 21 | 1.0000 | 0.00001 | 12.3% |
| XGBoost | 0.99997 | 0.99997 | 16 | 0.9999 | 0.00001 | 7.7% |
| Random Forest | 0.99997 | 0.99997 | 20 | 1.0000 | 0.00001 | 10.4% |
| SVM (RBF) | 0.99994 | 0.99994 | 35 | 0.9999 | 0.00001 | 6.7% |
| Neural Network (MLP) | 0.99988 | 0.99989 | 73 | 0.9996 | 0.00003 | 5.3% |
| KNN | 0.99987 | 0.99988 | 75 | 0.9995 | 0.00002 | 12.6% |
| Decision Tree | 0.99972 | 0.99965 | 228 | 0.9989 | 0.00008 | 12.8% |
| Logistic Regression | 0.99918 | 0.99925 | 504 | 0.9980 | 0.00019 | 3.8% |
| Naive Bayes | 0.99588 | 0.99576 | 2,570 | 0.9918 | 0.00114 | 0.05% |

**Final model:** AdaBoost (depth-3 trees, learning rate 0.5), refit on the whole undersampled training part (3,308,322 rows).
- **Test:** macro-F1 0.99999, 5 errors in 2,153,391 frames, no missed attack frame, Normal FPR 0.
- **`normal_run_data.txt`:** 6.4% of frames flagged as attacks.
- **How it was chosen:** AdaBoost and Extra Trees tie at validation macro-F1 1.0000. The tie goes to the model listed first, not to the better test score.

How to read these numbers:
- **On the test set the task is easy.** DoS, Gear and RPM each inject one fixed CAN ID, so the ID alone separates most of them (ID-only baseline: macro-F1 0.85, recall 1.0 for DoS, Gear and RPM). Payload and timing features close the rest of the gap. Several models are within a few dozen errors of each other; treat them as tied.
- **The test set comes from the same recording sessions as training.** 89.8% of test payloads (ID, DLC, bytes) also appear in training.
- **The models do not carry over to another day.** On `normal_run_data.txt` they flag 4–13% of normal frames as attacks; only Naive Bayes stays at 0.05%. This is the main limitation. A deployable detector would need training data from more sessions or vehicles, plus a false-alarm budget chosen on separate validation traffic.
- **Accuracy is not reported as the headline.** With about 84% Normal frames, accuracy says little; macro-F1 and the false-alarm rates do.

`notebooks/02_model_report.ipynb` shows the per-class report, the confusion matrix and the false-alarm comparison.

## Method

1. **Load** ([`data.py`](src/can_ids/data.py)):
   - Raw lines are parsed explicitly, and the loader checks for every file that kept + rejected = lines. The only rejected line is the truncated last line of `normal_run_data.txt`.
   - Frames with DLC below 8 are kept; missing bytes are padded with -1.
   - The 891,068-frame tail that is byte-identical in all four captures is kept once.
2. **Split** ([`split.py`](src/can_ids/split.py)):
   - In each capture, attack bursts 1–210 go to training, 211–255 to validation and 256–300 to test.
   - The ~3 s gap at each cut is dropped. The shared tail is split 70/15/15 by time.
   - There is no random split, and the timestamp is never a feature.
3. **Features** ([`features.py`](src/can_ids/features.py)), 14 per frame:
   - CAN ID, DLC and 8 data bytes.
   - Four causal timing features that use only past frames: time since the last frame with the same ID, the mean of the last 10 such gaps, and frames with the same ID / all frames in the last 100 ms.
4. **Train and select** ([`train.py`](src/can_ids/train.py), [`models.py`](src/can_ids/models.py)):
   - Each model has 6 settings, chosen on validation macro-F1 (300,000 validation frames).
   - All models use the same 500,000-row training sample. Its size is the largest that keeps the SVM within a fixed time budget, measured by a timing probe.
   - Training time is logged but never used for ranking.
5. **Evaluate** ([`evaluate.py`](src/can_ids/evaluate.py)):
   - Metrics: macro-F1, per-class precision and recall, binary attack recall, Normal false-positive rate, and error counts.
   - Also: a Fuzzy-vs-Normal slice, the false-alarm rate on `normal_run_data.txt`, and prediction latency.
6. **Save** ([`artifacts.py`](src/can_ids/artifacts.py)): the final model, label mapping and feature list go into `artifacts/model.joblib`. Loading refuses a bundle whose feature list differs.

## Setup

Requires Python 3.11 or 3.12 (the results above used 3.12.9). Dependencies are pinned in `requirements.txt`.

```powershell
# Windows (PowerShell)
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pip install -e .
```

```bash
# Linux / macOS
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pip install -e .
```

`requirements.txt` holds the runtime packages. `requirements-dev.txt` adds pytest, ruff and the notebook runner.

## Data

The dataset is **not** in this repository and is not redistributed. Download the Car-Hacking dataset from the HCRL website (https://ocslab.hksecurity.net/Datasets/car-hacking-dataset). Place these five files, with these exact names, in the project root:

```
DoS_dataset.csv  Fuzzy_dataset.csv  gear_dataset.csv  RPM_dataset.csv  normal_run_data.txt
```

Any other folder works too; pass it with `--raw-dir`. The raw files are only read, never changed.

If you use the data, cite:

> E. Seo, H. M. Song, and H. K. Kim, "GIDS: GAN based Intrusion Detection System for In-Vehicle Network," *2018 16th Annual Conference on Privacy, Security and Trust (PST)*, 2018.

## Run

```bash
python -m can_ids.data          # parse + check raw files -> data/processed/, reports/data_summary.json (~10 min)
python -m can_ids.pipeline      # features, split, tune 10 models, test, save -> reports/, artifacts/ (~4 h)
python -m can_ids.pipeline --models "Decision Tree" "Naive Bayes" --cap 50000 --val-cap 50000   # quick run (~3 min)
pytest                          # unit tests on synthetic data (~3 min)
pytest -m data                  # checks against the real raw files
ruff check .
```

The pipeline:
- Reuses `data/processed/` if it exists; `--reprepare` rebuilds it.
- Stops if the raw files differ from the expected line and attack counts; `--no-strict` turns that check off.
- Writes each run to `reports/runs/run_<timestamp>.json`.

To refresh the report notebooks after a run:

```bash
jupyter nbconvert --to notebook --execute --inplace notebooks/01_data_report.ipynb notebooks/02_model_report.ipynb
```

## Project structure

```
├── src/can_ids/
│   ├── config.py        # paths, seed, file names, expected raw counts
│   ├── data.py          # parsing, integrity checks, shared-tail removal, bursts
│   ├── split.py         # time-ordered burst split with guard gaps
│   ├── features.py      # 14 causal features
│   ├── models.py        # 10 models + ID-only baseline, 6 settings each
│   ├── train.py         # sampling, leakage checks, tuning on validation, test report
│   ├── evaluate.py      # macro / per-class / binary metrics
│   ├── artifacts.py     # model bundle save/load
│   └── pipeline.py      # end-to-end CLI
├── tests/               # pytest (synthetic fixtures; `-m data` for real files)
├── notebooks/
│   ├── 01_data_report.ipynb   # line accounting, class counts, split, why classes are easy
│   └── 02_model_report.ipynb  # model table, confusion matrix, false-alarm comparison
├── reports/             # data_summary.json, metrics.json, runs/ (committed)
├── data/processed/      # parsed cache (git-ignored)
├── artifacts/           # model.joblib (git-ignored)
├── FIX_PLAN.md, FIX_REPORT.md, VERIFICATION_REPORT.md   # review and fix history
├── .github/workflows/python-ci.yml   # ruff + pytest on Python 3.11 / 3.12
├── pyproject.toml, requirements.txt, requirements-dev.txt
└── LICENSE
```

The old cleaning pipeline left intermediate CSVs in the project folder. They are git-ignored, nothing uses them any more, and they can be deleted locally: `normal_dataset_clean_withR.csv`, `master_dataset_final.csv`, `final_clean_numeric_dataset.csv`, `balanced_training_data_final.csv` and `final_train_ready_scrubbed.csv`.

## Scope

This is an offline benchmark of frame-level classifiers on one public dataset. It has no real-time service, no deployment and no tests on other vehicles. Per-model test scores are single-split numbers without confidence intervals.

## License

MIT, see [LICENSE](LICENSE). The dataset has its own terms; see the HCRL page.
