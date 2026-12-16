# VERIFICATION_REPORT.md: Car Attack Detection (Part B of BUG_REPORT.md)

Review date: 2026-12-14. Scope: `Car Attack Detection/` only. Part A of `BUG_REPORT.md` (ETL) was ignored.
Nothing in the project was modified; all runs happened on a copy in a scratch folder (deleted at the end).

Evidence tags: **[Observed]** I ran it and saw it. **[From code]** read in a file or cell. **[From saved output]** stored notebook output, not re-run.
Numbers marked "sampled" are the only sampled ones; everything else was computed on all rows.

---

## 1. Environment and inventory

**[Observed]** Windows 11 (NT 10.0.26300), 15.6 GB RAM, 12 logical CPUs.
I used the project's own `.venv` (Python 3.12.9) for every notebook run and data check, because it is the environment `SETUP_COMPLETE.md` describes:

| Package | Project `.venv` | Throwaway env A (old) | Throwaway env B (latest) |
|---|---|---|---|
| pandas | 3.0.1 | 2.3.3 | 3.1.2 |
| numpy | 2.4.2 | 2.5.5 | 2.5.5 |
| scikit-learn | 1.8.0 | 1.10.0 | 1.10.0 |
| xgboost | 3.2.0 | n/a | n/a |

Global `python` is 3.12.9 with pandas 3.0.5, scikit-learn 1.9.0 and no xgboost; I used it only for one scikit-learn 1.9.0 check.

**[Observed]** `git -C "Car Attack Detection" log -5`: two commits only.
```
bbb26e1 2026-03-01 Delete LICENSE
4f290bc 2026-02-28 Initial commit: Car Attack Detection with 10 ML models
```
`git status --short` was empty before I started (all CSV/TXT data is git-ignored). Tracked files (`git ls-files`): `.github/workflows/python-ci.yml`, `.gitignore`, the three notebooks, `README.md`, `SETUP_COMPLETE.md`, `requirements.txt`. No `.py` file and no `LICENSE`.

**[Observed]** Data files on disk (`DoS`, `gear`, `Fuzzy`, `RPM` are raw captures without header; "lines" = file lines):

| File | Size (bytes) | Rows / lines |
|---|---|---|
| `DoS_dataset.csv` | 190,058,708 | 3,665,771 |
| `gear_dataset.csv` | 230,320,414 | 4,443,142 |
| `Fuzzy_dataset.csv` | 198,520,767 | 3,838,860 |
| `RPM_dataset.csv` | 239,581,936 | 4,621,702 |
| `normal_run_data.txt` | 87,371,776 | 988,872 lines |
| `normal_dataset_clean_withR.csv` | 59,907,285 | 988,871 rows |
| `master_dataset_final.csv` | 818,907,142 | 14,427,180 rows |
| `final_clean_numeric_dataset.csv` | 1,039,528,075 | 14,165,782 rows |
| `balanced_training_data_final.csv` | 56,714,602 | 780,425 rows |
| `final_train_ready_scrubbed.csv` | 57,337,833 | 768,441 rows |

**[Observed]** Reproduction check: re-running `Cleaning the datasets.ipynb` on the raw files in the scratch copy produced a `master_dataset_final.csv` and `final_clean_numeric_dataset.csv` with the **same MD5** as yours. Cell 12 then failed (see B6), so I rebuilt cells 12-13 with a pandas-3-compatible one-liner in a throwaway script; the resulting scrubbed table has identical content to your `final_train_ready_scrubbed.csv` (768,441 rows, same per-class counts). So the data I analysed is the data your notebooks used.

**[From saved output]** Notebooks with stored outputs:
- `Cleaning the datasets.ipynb`: **none** (no outputs, no execution counts).
- `Cars Attack detection Models.ipynb`: cells 0-3 have outputs (cell 3 has outputs but no execution count; cell 4 is empty).
- `more models for detection.ipynb`: cells 2, 4, 6, 8, 10, 12, 14, 16, 18. Execution counts are out of order (cell 8 = 5, cell 10 = 11, cell 12 = 7, cell 14 = 8).

**Instruction conflicts:** there is no `CLAUDE.md` in the project or in `both/`. `both/.claude/settings.local.json` contains one permission entry for a grep in `ETL_pipline/docs`; it holds no instructions for this project, so nothing was applied or ignored. The global `~/.claude/CLAUDE.md` rule "present a plan before changing 3+ files" did not apply because nothing was changed.

---

## 2. Summary table

| ID | BUG_REPORT claimed | Verdict | Key evidence | Severity now (BUG_REPORT) |
|---|---|---|---|---|
| B1 | `Timestamp` is a feature + random split = leakage | **Partly confirmed** | `Timestamp` is one of 11 features. Timestamp-only tree: 85.78% (random split) vs 20.31% majority, so well above chance but not ~100%. Without `Timestamp` the same tree gets 99.95%. Within a single capture Timestamp alone equals the majority rate. | High (Critical): invalid for deployment, but it is not what produces the 100% scores (see N6) |
| B2 | Tuning rows are inside the test set | **Confirmed** | 76,845 of 76,845 tuning rows (100%) are in the 153,689-row test set. | Medium (High): practical effect nil, because the chosen parameters tie with another candidate at 1.0000 |
| B3 | Train and test are class-balanced | **Confirmed** | Test = 31,217 per attack class, 28,821 Normal; attack share 81.25% in both train and test vs 14.07% in the raw attack captures. | High (High) |
| B4 | Cleaning silently drops data, prints "DONE" | **Confirmed** (file-name and swallow parts as written; the "short first row" variant did not occur) | `Gear_dataset.csv` vs `gear_dataset.csv` fails on a case-sensitive folder; real silent loss is larger: 30.4% of Gear and 46.4% of Fuzzy rows vanish on Windows with no message (N2). | **Critical** (High) |
| B5 | DLC < 8 dropped; Normal shrinks ~12k | **Confirmed** (shrinkage cause differs) | Final `DLC` column is 8.0 in 768,441 of 768,441 rows. Normal shrinks by 11,984 rows because every `normal_run_data.txt` row has the text `DLC:` in its DLC column (N1). | High (High) |
| B6 | Balancing cell crashes on pandas 3.x | **Confirmed** | `KeyError: 'Label_Encoded'` on pandas 3.0.1 (the installed version) and 3.1.2; works on 2.3.3. | High (High) |
| B7 | `LogisticRegression(n_jobs=-1)` crashes on latest scikit-learn | **Confirmed** | `TypeError` on scikit-learn 1.10.0; works on 1.8.0 and 1.9.0 with a deprecation warning ("removed in 1.10"). | Medium (High): only on 1.10+, fine on installed 1.8.0 |
| B8 | README/CV claims go beyond the notebooks | **Confirmed** | CV only in AdaBoost's grid search; 8 models >= 99.9% and 6 >= 99.99%. README numbers match saved output. | Medium (Medium) |
| B9 | Metrics cannot separate the models | **Confirmed** | `average='weighted'`; ties (4 models at exactly 100%) ranked by training time; no false-positive rate. Per-class recall does exist. | Medium (Medium) |
| B10 | Nothing saved or pinned | **Confirmed** | No `joblib`/`pickle` anywhere; `requirements.txt` only has `>=`; cells depend on earlier cells. Both model notebooks run clean top to bottom here; the cleaning notebook does not. | Medium (Medium) |
| B11 | CI is ineffective, matrix entry wrong | **Confirmed** | Parsed matrix `[3.8, 3.9, 3.1, 3.11]`; zero tracked `.py` files. `gh` not installed, so run history not checked. | Low (Medium): the CI cannot catch anything either way, but nothing depends on it yet |
| B12 | Docs and repo hygiene | **Confirmed** | `LICENSE` missing; `SETUP_COMPLETE.md` makes false claims; "SVM (Linear)" never built. | Low (Low) |

Verdict counts: **Confirmed 11, Partly confirmed 1, Not confirmed 0, Already fixed 0, Cannot verify 0** (parts of B11 and B8 are listed in section 6).
New findings: **N1-N11**.

---

## 3. Detail per finding

### B1. `Timestamp` as a feature (Partly confirmed)

**Features used [From code]:** both model notebooks do `X = df.drop(columns=['Label_Encoded', 'Label'])`, so the 11 features are `Timestamp, ID, DLC, D0..D7` ([From saved output]: "Features: 11"). `Cleaning` cell 13 lists the same 11 as `numeric_cols`.

**Commands [Observed]** (throwaway script on `final_train_ready_scrubbed.csv`, `DecisionTreeClassifier(max_depth=10, random_state=42)`, stratified random 80/20 with `random_state=42`):

| Setup | Accuracy |
|---|---|
| Majority class (Normal is the smallest class; each attack class is 20.31%) | 20.31% |
| (a) `Timestamp` only, random split | **85.78%** |
| (b) all features except `Timestamp`, random split | **99.95%** |
| all 11 features, random split | 99.94% |
| (a') `Timestamp` only, time-ordered split (earliest 80% train, latest 20% test) | 66.08%, but the test part contains only DoS (101,561) and Normal (52,128), so the number is not meaningful (see N5) |
| all except `Timestamp`, time-ordered split | 100.0% (same degenerate test part) |

**Timestamp range per label [Observed]:** span in seconds DoS 2,274; Fuzzy 2,455; Gear 1,682; RPM 1,940; **Normal 10,179** (Normal rows are the `R` rows of all four captures, so they cover the whole recording). The attack (`T`) rows of the four captures sit in disjoint windows: RPM 1478191030.97-1478192970.84, Gear 1478193191.27-1478195126.68, Fuzzy 1478195722.78-1478198177.33, DoS 1478198377.19-1478200651.44.

**Contiguous runs [Observed]:** sorted by time in the final file there are 78,021 label runs in 768,441 rows. In the raw captures `T` rows are interleaved with `R` rows: DoS 421,561 runs, Gear 409,722, Fuzzy 259,468, RPM 476,479, median run length 1 message. At burst level there are exactly 300 injection bursts per capture (gap > 1 s between `T` messages), matching the HCRL description.

**Per-capture check [Observed]** (raw files, `Timestamp` only, `T` vs `R`): random split accuracy equals the majority rate (DoS 0.8402 vs 0.8400, Gear 0.8656 vs 0.8660, Fuzzy 0.8718 vs 0.8720, RPM 0.8583 vs 0.8580).

**Conclusion.** The report's pass condition ("Timestamp alone scores far above the majority rate on a random split") is met in the combined 5-class file (85.78% vs 20.31%), so the finding stands as a validity problem. Two parts of the mechanism are wrong:
1. The leak is *which capture a row came from*, not message-level memorisation: inside one capture Timestamp alone does no better than the majority class, because injected and normal messages are interleaved.
2. Timestamp is not what makes the models perfect. Remove it and a depth-10 tree still gets 99.95%. The real shortcut is `ID` (N6).
A live service cannot use an absolute timestamp, so the feature should still go.

### B2. Tuning rows inside the test set (Confirmed)

**Command [Observed]:** reproduced `train_test_split(X, y, test_size=0.1, stratify=y, random_state=42)` and `test_size=0.2, stratify=y, random_state=42` on the real `X, y`.
```
tune rows 76845  test rows 153689  tune inside test 76845 (100.00%)
```
Matches [From saved output] "Tuning on 76845 samples" and "Final Test Set Size: 153689".

**Grid scores [Observed]** (re-ran the grid on the same 76,845 rows, 5-fold; stored output only has `best_score_` = 1.0000, which I reproduced):

| max_depth | lr | n_est | mean CV acc |
|---|---|---|---|
| 3 | 1.0 | 100 | 1.000000 |
| 3 | 0.5 | 100 | 1.000000 |
| 2 | 1.0 | 100 | 0.999974 |
| 3 | 0.5 | 50 | 0.999974 |
| 3 | 1.0 | 50 | 0.999974 |
| 2 | 0.5 | 100 | 0.999909 |
| 2 | 1.0 | 50 | 0.999896 |
| 2 | 0.5 | 50 | 0.999154 |
| 1 | 0.5 | 100 | 0.969328 |
| 1 | 0.5 | 50 | 0.949235 |
| 1 | 1.0 | 100 | 0.934400 |
| 1 | 1.0 | 50 | 0.862411 |

**Conclusion.** Overlap is exactly 100%. "Every candidate scores about 1.0000" is overstated: 7 of 12 are >= 0.9999 and the 5 depth-1/shallow ones are lower. The selected parameters tie with `lr=1.0` at 1.0000, so the choice is arbitrary but also harmless; the tuning rows being in the test set did not change any reported number. Only AdaBoost is tuned [From code].

### B3. Balanced train and test (Confirmed)

**[Observed]** class counts from the same 80/20 split:
- Train: DoS/Fuzzy/Gear/RPM 124,868 each, Normal 115,280.
- Test: DoS/Fuzzy/Gear/RPM 31,217 each, Normal 28,821. Attack share 81.25% in both train and test.
- Raw captures: 2,331,517 `T` rows of 16,569,475 lines = **14.07%** attack (13.3% if the 988,872 `normal_run_data.txt` lines are counted as normal).

**Why it is balanced [Observed]:** `final_clean_numeric_dataset.csv` has Normal 12,243,650, RPM 654,897, DoS 587,521, Gear 523,629, Fuzzy 156,085. Cell 12 cuts every class to the smallest (Fuzzy = 156,085), so Normal keeps 1.3% of its rows. The smallest class is small because of N2 (row loss), not because the data has so few Fuzzy attacks (raw: 491,847).

### B4. Silent data loss in cleaning (Confirmed)

1. **File name [From code]:** cell 7 lists `'Gear_dataset.csv'`; the file on disk is `gear_dataset.csv`; cell 3 and the README use lower case. Windows hides it ([Observed]: Gear rows are present in your master file).
2. **Case-sensitive reproduction [Observed]:** I made a scratch folder with the case-sensitive attribute (`fsutil file setCaseSensitiveInfo`), put the first 3,000 lines of each real file in it and ran cell 7's code unchanged:
```
Processing Gear_dataset.csv...
!!! Error loading Gear_dataset.csv: [Errno 2] No such file or directory: 'Gear_dataset.csv'
DONE! Saved 11999 records to master_dataset_final.csv
Label: Normal 9930, DoS 825, Fuzzy 788, RPM 456      (no Gear)
```
3. **Swallowing [From code]:** each load is inside `try ... except Exception as e: print(...)`; the loop continues and `if all_data:` accepts any non-empty list. Nothing asserts that five labels exist.
4. **The report's "short first row" scenario did not occur [Observed]:** the first row of every raw file has 12 fields. However, the same underlying behaviour (pandas guessing the column count from a short row) **did** happen in the middle of the files and it is much worse: see N2.

### B5. DLC < 8 and Normal shrinkage (Confirmed, cause differs)

**Raw rows by number of fields / DLC [Observed]:**

| File | DLC 8 (12 fields) | DLC 5 (9 fields) | DLC 6 (10 fields) | DLC 2 (6 fields) |
|---|---|---|---|---|
| DoS | 3,634,583 | 0 | 0 | 31,188 |
| Gear | 4,402,977 | 0 | 0 | 40,165 |
| Fuzzy | 3,751,024 | 53,451 | 3 | 34,382 |
| RPM | 4,580,226 | 0 | 0 | 41,476 |
| `normal_run_data.txt` | 928,136 | 50,606 | 0 | 10,129 (+1 truncated line) |

**DLC in the final cleaned CSV [Observed]:** `{8.0: 768441}`. In `final_clean_numeric_dataset.csv` the DLC column only has `'8'` (13,237,647) and the text `'DLC:'` (928,135). So DLC < 8 frames never reach a model and `DLC` is a constant feature.

**Per-class rows at each stage [Observed]:**

| Stage | DoS | Fuzzy | Gear | RPM | Normal |
|---|---|---|---|---|---|
| Raw (T rows for attacks; R rows + `normal_run_data.txt` for Normal) | 587,521 | 491,847 | 597,252 | 654,897 | 14,237,958 + 988,871 = 15,226,829 |
| After merge (`master_dataset_final.csv`, cell 7) | 618,709 | 243,918 | 563,794 | 696,373 | 12,304,386 |
| After hex conversion + `dropna` (cell 10) | 587,521 | 156,085 | 523,629 | 654,897 | 12,243,650 |
| After balancing (cell 12 logic) | 156,085 | 156,085 | 156,085 | 156,085 | 156,085 |
| After scrub (cell 13) = final file | 156,085 | 156,085 | 156,085 | 156,085 | **144,101** |

(After merge, DoS/Fuzzy/Gear/RPM include the short DLC<8 rows that are wrongly given an attack label; see N3.)

**Which steps remove Normal rows [Observed]:**
- Cell 10: 60,736 `normal_run_data.txt` rows with DLC 2 or 5 (their D6/D7 are NaN). The `R`-flag rows with DLC < 8 from the attack captures are labelled attack, not Normal, and are also dropped here.
- Cell 13: all of the 11,984 Normal rows in the balanced sample that come from `normal_run_data.txt`, because their DLC value is the string `DLC:` (N1). `to_numeric(errors='coerce')` makes them NaN.

**Dropped examples [Observed]** (from the re-run master file):
```
A) Normal, normal_run DLC 5, dropped in cell 10 (D6, D7 = NaN):
   1479121741.704837  02b0  DLC:  5.0  50 ff 02 07 88 NaN NaN  Normal
   1479121492.628432  02b0  DLC:  5.0  1d ff 0a 07 ef NaN NaN  Normal
   1479121728.194921  02b0  DLC:  5.0  f6 ff 00 07 c2 NaN NaN  Normal
   1479121826.71805   02b0  DLC:  5.0  59 ec 00 07 e7 NaN NaN  Normal
B) attack-labelled DLC 2 rows from attack files, flag 'R' sits in D2, dropped in cell 10:
   1478199537.618156  05f0  2  01 00 R NaN NaN NaN NaN NaN  DoS
   1478192426.919575  05f0  2  01 00 R NaN NaN NaN NaN NaN  RPM
   1478198641.411852  05f0  2  01 00 R NaN NaN NaN NaN NaN  DoS
C) full-length normal_run rows, DLC column = 'DLC:', dropped in cell 13:
   1479121527.709966  043f  DLC:  8.0  03 45 60 ff 5d a6 0c  Normal
   1479121731.788973  0370  DLC:  8.0  00 21 00 00 00 00 00  Normal
   1479121615.833794  043f  DLC:  8.0  02 45 60 ff 63 30 17  Normal
```

**`normal_run_data.txt` parsing with different DLC values [Observed]** (cell 5 code on 20 sample lines, 10 with DLC 8, 5 with DLC 5, 5 with DLC 2):
```
DLC 8: Timestamp ok, ID ok, DLC='DLC:', D0=8 (the DLC itself), D1..D7 = data bytes 0..6, data byte 7 lost
DLC 5: DLC='DLC:', D0=5, D1..D5 = 5 data bytes, D6, D7 = NaN
DLC 2: DLC='DLC:', D0=2, D1,D2 = 2 data bytes, D3..D7 = NaN
```
The BUG_REPORT guess ("layout changes with DLC") is only part of it: even DLC-8 lines are misaligned.

### B6. pandas 3 (Confirmed)

**[Observed]** the cell 12 expression on the real notebook run (project `.venv`, pandas **3.0.1**, executed top to bottom):
```
Smallest class has 156085 samples.
Balancing all classes to 156085...
KeyError: 'Label_Encoded'            (cell 12)
FileNotFoundError: balanced_training_data_final.csv   (cell 13, cascade)
```
Throwaway check on a tiny frame: pandas 2.3.3 OK; pandas 3.0.1 and 3.1.2 `KeyError`. So `SETUP_COMPLETE.md`'s environment (pandas 3.0.1) cannot run the committed cleaning notebook. Your stored `balanced_training_data_final.csv` therefore came from a different, older environment (cannot be established which one; see section 6).

### B7. scikit-learn (Confirmed)

**[Observed]** `LogisticRegression(max_iter=1000, random_state=42, solver='lbfgs', n_jobs=-1).fit(...)`:
- scikit-learn 1.8.0 (installed): runs, warning "'n_jobs' has no effect since 1.8 and will be removed in 1.10".
- 1.9.0: same warning, runs.
- 1.10.0: `TypeError: LogisticRegression.__init__() got an unexpected keyword argument 'n_jobs'`.
The notebook calls `warnings.filterwarnings('ignore')` [From code], which hides the deprecation. XGBoost was not tested on 1.10.

### B8. Claims vs notebooks (Confirmed)

| README / CV claim | What the notebooks do [From code / saved output] |
|---|---|
| README "Cross-Validation: 5-fold CV for reliable model evaluation" | `cv=5` appears once, in AdaBoost's `GridSearchCV` on the 10% subset. All 10 models are compared on one 80/20 split. |
| README "GridSearchCV with 5-fold CV for AdaBoost" | Correct. |
| CV: "5-fold cross-validation and GridSearchCV tuning" for 10 models | Only AdaBoost. The other nine use fixed settings (DT depth 10; RF and ET depth 15; XGBoost depth 6; KNN k=5; SVC C=10; MLP (128, 64)). |
| CV: "six models exceeded 99.9%" | **8** models are >= 99.9% (Extra Trees, XGBoost, Random Forest, AdaBoost 100; SVM 99.9941; MLP 99.9922; KNN 99.9811; Decision Tree 99.9408). **6** are >= 99.99%. (CV text is not in the repo; I only checked the quote in BUG_REPORT.) |
| README "Overfitting Detection" | A train-test gap is printed. It is computed on the leaky/balanced split, so it says little. |
| README "MIT License - see the LICENSE file" | File missing (B12). |

**Every number in the README results table [From saved output vs README]:** all 10 accuracies and training times match the stored output exactly (e.g. Extra Trees 100.00% / 6.75 s, AdaBoost 103.34 s, SVM 99.99% / 30.83 s, MLP 99.99% / 65.10 s, Logistic Regression 98.34% / 4.06 s). I re-ran the notebooks: accuracies reproduced to all printed digits (e.g. SVM 99.994144, KNN 99.981131, Logistic Regression 98.337552). Times did not (re-run Extra Trees 7.13 s, XGBoost 14.52 s, Random Forest 28.32 s, AdaBoost 149.33 s on a loaded machine), so the README's timing-based ranking is machine-dependent. README "~55MB" for the scrubbed CSV: actual 57,337,833 bytes (54.7 MiB), consistent.

### B9. Metrics (Confirmed)

- **[From code]** `precision_score/recall_score/f1_score(..., average='weighted')` in `more models` cell 8; the comparison table uses these.
- Per-class recall exists: `classification_report` per model (cell 12) and the "per-class accuracy" heatmap (cell 18, which is recall from the confusion matrix). It is rounded to two decimals in the reports.
- **No false-positive rate on Normal**, no binary attack-vs-normal view, no error counts.
- **Ties [From code, Observed]:** `sort_values(['Test Acc (%)', 'Time (s)'], ascending=[False, True])`. Four models are at exactly 100.000000%, so their ranks are decided by training time (stored: Extra Trees 6.75 s first; my re-run: 7.13 s, 14.52 s, 28.32 s, 149.33 s, same order but only because of the machine).

### B10. Reproducibility (Confirmed)

- **Restart-and-run-all [Observed], project `.venv`:**
  - `Cars Attack detection Models.ipynb`: 0 errors (542 s).
  - `more models for detection.ipynb`: 0 errors (1,191 s).
  - `Cleaning the datasets.ipynb`: cell 12 `KeyError` (B6), cell 13 `FileNotFoundError` (cascade); everything before ran (892 s).
- **State dependencies [From code]:** Models notebook cells 2 and 3 need `grid_search` (cell 1) and `encoder` (cell 0). `more models` cells 6 and 8 need `grid_search` (cell 4) and `encoder` (cell 2); cells 10, 12, 14, 16, 18 need `results` and `comparison_df` from cells 8 and 10. Empty cells: Cleaning 9, Models 4, more-models 19.
- **Artifacts [From code, Observed]:** `joblib|pickle|.dump|.save(` occurs 0 times in all three notebooks; no `.pkl/.joblib/.model/.h5` file on disk (`.gitignore` also excludes them). The `LabelEncoder` is refit in every notebook; classes `['DoS','Fuzzy','Gear','Normal','RPM']` are implicit alphabetical (Label to code mapping in the CSV matches, so it is consistent today).
- **Pins:** `requirements.txt` = `pandas>=2.0.0, numpy>=1.24.0, scikit-learn>=1.3.0, matplotlib>=3.7.0, seaborn>=0.12.0, xgboost>=1.7.0, jupyter>=1.0.0, ipykernel>=6.25.0`. Nothing pinned.
- **Seeds [From code]:** every model and both splits set `random_state=42` except KNN (deterministic). Stored accuracies reproduced exactly on re-run.

### B11. CI (Confirmed)

- **[Observed]** `yaml.safe_load` of `.github/workflows/python-ci.yml`: `{'python-version': [3.8, 3.9, 3.1, 3.11]}`, all four are floats; `3.10` became `3.1`.
- **[From code]** `flake8 .` runs on a repo with no `.py` file (`git ls-files | grep .py` = 0). `pytest` is installed but **never run** (BUG_REPORT said "no tests"; the workflow has no pytest step at all). The "notebook syntax" step only runs `nbformat.read`. Actions are `checkout@v3` and `setup-python@v3`; Python 3.8 is end-of-life.
- **Run history:** `gh` is not installed on this machine and I did not call the GitHub API anonymously, so I cannot say whether runs passed (section 6).

### B12. Documentation and licence (Confirmed)

- **LICENSE:** not on disk, not tracked; `git show --stat bbb26e1` shows `LICENSE | 21 ---------------------`. README ends with "MIT License - see the LICENSE file" and `SETUP_COMPLETE.md` lists a `LICENSE`.
- **README tree vs reality [Observed]:** it lists the four raw CSVs, `normal_run_data.txt` and `car_attack_detection_env/`. They exist on disk but are git-ignored, so a clone has none of them. The tree omits `.github/`, `.gitignore`, `README.md`, `SETUP_COMPLETE.md`, and the five intermediate CSVs (`normal_dataset_clean_withR`, `master_dataset_final`, `final_clean_numeric_dataset`, `balanced_training_data_final`, `final_train_ready_scrubbed`). The project also has a `.venv/` that the README does not mention.
- **`SETUP_COMPLETE.md`:** package versions are correct for the `.venv` (pandas 3.0.1, numpy 2.4.2, scikit-learn 1.8.0, matplotlib 3.10.8, seaborn 0.13.2, xgboost 3.2.0, jupyter 1.1.1, ipykernel 7.2.0 [Observed]). False: "LICENSE" listed, "All your data files are currently tracked by Git" (`*.csv` is ignored; none tracked), "The CI/CD pipeline will test your code on multiple Python versions" (it cannot, see B11). It tells the reader to `git init` although the repo already has two commits.
- **Dataset link and citation:** README step 1 says "Download the Car Hacking Dataset from [Kaggle](https://www.kaggle.com/)", a link to the Kaggle home page. No dataset name for the HCRL Car-Hacking dataset, no authors, no citation anywhere in the repo.
- **Markdown vs code in `more models`:** cell 7 lists "SVM (Linear)", which is never built (only `SVC(kernel='rbf')`); cell 8 imports `GradientBoostingClassifier` and never uses it.
- **Python version:** README says "Python 3.8+". The installed pandas 3.0.1, numpy 2.4.2 and scikit-learn 1.8.0 all declare `Requires-Python >=3.11`, xgboost 3.2.0 `>=3.10` [Observed from package metadata]. With `>=` bounds pip on 3.8 would pick older releases, so "3.8+" is untested rather than impossible.

---

## 4. New findings

### N1. `normal_run_data.txt` contributes zero rows to the training data (High)
- **Where:** `Cleaning` cell 5 (`sep='\s+'`, `iloc[:, [1, 3, 5, 6..13]]`, `skiprows=1`).
- **[Observed]** Each line is `Timestamp: <ts>  ID: <id>  000  DLC: <n>  <bytes...>`. Token index 5 is the literal `DLC:` and index 6 is the DLC number. The cell therefore writes `DLC='DLC:'`, `D0=<DLC value>`, `D1..D7=data bytes 0..6`; the last data byte is lost and short frames are NaN-padded.
- **Effect [Observed]:** the 988,871 parsed rows reach `master_dataset_final.csv`; 60,736 are dropped in cell 10; the other 928,135 survive to `final_clean_numeric_dataset.csv` and are all dropped in cell 13 because `DLC='DLC:'`. The final file's maximum Normal `Timestamp` is 1478201209.06, i.e. no Normal row has a timestamp from `normal_run_data.txt` (1479121434+). So **"Normal" in all models is only the `R` rows of the four attack captures.** The README's "Normal Run Data: Baseline normal operation data" and the cleaning narrative do not match what is trained.
- `skiprows=1` also discards the first real data row (the file has no header; its first line is `Timestamp: 1479121434.850202  ID: 0350 ...`). One truncated line `Timestamp: 1479121941.287013` has only 2 tokens and becomes an all-NaN row (1 row; this is the single NaN in the DLC counts).

### N2. pandas C parser silently drops 30% of Gear and 46% of Fuzzy rows (Critical)
- **Where:** `Cleaning` cell 7, `pd.read_csv(file_name, header=None, on_bad_lines='skip')`.
- **[Observed]** rows read vs lines in the file, project `.venv` (pandas 3.0.1):

| File | Lines | Rows read | Lost | `T` rows raw -> kept |
|---|---|---|---|---|
| DoS | 3,665,771 | 3,665,771 | 0 | 587,521 -> 587,521 |
| Gear | 4,443,142 | 3,093,898 | 1,349,244 (30.4%) | 597,252 -> 523,629 |
| Fuzzy | 3,838,860 | 2,056,938 | 1,781,922 (46.4%) | 491,847 -> 156,085 |
| RPM | 4,621,702 | 4,621,702 | 0 | 654,897 -> 654,897 |

- **Mechanism [Observed]:** with the default `low_memory=True` the parser works in internal chunks and takes the column count from the first line of each chunk. In Fuzzy, a 9-field row (DLC 5, file line 65,537) starts a chunk, so the following 12-field rows (first one: line 65,538) are treated as "bad" and skipped. Without `on_bad_lines='skip'` the same read raises `ParserError: Expected 9 fields in line 65538, saw 12`. Passing `low_memory=False`, `engine='python'` or `names=[0..11]` reads all 3,838,860 rows. pandas 2.3.3 and 3.0.1 lose the same 1,781,922 rows; pandas 3.1.2 reads all rows.
- **Effect:** no message is printed; the cell prints "Successfully loaded N rows". Fuzzy keeps only 31.7% of its attack rows and becomes the smallest class (156,085), which fixes the size of every class after balancing (B3). The 156,085 Fuzzy rows are also not a random 31.7%: they are the `T` rows that happen to fall in the chunks that survived. Some surviving rows also carry shifted fields (the `Flag` column contains values like `8.0`, `00`, `60`; 63,667 such rows in Fuzzy).
- **Consequence for the planned fix:** correct parsing changes every class size and every metric.

### N3. Short rows are labelled as attacks before they are dropped (Low today, latent)
- **[Observed]** For rows with fewer than 12 fields the flag lands in a data column and `Flag` is NaN, so `lambda x: 'Normal' if x == 'R' else attack_type` labels them as the attack. All 31,188 DoS, 41,476 RPM, 26,459 Gear and 24,166 Fuzzy such rows were true `R` (Normal) rows (0 true `T`). They are removed in cell 10, so no label noise reaches the models, but any change that keeps short frames would mislabel them.

### N4. The four attack captures share an identical 891,068-row tail (Medium)
- **[Observed]** The timestamps 1478200727.419470 to 1478201209.058944 occur in all four files; for all 891,068 shared timestamps the lines are byte-identical across the four files and all are `R`. After merging, these rows exist four times as "Normal" (3,564,272 rows, 2,673,204 of them redundant). All four files also end at the same timestamp (1478201209.058944).
- **Effect:** 33,714 of the 144,101 Normal rows in the final data lie in that window [Observed]. A "train on some captures, test on another" check (BUG_REPORT B1 fix 4) would leak the shared tail. In the final data 77.4% of test rows (118,946 of 153,689) have an exact (ID, DLC, D0-D7) payload that also appears in train, and 431 rows are exact duplicates including `Timestamp` [Observed].

### N5. The suggested time-ordered split has no attacks in its test part (Medium)
- **[Observed]** In every capture the last `T` message comes before the end of the file: Timestamp of last `T` vs file end 1478201209.06: DoS 1478200651.44, Gear 1478195126.68, Fuzzy 1478198177.33, RPM 1478192970.84. A chronological last-20% test split therefore has a `T` share of 0.000 (DoS, Gear, Fuzzy) and 0.003 (RPM) [Observed]. In the combined file, a global time split produced a test part with only DoS and Normal (B1 table). The split proposed in BUG_REPORT B1 (newest 15% test) would give an almost attack-free test set. A time split must be done within the attack window of each capture (for example by burst).

### N6. Attack classes are separable by `ID` alone (High, for interpretation of every score)
- **[Observed]** In the final data every DoS row has `ID = 0` (1 unique ID), every Gear row `ID = 1087` (0x43f), every RPM row `ID = 790` (0x316), while Fuzzy has 2,048 unique IDs and Normal 26. A depth-10 tree on `ID` alone scores **96.88%**; on D0-D7 alone 99.15%; on `Timestamp` alone 85.78%.
- **Effect:** the "100%" results for DoS, Gear and RPM are by construction (a constant-ID rule). The only non-trivial pair is Fuzzy vs Normal, which is where all errors in the stored reports sit (Fuzzy recall: Logistic Regression 94.89%, Naive Bayes 97.08%, Decision Tree 99.71%). The Timestamp finding (B1) is secondary to this.

### N7. Unquoted regex escape in cell 5 (Low)
- **[Observed]** `sep='\s+'` (not a raw string) raises `SyntaxWarning: invalid escape sequence '\s'` on Python 3.12; this becomes an error in a future Python.

### N8. Cleaning notebook has no saved outputs, so none of the above is visible (Low)
- **[From saved output]** all cells have `execution_count = None` and no outputs. The row losses (N2), the `DLC:` text (N1) and the `KeyError` (B6) cannot be seen in the repo.

### N9. Stored-output order and missing counts (Low)
- **[From saved output]** `more models` cell 10 has execution count 11 while cells 12, 14, 16 have 7, 8, 9: cells were run out of order; cell 8 has count 5 (4 missing); `Cars Attack` cell 3 has outputs but no count. My top-to-bottom re-run reproduced all stored accuracies and per-class recalls exactly, so no stored number turned out to be stale.

### N10. `warnings.filterwarnings('ignore')` hides real warnings (Low)
- **[From code, Observed]** In `more models` cell 8 it hides the scikit-learn `n_jobs` deprecation warning (B7). I did not look for other suppressed warnings.

### N11. README describes the Fuzzy dataset as "fuzzy logic attack data" (Low)
- **[From code / Observed]** README line "Fuzzy Dataset: Fuzzy logic attack data". The data shows random IDs (2,048 distinct) and payloads, i.e. a fuzzing (random-injection) attack, not fuzzy logic. Also the README says the Gear data is "Gear-related data" and RPM "Engine RPM-based attack data"; these are spoofing attacks.

### Checked and fine
- **Scaler leakage:** `StandardScaler` is fit on `X_train` only and applied to `X_test` [From code], used only for SVM, LR, KNN, MLP.
- **Metrics on the right data:** all test metrics use `X_test`/`y_test` of the 80/20 split; the confusion matrices use test predictions [From code].
- **Label mapping:** `Label_Encoded` in the CSV matches `LabelEncoder` classes (DoS 0, Fuzzy 1, Gear 2, Normal 3, RPM 4) [Observed].
- **Hex parsing of IDs and data bytes** (`int(x, 16)` after stripping `.0`) is correct for the 8-byte rows that survive; the `.0` handling works [Observed in final file: ID 704.0 = 0x2c0].
- **Seeds:** stored results reproduce.

---

## 5. Claims in BUG_REPORT.md that were wrong or overstated

1. **B1 mechanism and severity.** "A tree can memorise this timestamp window = DoS with Timestamp alone" and "near 100%" is not what the data shows: 85.78% on the 5-class file, and equal to the majority rate inside a single capture. Removing Timestamp leaves 99.95%. Critical overstates it; the bigger leak is `ID` (N6).
2. **B1 contiguous label blocks.** At message level labels are interleaved (median `T` run = 1 message); only the 300 bursts per capture are contiguous in time.
3. **B1 planned time split** would produce a nearly attack-free test set (N5).
4. **B2 "every candidate scores about 1.0000"**: 5 of 12 are below 0.9999 (as low as 0.862).
5. **B2 severity.** The overlap is real, but it did not influence the result, because the chosen parameters tie with another candidate at 1.0000.
6. **B4 second bullet** ("first raw row shorter than 12 fields skips all later rows") did not occur: all first rows have 12 fields. The real loss (30.4% / 46.4%) has a different trigger and is larger.
7. **B5 "Normal shrinks because normal_run lines are misparsed by DLC"**: the cause is the literal `DLC:` in the DLC column of every `normal_run_data.txt` row; DLC-8 lines are affected too.
8. **B6 versions.** BUG_REPORT tested 3.1.2 and 2.3.3 only; I confirmed 3.0.1, the installed version.
9. **B7 severity.** On the installed 1.8.0 (and 1.9.0) the code runs; the crash exists only on 1.10+.
10. **B11 "pytest is installed but there are no tests"**: pytest is never invoked by the workflow.
11. **B3 reasoning.** Class balance is partly an accident of N2 (smallest class = the one that lost most rows), not only a design decision.
12. Everything else in Part B that I could test (B3 numbers, B2 count of 76,845, 81% attack share, 8 vs 6 models, `3.1` matrix, LICENSE deletion) reproduced exactly.

---

## 6. Could not verify

- **CI run history (B11):** `gh` is not installed and no GitHub token was used. Needed: `gh run list` output or the Actions page.
- **CV text (B8):** the CV is not in the repo; I only checked the quotes in BUG_REPORT against the notebooks.
- **Which environment produced your stored CSVs:** my pandas 3.0.1 run reproduced `master_dataset_final.csv` and `final_clean_numeric_dataset.csv` byte for byte, and pandas 2.3.3 drops the same Fuzzy rows, but cell 12 cannot run on 3.0.1, so your `balanced_training_data_final.csv` came from some other pandas (<3). Needed: the environment or a log of that run.
- **ROAD-paper and HCRL page claims** quoted in BUG_REPORT B1 (capture conditions, 3-5 s bursts): not checked against the sources. The 300 bursts per capture I counted are consistent with the HCRL description.
- **XGBoost, Random Forest, SVC, MLP, KNN on scikit-learn 1.10 / pandas 3.1:** only the `LogisticRegression` and balancing cells were tested on the latest versions; I did not run the full model notebooks there.
- **Linux/macOS behaviour of the whole cleaning notebook:** only cell 7 was run on a case-sensitive folder (small sample).

---

## 7. Commands run

Project and git
- `git -C "Car Attack Detection" log -5 --format=...`, `status --short`, `status --short --ignored`, `ls-files`, `remote -v`, `show --stat bbb26e1`
- `Get-ChildItem`, `Get-Content`, `Get-FileHash` (MD5), `Select-String` for file listing, sizes, line counts and the grep checks (`joblib|pickle|.dump|.save(`, `Kaggle|LICENSE|3.8|...`, `GradientBoosting|SVM (Linear)`)
- `importlib.metadata` `Version` and `Requires-Python` for pandas, numpy, scikit-learn, xgboost
- `yaml.safe_load` of the workflow file; `gh --version` (not found)

Scratch copy and throwaway environments
- `robocopy` of the project (without `.git`, `.venv`, `car_attack_detection_env`) to the scratch folder, plus a second copy of the raw data and cleaning notebook
- `python -m venv` + `pip install pandas numpy scikit-learn pyyaml` (latest) and `pandas<3` (old)
- `fsutil file setCaseSensitiveInfo` on a scratch folder

Notebook runs (scratch copy, project `.venv`, `nbclient` run-all with `allow_errors=True`)
- `Cleaning the datasets.ipynb` (raw data copy), `Cars Attack detection Models.ipynb`, `more models for detection.ipynb`
- A small JSON script that dropped `image/png` and printed code cells and text outputs

Throwaway Python checks (scratch only)
- Raw file statistics: fields per row, DLC and flag counts, byte counts (CR/LF/NUL), `T`-run lengths, burst counts, timestamp overlap between captures, identical-line check on the shared tail
- `normal_run_data.txt` token and DLC counts; cell 5 parse on 20 sample lines
- Cell 7 executed unchanged on a case-sensitive sample folder
- pandas `read_csv` variants on the Fuzzy file (default, `on_bad_lines='skip'`, `low_memory=False`, `engine='python'`, `names=...`), bisection of the first lost line
- Master file class and DLC counts in chunks; dropped-row examples
- Stage counts and a pandas-3-compatible rebuild of cells 12-13, compared with your scrubbed file
- B1 trees (Timestamp only, no Timestamp, all features; random and time-ordered; per-capture raw check), B2 split overlap and GridSearch re-run, B3 class counts, N6 single-feature trees, payload-duplicate count
- Version tests of the balancing cell and `LogisticRegression(n_jobs=-1)` on pandas 2.3.3 / 3.0.1 / 3.1.2 and scikit-learn 1.8.0 / 1.9.0 / 1.10.0

---

## 8. Suggested fix order (list only; nothing was fixed)

1. Fix parsing first (N2, B4, N1, B5): read with `low_memory=False` or explicit `names`, parse by DLC, parse `normal_run_data.txt` by token labels, assert row counts and the five labels, write rejects to a file. Every later number depends on this.
2. Decide what "Normal" means (N1, N4): use `normal_run_data.txt` and/or `R` rows, and de-duplicate the shared tail across captures.
3. Replace the balancing cell (B6) and balance only the training set; keep the natural class ratio in validation and test (B3).
4. Remove `Timestamp` and absolute-ID shortcuts from the evaluation: add per-ID inter-arrival features, report an `ID`-only baseline next to every model (B1, N6).
5. Build a split that keeps whole bursts together and has attacks in every part (N5); keep a held-out capture or burst set (N4).
6. Re-do tuning on the training part only with the same effort for all models (B2).
7. Report macro F1, per-class recall, false-positive rate on Normal and a binary attack-vs-normal view; stop ranking ties by training time (B9).
8. Pin versions, remove `n_jobs` from `LogisticRegression`, quote the `r'\s+'` regex (B7, B10, N7).
9. Save model + encoder + feature list (B10); move cleaning into a tested `.py` script and make CI run it (B4, B11).
10. Repository hygiene: add or remove `LICENSE`, delete or correct `SETUP_COMPLETE.md`, fix the README claims and dataset citation, quote the CI matrix, update the actions (B8, B11, B12, N11).
