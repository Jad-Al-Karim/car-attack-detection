"""Regression tests for features (B1: no Timestamp; causal timing; N12: reset per segment)."""

from __future__ import annotations

import numpy as np

from can_ids import features
from can_ids.data import Frames


def _frames(ts, ids, seg=None):
    n = len(ts)
    return Frames(
        ts=np.asarray(ts, dtype=np.float64),
        can_id=np.asarray(ids, dtype=np.int32),
        dlc=np.full(n, 8, dtype=np.int8),
        data=np.zeros((n, 8), dtype=np.int16),
        label=np.zeros(n, dtype=np.int8),
        source=np.zeros(n, dtype=np.int8),
        segment=np.zeros(n, dtype=np.int32) if seg is None else np.asarray(seg, dtype=np.int32),
    )


def _naive(ts, ids):
    out = []
    for i in range(len(ts)):
        prev = [j for j in range(i) if ids[j] == ids[i]]
        dts = [ts[k] - ts[j] for j, k in zip(prev, prev[1:] + [i], strict=True)] if prev else []
        dt = dts[-1] if dts else -1.0
        mean10 = float(np.mean(dts[-10:])) if dts else -1.0
        same = sum(1 for j in prev + [i] if ts[j] > ts[i] - 0.1)
        allc = sum(1 for j in range(i + 1) if ts[j] > ts[i] - 0.1)
        out.append([dt, mean10, same, allc])
    return np.array(out)


def test_timestamp_is_not_a_feature():  # B1
    assert not {"ts", "timestamp", "Timestamp"} & set(features.FEATURES)
    assert len(features.FEATURES) == 14


def test_matches_brute_force():
    rng = np.random.default_rng(1)
    ts = 1_478_000_000 + np.cumsum(rng.uniform(0.0001, 0.03, 400))
    ids = rng.choice([0x10, 0x20, 0x316], 400)
    got = features.timing_features(_frames(ts, ids))
    np.testing.assert_allclose(got, _naive(ts, ids), rtol=1e-6, atol=1e-6)


def test_features_are_causal():
    rng = np.random.default_rng(2)
    ts = np.cumsum(rng.uniform(0.001, 0.02, 200))
    ids = rng.choice([1, 2, 3], 200)
    a = features.build_features(_frames(ts, ids))
    ids2, ts2 = ids.copy(), ts.copy()
    ids2[150:], ts2[150:] = 3, ts[150:] + 0.001  # change the future
    b = features.build_features(_frames(ts2, ids2))
    np.testing.assert_array_equal(a[:150], b[:150])


def test_timing_resets_at_segment_boundary():  # N12
    ts = [0.0, 0.01, 0.02, 9000.0, 9000.01]
    x = features.timing_features(_frames(ts, [5] * 5, seg=[0, 0, 0, 1, 1]))
    assert x[3, 0] == -1 and x[3, 2] == 1 and x[3, 3] == 1
    assert abs(x[4, 0] - 0.01) < 1e-9


def test_padding_reaches_the_matrix():
    fr = _frames([0.0, 0.1], [1, 2])
    fr.data[1, 2:] = -1
    X = features.build_features(fr)
    assert X.dtype == np.float32 and X.shape == (2, 14)
    assert np.all(X[1, 4:10] == -1)
