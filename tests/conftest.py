"""Synthetic raw files with the same layout as the HCRL Car-Hacking captures.

Each capture: continuous normal traffic (incl. DLC 2 and DLC 5 frames), N bursts of injected
frames separated by > 1 s, then a time jump into a tail that is identical in all four files.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pytest

ATTACK_IDS = {"DoS": 0x000, "Gear": 0x43F, "RPM": 0x316}
FILES = {"DoS": "DoS_dataset.csv", "Fuzzy": "Fuzzy_dataset.csv", "Gear": "gear_dataset.csv", "RPM": "RPM_dataset.csv"}
NORMAL_IDS = [(0x100, 8), (0x200, 8), (0x316, 8), (0x43F, 8), (0x2B0, 5), (0x5F0, 2)]
TAIL_START = 50_000.0


def _normal_frames(t0: float, t1: float, rng) -> list[tuple]:
    out = []
    for k, (cid, dlc) in enumerate(NORMAL_IDS):
        period = 0.01 if dlc == 8 else 0.05
        t = t0 + k * 0.0007
        while t < t1:
            out.append((round(t, 6), cid, dlc, list(rng.integers(0, 256, dlc)), "R"))
            t += period
    return out


def capture_lines(label: str, start: float, n_bursts: int, rng, tail_rng_seed: int = 7) -> list[str]:
    burst_len, burst_gap = 2.0, 1.5
    end = start + 0.5 + n_bursts * (burst_len + burst_gap)
    frames = _normal_frames(start, end, rng)
    for b in range(n_bursts):
        t = start + 0.5 + b * (burst_len + burst_gap)
        while t < start + 0.5 + b * (burst_len + burst_gap) + burst_len:
            cid = ATTACK_IDS.get(label, int(rng.integers(0, 0x800)))
            data = [0] * 8 if label == "DoS" else list(rng.integers(0, 256, 8))
            frames.append((round(t, 6), cid, 8, data, "T"))
            t += 0.005
    tail_rng = np.random.default_rng(tail_rng_seed)  # identical tail in every file
    frames += _normal_frames(TAIL_START, TAIL_START + 30.0, tail_rng)
    frames.sort(key=lambda f: f[0])
    return [
        f"{t:.6f},{cid:04x},{dlc}," + ",".join(f"{b:02x}" for b in data) + f",{flag}"
        for t, cid, dlc, data, flag in frames
    ]


def normal_run_lines(rng, start: float = 90_000.0) -> list[str]:
    lines = []
    for t, cid, dlc, data, _ in sorted(_normal_frames(start, start + 4.0, rng), key=lambda f: f[0]):
        lines.append(f"Timestamp: {t:.6f}        ID: {cid:04x}    000    DLC: {dlc}    " + " ".join(f"{b:02x}" for b in data))
    lines.append(f"Timestamp: {start + 4.1:.6f}")  # truncated last line, as in the real file
    return lines


def write_raw(folder: Path, n_bursts: int = 20, seed: int = 0) -> Path:
    rng = np.random.default_rng(seed)
    for i, (label, name) in enumerate(FILES.items()):
        lines = capture_lines(label, 1_000.0 + i * 1_000.0, n_bursts, rng)
        (folder / name).write_text("\n".join(lines) + "\n")
    (folder / "normal_run_data.txt").write_text("\n".join(normal_run_lines(rng)) + "\n")
    return folder


@pytest.fixture(scope="session")
def raw_template(tmp_path_factory) -> Path:
    """Synthetic raw files, generated once per test session (generation takes ~20 s)."""
    return write_raw(tmp_path_factory.mktemp("raw_template"))


@pytest.fixture
def raw_dir(raw_template: Path, tmp_path: Path) -> Path:
    """A private copy that a test may modify."""
    dst = tmp_path / "raw"
    shutil.copytree(raw_template, dst)
    return dst


@pytest.fixture(scope="session")
def dataset(raw_template: Path):
    """Read-only Dataset built once from the synthetic files."""
    from can_ids import data

    return data.build_dataset(raw_template)
