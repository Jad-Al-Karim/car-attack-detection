"""Constants shared by the pipeline: paths, seed, file names, classes and expected raw counts."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RAW_DIR = PROJECT_ROOT
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
REPORTS_DIR = PROJECT_ROOT / "reports"
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"

SEED = 42

# Attack captures: label -> exact file name (case matters on Linux/macOS, see B4).
CAPTURES: dict[str, str] = {
    "DoS": "DoS_dataset.csv",
    "Fuzzy": "Fuzzy_dataset.csv",
    "Gear": "gear_dataset.csv",
    "RPM": "RPM_dataset.csv",
}
NORMAL_RUN_FILE = "normal_run_data.txt"

# Fixed label order (alphabetical, same codes as the old LabelEncoder).
CLASSES: list[str] = ["DoS", "Fuzzy", "Gear", "Normal", "RPM"]
NORMAL = "Normal"

# Source codes stored per frame.
SOURCE_CODES: dict[str, int] = {"DoS": 0, "Fuzzy": 1, "Gear": 2, "RPM": 3, "tail": 4, "normal_run": 5}

PAD_VALUE = -1  # data byte absent because DLC < 8
SEGMENT_GAP_S = 1.0  # a time gap larger than this starts a new segment (N12)
BURST_GAP_S = 1.0  # T frames further apart than this belong to different bursts

# Real-data expectations: line, DLC and attack-frame counts measured on the HCRL files.
# Checked when the pipeline runs on the real files; a mismatch stops the run.
EXPECTED_REAL = {
    "lines": {
        "DoS": 3_665_771,
        "Gear": 4_443_142,
        "Fuzzy": 3_838_860,
        "RPM": 4_621_702,
        "normal_run": 988_872,
    },
    "dlc": {
        "DoS": {8: 3_634_583, 2: 31_188},
        "Gear": {8: 4_402_977, 2: 40_165},
        "Fuzzy": {8: 3_751_024, 5: 53_451, 6: 3, 2: 34_382},
        "RPM": {8: 4_580_226, 2: 41_476},
        "normal_run": {8: 928_136, 5: 50_606, 2: 10_129},
    },
    "attack_frames": {"DoS": 587_521, "Fuzzy": 491_847, "Gear": 597_252, "RPM": 654_897},
    "rejected": {"DoS": 0, "Gear": 0, "Fuzzy": 0, "RPM": 0, "normal_run": 1},
    "bursts_per_capture": 300,
    "shared_tail_frames": 891_068,
}
