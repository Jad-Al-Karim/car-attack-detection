"""Time-ordered split by attack burst (FIX_PLAN decision 2; fixes B1 random split, N5, N4 leak).

Per attack capture, bursts are numbered in time order. With 300 bursts: 1-210 -> train,
211-255 -> validation, 256-300 -> test. Each cut lies in the gap between two bursts, and every
frame inside that gap is dropped (guard), so no burst and no neighbouring traffic crosses a cut.
Frames before the first burst go to train; frames after the last burst go to test.
The shared tail (kept once) is split 70/15/15 by time with a guard around each cut.
Validation and test keep the natural class ratio.
"""

from __future__ import annotations

import numpy as np

from . import config
from .data import Frames

TRAIN, VAL, TEST, DROPPED = 0, 1, 2, -1
PART_NAMES = {TRAIN: "train", VAL: "val", TEST: "test"}
FRACTIONS = (0.70, 0.15, 0.15)
TAIL_GUARD_S = 3.0  # same order as the ~3 s inter-burst gaps


def burst_cut_counts(n_bursts: int, fractions=FRACTIONS) -> tuple[int, int]:
    """Number of bursts in train, and in train+val. 300 -> (210, 255)."""
    n_train = int(round(fractions[0] * n_bursts))
    n_train_val = int(round((fractions[0] + fractions[1]) * n_bursts))
    if not 0 < n_train < n_train_val < n_bursts:
        raise ValueError(f"cannot split {n_bursts} bursts into three non-empty parts")
    return n_train, n_train_val


def split_capture(ts: np.ndarray, bursts: np.ndarray) -> np.ndarray:
    """Part per frame of one capture (without its shared tail), from its burst windows."""
    n_train, n_tv = burst_cut_counts(len(bursts))
    starts, ends = bursts[:, 0], bursts[:, 1]
    part = np.full(len(ts), DROPPED, dtype=np.int8)
    part[ts <= ends[n_train - 1]] = TRAIN
    part[(ts >= starts[n_train]) & (ts <= ends[n_tv - 1])] = VAL
    part[ts >= starts[n_tv]] = TEST
    return part


def split_tail(ts: np.ndarray, guard: float = TAIL_GUARD_S, fractions=FRACTIONS) -> np.ndarray:
    part = np.full(len(ts), DROPPED, dtype=np.int8)
    if len(ts) == 0:
        return part
    t0, t1 = ts.min(), ts.max()
    a = t0 + fractions[0] * (t1 - t0)
    b = t0 + (fractions[0] + fractions[1]) * (t1 - t0)
    h = guard / 2
    part[ts < a - h] = TRAIN
    part[(ts >= a + h) & (ts < b - h)] = VAL
    part[ts >= b + h] = TEST
    return part


def assign_parts(captures: Frames, bursts: dict[str, np.ndarray], tail_guard: float = TAIL_GUARD_S) -> np.ndarray:
    part = np.full(len(captures), DROPPED, dtype=np.int8)
    tail = captures.source == config.SOURCE_CODES["tail"]
    tail_start = captures.ts[tail].min() if tail.any() else np.inf
    for label, b in bursts.items():
        m = captures.source == config.SOURCE_CODES[label]
        part[m] = split_capture(captures.ts[m], b)
        # The real DoS capture runs straight into the tail (no time jump): guard before it too,
        # so test frames of the capture never sit next to train frames of the tail.
        part[m & (captures.ts >= tail_start - tail_guard)] = DROPPED
    part[tail] = split_tail(captures.ts[tail], tail_guard)
    return part


def split_summary(captures: Frames, part: np.ndarray) -> dict:
    out = {"dropped_guard_frames": int((part == DROPPED).sum())}
    for p, name in PART_NAMES.items():
        m = part == p
        counts = np.bincount(captures.label[m], minlength=len(config.CLASSES))
        out[name] = {
            "frames": int(m.sum()),
            "class_counts": {c: int(n) for c, n in zip(config.CLASSES, counts, strict=True)},
            "attack_share": float(1 - counts[config.CLASSES.index(config.NORMAL)] / max(m.sum(), 1)),
        }
    return out
