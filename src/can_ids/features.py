"""Model features (FIX_PLAN decision 3). `Timestamp` is never a feature (B1).

Payload: can_id (integer), dlc, d0..d7 (PAD_VALUE = -1 where the frame has fewer bytes).
Timing, causal (past frames only, in file order) and reset at every segment boundary (N12):
  dt_same_id         seconds since the previous frame with the same ID (-1 for the first one)
  dt_same_id_mean10  mean of the last <= 10 dt_same_id values of this ID (-1 for the first frame)
  n_same_id_100ms    frames with this ID in the last 100 ms, including this one
  n_all_100ms        all frames in the last 100 ms, including this one (bus load)
"""

from __future__ import annotations

import numpy as np

from .data import Frames

PAYLOAD = ["can_id", "dlc"] + [f"d{i}" for i in range(8)]
TIMING = ["dt_same_id", "dt_same_id_mean10", "n_same_id_100ms", "n_all_100ms"]
FEATURES = PAYLOAD + TIMING
WINDOW_S = 0.1
MEAN_N = 10
_ID_STRIDE = 1e5  # seconds; segments must be shorter than this


def _segment_timing(ts: np.ndarray, can_id: np.ndarray) -> np.ndarray:
    """Timing features for one segment whose frames are in time (file) order."""
    n = len(ts)
    out = np.empty((n, 4), dtype=np.float64)
    rel = ts - ts[0]
    if rel[-1] >= _ID_STRIDE - 1:
        raise ValueError("segment too long for the ID/time key")

    # bus load: frames in (t - W, t] up to and including this one
    pos = np.arange(n)
    out[:, 3] = pos - np.searchsorted(rel, rel - WINDOW_S, side="right") + 1

    # per-ID quantities: stable sort by ID keeps time order inside each ID
    order = np.argsort(can_id, kind="stable")
    cid_s, rel_s = can_id[order], rel[order]
    first = np.r_[True, cid_s[1:] != cid_s[:-1]]
    gstart = np.maximum.accumulate(np.where(first, np.arange(n), 0))
    gpos = np.arange(n) - gstart

    dt = np.r_[0.0, np.diff(rel_s)]
    dt[first] = 0.0
    key = cid_s * _ID_STRIDE + rel_s
    n_same = np.arange(n) - np.searchsorted(key, key - WINDOW_S, side="right") + 1

    cs = np.cumsum(dt)
    lo = np.maximum(np.arange(n) - MEAN_N, gstart - 1)
    window_sum = cs - np.where(lo >= 0, cs[np.maximum(lo, 0)], 0.0)
    cnt = np.minimum(gpos, MEAN_N)
    mean10 = np.where(gpos > 0, window_sum / np.maximum(cnt, 1), -1.0)
    dt[first] = -1.0

    res = np.column_stack([dt, mean10, n_same])
    out[order, 0:3] = res
    return out


def timing_features(fr: Frames) -> np.ndarray:
    out = np.empty((len(fr), 4), dtype=np.float64)
    if len(fr) == 0:
        return out
    seg = fr.segment
    bounds = np.flatnonzero(np.r_[True, seg[1:] != seg[:-1], True])
    for a, b in zip(bounds[:-1], bounds[1:], strict=True):
        out[a:b] = _segment_timing(fr.ts[a:b], fr.can_id[a:b])
    if len(np.unique(seg)) != len(bounds) - 1:
        raise ValueError("each segment must be one contiguous block of frames")
    return out


def build_features(fr: Frames) -> np.ndarray:
    """(n, len(FEATURES)) float32 matrix in FEATURES order."""
    payload = np.column_stack([fr.can_id, fr.dlc, fr.data]).astype(np.float32)
    return np.hstack([payload, timing_features(fr).astype(np.float32)])
