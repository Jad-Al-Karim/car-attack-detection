# FIX_REPORT.md: Car Attack Detection

Branch `fix/bug-report` (8 commits on top of `main`, not pushed). The plan and its decisions are in [FIX_PLAN.md](FIX_PLAN.md). The facts behind each finding are in [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md).

## 1. Summary

- **All findings are fixed:** the 12 findings of BUG_REPORT Part B (B1–B12), the 11 new findings from the verification (N1–N11) and 4 found while fixing (N12–N15). None was rated "Not confirmed", so none was skipped.
- **The old notebooks are replaced** by a tested package, `src/can_ids`, and two report notebooks that only read its outputs.
- **The old "100%" results do not carry over.** They came from a random, balanced split with `Timestamp` as a feature. They also came from a pipeline that lost 46% of the Fuzzy rows and all of `normal_run_data.txt`.
- **On the new time-ordered test set the scores are still near-perfect** (final model AdaBoost: test macro-F1 0.99999).
  - That is mostly because the task is easy, not because of leakage. DoS, Gear and RPM each use one fixed CAN ID; an ID-only baseline already reaches macro-F1 0.85. Payload and timing features close the rest.
- **The models do not carry over to another day.** On `normal_run_data.txt` they flag **4–13% of normal frames as attacks**; the final model flags 6.4%. Only Naive Bayes stays low (0.05%), and it has the lowest test score.
  - This is the main remaining limitation, and the README says so.
- **The results are reproducible.** A second full run in a fresh environment built from the pinned versions re-parsed the raw files. Every score and confusion matrix matched the committed run; only timings differed.

## 2. Before / after

**Old** values are copied from the old README; they cannot be compared directly with the new ones.
- **Old setup:** 768,441 rows, random stratified 80/20 split (153,689 test rows, 81% attacks after balancing). The 11 features included `Timestamp`. The AdaBoost grid search used rows that were also in the test set.
- **New setup:** 2,153,391 test frames from the last 15% of each capture's attack bursts, at the natural class mix (15.7% attacks). The 14 features include no `Timestamp`. Settings and the final model were chosen on validation only.

| Model | Old: accuracy (leaky, balanced) | New: test accuracy | New: test macro-F1 | New: test errors | New: false alarms on `normal_run` (another day) |
|---|---|---|---|---|---|
| ID-only baseline | – | 0.9075 | 0.8479 | 199,147 | 10.2% |
| AdaBoost (final) | 100.00% | 0.999998 | 0.99999 | 5 | 6.4% |
| Extra Trees | 100.00% | 0.99999 | 0.99996 | 21 | 12.3% |
| XGBoost | 100.00% | 0.99999 | 0.99997 | 16 | 7.7% |
| Random Forest | 100.00% | 0.99999 | 0.99997 | 20 | 10.4% |
| SVM (RBF) | 99.99% | 0.99998 | 0.99994 | 35 | 6.7% |
| Neural Network (MLP) | 99.99% | 0.99997 | 0.99989 | 73 | 5.3% |
| KNN | 99.98% | 0.99997 | 0.99988 | 75 | 12.6% |
| Decision Tree | 99.94% | 0.99989 | 0.99965 | 228 | 12.8% |
| Naive Bayes | 99.03% | 0.99881 | 0.99576 | 2,570 | 0.05% |
| Logistic Regression | 98.34% | 0.99977 | 0.99925 | 504 | 3.8% |

Notes on the table:
- **The final AdaBoost** is the version refit on the whole undersampled training part (3.3M rows), which is why it shows 5 errors. The per-model rows are fits on the shared 500k sample; AdaBoost's own row there has 8 errors.
- **Final model, per class:** recall 1.0 for every class. Fuzzy precision is 0.99992, Normal false-positive rate 2.8e-6, and no attack frame was missed. AdaBoost and Extra Trees tied at validation macro-F1 1.0; the tie went to the model listed first.
- **Accuracy is shown only for comparison.** With 84% Normal frames it is not a useful headline.
- **The numbers did not drop the way FIX_PLAN §5 expected.** The plan expected Fuzzy to become hard. It did not: with the timing features, Fuzzy recall is 0.999–1.0 for every model except Naive Bayes (0.992).
  - The hard part shows up somewhere else: false alarms on traffic from a different day.
  - 89.8% of test payloads also appear in training, so the in-capture test mostly checks recall of known traffic, not generalisation.

## 3. Findings

**Status:** Fixed / Not fixed / N/A. **Evidence:** a check in the Phase 5 script (section 5), a test in `tests/`, or a file.

### BUG_REPORT Part B

| ID | Finding (verified status) | Status | What changed | Evidence |
|---|---|---|---|---|
| B1 | `Timestamp` as a feature (Partly confirmed) | Fixed | 14 features, none time-based. Split by attack burst in time order, with a ≥ 3 s guard at each cut. Timing features use past frames only. | `test_timestamp_is_not_a_feature`, `test_parts_are_time_ordered_with_guard`, `test_features_are_causal`. A Timestamp-only tree on the new split scores test macro-F1 0.201, so time no longer predicts the class. |
| B2 | Tuning rows inside the test set (Confirmed) | Fixed | Every model is tuned on train → validation; test is scored once at the end. `check_no_leakage` raises if index sets overlap. | `test_tuning_rows_never_in_test`; overlap of train_full / train_sample / val_sample with test = 0 / 0 / 0. |
| B3 | Balanced train and test (Confirmed) | Fixed | Normal is undersampled in training only. Validation and test keep the natural mix; test is scored in full. | `test_undersampling_touches_train_only`, `test_test_part_keeps_every_frame_of_its_window`; test attack share 0.1569. |
| B4 | Silent data loss (Confirmed) | Fixed | Explicit parser; every file must satisfy kept + rejected = lines. A missing file, a wrong-case name or a missing class raises an error. | `test_every_line_kept_after_a_short_first_row`, `test_missing_class_fails_loudly`, `test_wrong_case_file_name_fails_on_every_os`; real data: 0 rejected in the captures, 1 in normal_run (truncated last line). |
| B5 | DLC < 8 frames and Normal shrinkage (Confirmed) | Fixed | Short frames are kept; missing bytes are padded with -1; the flag is read at field 3 + DLC. | `test_short_frame_parsed_and_flag_read_after_data`, `test_padding_reaches_the_matrix`; DLC distribution equals the VERIFICATION table. |
| B6 | pandas 3 `KeyError` (Confirmed) | Fixed | Old cleaning code removed. The new code uses numpy for the data path. | Full pipeline ran twice with pandas 3.0.1, exit 0. |
| B7 | scikit-learn `n_jobs` on LogisticRegression (Confirmed) | Fixed | `n_jobs` removed. | `test_logistic_regression_has_no_n_jobs`. |
| B8 | Claims vs code (Confirmed) | Fixed | README rewritten: no cross-validation claim, no old numbers, no feature the code does not have. The headline numbers were checked against `metrics.json`. | Phase 5 checks B8. |
| B9 | Metrics (Confirmed) | Fixed | Metrics now cover macro-F1, per-class precision and recall, binary attack recall, Normal false-positive rate and error counts. They also cover a Fuzzy-vs-Normal slice, false alarms on normal_run and latency. Ties are shown as ties, never ranked by training time. | `test_metrics_on_a_hand_made_confusion_matrix`, `test_false_alarm_rate_and_fuzzy_slice`. |
| B10 | Reproducibility (Confirmed) | Fixed | Exact `==` pins, a fixed seed (42), a JSON log per run and a joblib model bundle (model + label mapping + feature list) that refuses a feature mismatch. | `test_bundle_round_trip`, `test_requirements_are_pinned`; the fresh-environment rerun matched exactly (section 5). |
| B11 | CI (Confirmed) | Fixed | Python versions quoted (`"3.11"`, `"3.12"`); ruff and pytest steps; current action versions. | `test_python_versions_are_strings`, `test_ci_runs_pytest_and_lint`; `yaml.safe_load` gives `['3.11', '3.12']`. CI has not run on GitHub (nothing pushed). |
| B12 | Documentation and licence (Confirmed) | Fixed | MIT `LICENSE` restored. HCRL citation and dataset URL added. Setup steps and project tree are correct. `SETUP_COMPLETE.md` deleted. | Phase 5 checks B12. |

### New findings from VERIFICATION_REPORT

| ID | Finding | Status | What changed / evidence |
|---|---|---|---|
| N1 | `normal_run_data.txt` gave 0 training rows; `DLC:` token misread; first line skipped | Fixed | Token parser checks each label; all 988,871 frames are kept, including the first line and byte 7. Used only as a held-out false-alarm set (decision 2). `test_normal_run_line_keeps_every_byte`. |
| N2 | pandas parser dropped 30% of Gear and 46% of Fuzzy rows | Fixed | Own line parser plus the line-count check. Fuzzy 3,838,860 and Gear 4,443,142 lines kept. `test_every_line_kept_after_a_short_first_row`. |
| N3 | Short rows labelled as attacks | Fixed | Flag read at field 3 + DLC. All 171,805 short frames are `R` and labelled Normal; `T` counts equal the raw counts. |
| N4 | Identical 891,068-row tail in all four captures | Fixed | Tail kept once as its own source, split by time with guards. 2,673,204 copies removed. `test_build_dataset_structure`, `test_tail_split_once_with_guards`. |
| N5 | A chronological split has no attacks in its test part | Fixed | Split by burst inside each capture. Every capture's attack class is in train, validation and test. `test_every_class_in_every_part`. |
| N6 | Attacks separable by ID alone | Fixed (reported) | The ID-only baseline is trained and reported next to every model (test macro-F1 0.848). The README explains why the task is easy. The ID stays a feature (decision 4). |
| N7 | `'\s+'` escape warning | Fixed | Cell removed; no regex parsing in `src/`. |
| N8 | Cleaning notebook had no outputs | Fixed | Old notebooks deleted. The two new notebooks were executed top to bottom with nbconvert and saved with outputs. |
| N9 | Notebook cells run out of order | Fixed | New notebooks: execution counts 1..7 and 1..6 in order, 0 errors; every cell reads files, none depends on hidden state. |
| N10 | `warnings.filterwarnings('ignore')` | Fixed | Not used anywhere. `test_warnings_are_not_silenced`. |
| N11 | README called Fuzzy "fuzzy logic" | Fixed | README: Fuzzy = fuzzing (random IDs and payloads); Gear and RPM = spoofing. |

### Found while fixing

| ID | Finding | Status | What changed / evidence |
|---|---|---|---|
| N12 | Every capture jumps in time (DoS by 22 s) before the shared tail, so timing features would span a gap that never happened | Fixed | Frames are cut into segments at gaps > 1 s; timing features reset in each segment (5 segments). `test_timing_resets_at_segment_boundary`. |
| N13 | Old cleaning cells 1–4 read the raw files with their first data row as a header | Fixed | The new parser has no header handling; `count_lines` is independent of the parser and its count must equal kept + rejected. |
| N14 | `normal_run_data.txt` was recorded on another day (2016-11-14 vs 2016-11-03) and covers only 506 s | Documented | It is the false-alarm test for unseen traffic. It is not mixed into training, and this is why it measures generalisation. |
| N15 | `VERIFICATION_REPORT.md` was untracked | Fixed | Committed in `08f2e04`. |
| N16 | False alarms on another day's normal traffic are 4–13% for 9 of 10 models | **Not fixed (open)** | A result, not a code bug. Fixing it needs data from more sessions, or a false-alarm threshold chosen on separate validation traffic. Tuning against `normal_run` would leak the held-out set, so nothing was tuned. See section 6. |

**Process note:** commit `363c66d` (step 5) contained one failing test. A lint change, `zip(..., strict=True)`, broke the brute-force reference helper in `tests/test_features.py` when an ID had no earlier frame. The helper was fixed in `d43e85b`; the assertion is unchanged. The `strict=True` calls in `src/` always get inputs of equal length, and both full runs used them without error.

**Deviation from the plan:** FIX_PLAN step 3 listed `tests/test_models.py` and `tests/test_evaluate.py`. Those tests live in `tests/test_train.py` instead. All the planned regression tests exist (45 tests).

## 4. Files

| Change | Files |
|---|---|
| Added | `src/can_ids/` (`__init__`, `config`, `data`, `split`, `features`, `models`, `train`, `evaluate`, `artifacts`, `pipeline`), `tests/` (6 test files + `conftest.py` with a synthetic data generator), `notebooks/01_data_report.ipynb`, `notebooks/02_model_report.ipynb`, `pyproject.toml`, `requirements-dev.txt`, `LICENSE`, `reports/data_summary.json`, `reports/metrics.json`, `reports/runs/run_20261216T114012Z.json`, `FIX_PLAN.md`, `FIX_REPORT.md`, `VERIFICATION_REPORT.md` |
| Changed | `README.md`, `requirements.txt` (exact pins; seaborn and jupyter dropped, D8), `.github/workflows/python-ci.yml`, `.gitignore` (`data/`, `artifacts/`, `*.npz`) |
| Deleted (approved) | `SETUP_COMPLETE.md`, `Cleaning the datasets.ipynb`, `Cars Attack detection Models.ipynb`, `more models for detection.ipynb` |
| Not touched | Raw data files, the old intermediate CSVs (git-ignored; listed in the README as obsolete), `car_attack_detection_env/` |

## 5. Verification (Phase 5)

- **Clean environment:** fresh `venv` with Python 3.12.9, then `pip install -r requirements-dev.txt` and `pip install .` (not editable). Versions installed: numpy 2.4.2, pandas 3.0.1, scikit-learn 1.8.0, xgboost 3.2.0, joblib 1.5.3.
- **Full pipeline from raw:**
  - Command: `python -m can_ids.pipeline --reprepare`, with outputs in a scratch folder so the committed reports stayed untouched.
  - Exit 0 after 3 h 28 min; the committed run took 4 h 12 min.
  - `data_summary.json` is byte-identical. In `metrics.json` every non-timing field is identical: all scores, confusion matrices, false-alarm rates, the final model and the 500k training size. Only fit and predict times differ.
- **Tests:** in the clean environment, `pytest` gives 44 passed, `pytest -m data` (real raw files) 1 passed, and `ruff check .` passes.
- **VERIFICATION checks:**
  - 35 checks, all PASS. The script (`verify_checks.py`) stays outside the repo, in the session scratch folder; its output is summarised in the Evidence columns above.
  - The first run of the script flagged one false failure: it required every notebook cell to have output, and the import cell has none. The condition was corrected; the notebooks did not change.
- **CI file:** `yaml.safe_load` gives the matrix `['3.11', '3.12']`; the steps are checkout@v4, setup-python@v5, pip install, `ruff check .`, `pytest -v`.
- **Git:**
  - `git status` is clean.
  - No data, model or venv file is tracked; only `requirements*.txt` match `*.txt`.
  - Nothing has been pushed.
- **Commits** (`main..fix/bug-report`), plus the commit that adds this report:
  ```
  08f2e04 Add verification report and approved fix plan
  1690eff Step 1: explicit raw-data loader that fails loudly (B4, B5, N1-N4, N7, N12)
  46cce3b Step 2: time-ordered burst split and causal features without Timestamp (B1, B3, N5, N6)
  9d41af6 Step 3: training, tuning and evaluation without test leakage (B2, B3, B6, B7, B9, N6, N10)
  986a892 Step 4: model bundle and exact dependency pins (B10)
  363c66d Step 5: CI runs ruff and pytest on quoted Python 3.11/3.12 (B11)
  810177b Step 3 results: full real-data run (10 models + ID baseline)
  d43e85b Step 6: README, LICENSE, two report notebooks; remove old notebooks (B8, B12, N8, N9, N11)
  ```

## 6. Open items

1. **Generalisation to new traffic (N16).** The in-capture test is near-perfect, but 9 of 10 models raise 4–13% false alarms on another day. Options, none done:
   - get captures from more sessions or vehicles;
   - choose a decision threshold for a false-alarm budget on separate held-out normal traffic (needs a second normal capture, so that `normal_run` stays untouched);
   - drop or normalise session-specific features.
2. **CI has never run on GitHub.** The workflow was checked locally only (YAML parse, ruff, pytest). It will run on the first push of `fix/**` or on a PR.
3. **Single split, no confidence intervals.** The models differ by a few dozen errors out of 2.15M frames; treat the top models as tied.
4. **Old intermediate CSVs** are still in the project folder. They are git-ignored, nothing uses them, and deleting them was out of scope.

## 7. Reproduce from a fresh clone

```powershell
git clone <repo> ; cd <repo> ; git checkout fix/bug-report
py -3.12 -m venv .venv ; .\.venv\Scripts\Activate.ps1      # Linux: python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt ; pip install -e .
# put DoS_dataset.csv, Fuzzy_dataset.csv, gear_dataset.csv, RPM_dataset.csv, normal_run_data.txt in the repo root (HCRL Car-Hacking dataset)
pytest ; pytest -m data ; ruff check .
python -m can_ids.pipeline              # ~3.5-4 h; writes reports/metrics.json, reports/runs/, artifacts/model.joblib
jupyter nbconvert --to notebook --execute --inplace notebooks/01_data_report.ipynb notebooks/02_model_report.ipynb
```

Expected: test macro-F1 0.99999 for the final AdaBoost, 0.8479 for the ID-only baseline, and a 6.44% false-alarm rate on `normal_run_data.txt`.

## 8. Draft CV wording

> Rebuilt a CAN-bus intrusion-detection benchmark (HCRL Car-Hacking dataset, 5 classes, 14M frames) as a tested Python package. Found and fixed data loss (46% of one attack class silently dropped), test-set leakage in tuning, and a time-based shortcut. Replaced the random split with a time-ordered, burst-level split and added an ID-only baseline. 10 models are compared on one seeded sample with validation-only selection; the best reaches macro-F1 0.99999 on held-out bursts, while showing that false alarms on traffic from another day stay at 4–13%.

Do not use the old "100% accuracy" or "5-fold cross-validation for 10 models" wording.
