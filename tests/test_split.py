"""Regression tests for the time-ordered burst split (B1, B3, N4, N5)."""

from __future__ import annotations

import numpy as np
import pytest

from can_ids import config, split

NORMAL = config.CLASSES.index("Normal")


@pytest.fixture(scope="module")
def ds_parts(dataset):
    return dataset, split.assign_parts(dataset.captures, dataset.bursts)


def test_cut_counts_for_real_burst_number():
    assert split.burst_cut_counts(300) == (210, 255)


def test_parts_are_time_ordered_with_guard(ds_parts):  # B1
    ds, part = ds_parts
    fr = ds.captures
    for label in config.CAPTURES:
        m = fr.source == config.SOURCE_CODES[label]
        ts_tr, ts_va, ts_te = (fr.ts[m & (part == p)] for p in (split.TRAIN, split.VAL, split.TEST))
        assert ts_tr.max() < ts_va.min() and ts_va.max() < ts_te.min()
        assert ts_va.min() - ts_tr.max() > config.BURST_GAP_S  # the whole inter-burst gap is dropped
        assert ts_te.min() - ts_va.max() > config.BURST_GAP_S


def test_no_burst_crosses_a_cut(ds_parts):
    ds, part = ds_parts
    fr = ds.captures
    for label, bursts in ds.bursts.items():
        m = fr.source == config.SOURCE_CODES[label]
        for s, e in bursts:
            parts_in_burst = np.unique(part[m & (fr.ts >= s) & (fr.ts <= e)])
            assert len(parts_in_burst) == 1 and parts_in_burst[0] != split.DROPPED


def test_every_class_in_every_part(ds_parts):  # N5: test part is not attack-free
    ds, part = ds_parts
    for p in (split.TRAIN, split.VAL, split.TEST):
        assert set(np.unique(ds.captures.label[part == p])) == set(range(len(config.CLASSES)))


def test_test_part_keeps_every_frame_of_its_window(ds_parts):  # B3: natural ratio, no balancing
    ds, part = ds_parts
    fr = ds.captures
    for label, bursts in ds.bursts.items():
        m = fr.source == config.SOURCE_CODES[label]
        _, n_tv = split.burst_cut_counts(len(bursts))
        window = m & (fr.ts >= bursts[n_tv, 0])
        assert np.all(part[window] == split.TEST)


def test_tail_split_once_with_guards(ds_parts):  # N4
    ds, part = ds_parts
    fr = ds.captures
    tail = fr.source == config.SOURCE_CODES["tail"]
    ts = {p: fr.ts[tail & (part == p)] for p in (split.TRAIN, split.VAL, split.TEST)}
    assert all(len(v) for v in ts.values())
    assert ts[split.VAL].min() - ts[split.TRAIN].max() >= split.TAIL_GUARD_S - 0.02
    assert ts[split.TEST].min() - ts[split.VAL].max() >= split.TAIL_GUARD_S - 0.02
    assert np.sum(fr.ts >= fr.ts[tail].min()) == tail.sum()  # only one copy exists


def test_summary_counts_add_up(ds_parts):
    ds, part = ds_parts
    s = split.split_summary(ds.captures, part)
    total = s["dropped_guard_frames"] + sum(s[n]["frames"] for n in ("train", "val", "test"))
    assert total == len(ds.captures)
