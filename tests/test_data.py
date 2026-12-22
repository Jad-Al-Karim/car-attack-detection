"""Regression tests for loading and cleaning (B4, B5, N1, N2, N3, N4, N12)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from can_ids import config, data

NORMAL = config.CLASSES.index("Normal")


def test_short_frame_parsed_and_flag_read_after_data():  # B5, N3
    ts, cid, dlc, payload, flag = data.parse_capture_line("1478199537.618156,05f0,2,01,00,R\n")
    assert (cid, dlc, payload, flag) == (0x5F0, 2, [1, 0], "R")


@pytest.mark.parametrize(
    "line, reason",
    [
        ("1.0,0316,8,00,00,00,00,00,00,00,00,X", "bad_flag"),
        ("1.0,0316,8,00,00,00,00,00,00,00,R", "field_count_mismatch"),
        ("1.0,0316,2,zz,00,R", "bad_data_byte"),
        ("1.0,0316,9,00,00,00,00,00,00,00,00,00,R", "bad_dlc"),
        ("1.0", "too_few_fields"),
    ],
)
def test_malformed_lines_give_a_reason(line, reason):
    with pytest.raises(ValueError, match=reason):
        data.parse_capture_line(line)


def test_normal_run_line_keeps_every_byte():  # N1: old parser lost byte 7 and put DLC in D0
    line = "Timestamp: 1479121434.850202        ID: 0350    000    DLC: 8    05 28 84 66 6d 00 00 a2"
    ts, cid, dlc, payload = data.parse_normal_run_line(line)
    assert (cid, dlc) == (0x350, 8)
    assert payload == [0x05, 0x28, 0x84, 0x66, 0x6D, 0x00, 0x00, 0xA2]


def test_every_line_kept_after_a_short_first_row(tmp_path):  # N2: chunk/short-row row loss
    long_rows = [f"{1 + i / 1000:.6f},0316,8,00,01,02,03,04,05,06,07,R" for i in range(1, 2000)]
    rows = ["1.000000,02b0,5,01,02,03,04,05,R"] + long_rows
    p = tmp_path / "x.csv"
    p.write_text("\n".join(rows) + "\n")
    fr, st = data.load_capture(p, "RPM")
    assert st.lines == st.kept == len(fr) == 2000 and st.rejected == 0
    assert fr.data[0].tolist() == [1, 2, 3, 4, 5, -1, -1, -1]  # padded with PAD_VALUE


def test_rejects_are_counted_not_lost(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("1.0,0316,8,00,00,00,00,00,00,00,00,R\ngarbage\n2.0,0316,2,00,01,T")  # no final newline
    fr, st = data.load_capture(p, "RPM")
    assert (st.lines, st.kept, st.rejected) == (3, 2, 1)
    assert st.rejects[0][:2] == (2, "too_few_fields")
    assert fr.label.tolist() == [NORMAL, config.CLASSES.index("RPM")]


def test_wrong_case_file_name_fails_on_every_os(raw_dir):  # B4
    (raw_dir / "gear_dataset.csv").rename(raw_dir / "Gear_dataset.csv")
    with pytest.raises(FileNotFoundError, match="case-sensitive"):
        data.build_dataset(raw_dir)


def test_missing_class_fails_loudly(raw_dir):  # B4: no more "DONE" with a class missing
    p = raw_dir / "Fuzzy_dataset.csv"
    p.write_text(p.read_text().replace(",T\n", ",R\n"))
    with pytest.raises(data.DataIntegrityError, match="Fuzzy"):
        data.build_dataset(raw_dir)


def test_build_dataset_structure(dataset):  # N4, N12, B5
    ds = dataset
    fr = ds.captures
    assert set(np.unique(fr.label)) == set(range(len(config.CLASSES)))
    # shared tail kept exactly once
    tail = fr.source == config.SOURCE_CODES["tail"]
    assert ds.tail_frames > 0 and tail.sum() == ds.tail_frames
    assert fr.ts[tail].min() >= 50_000.0 and np.all(fr.label[tail] == NORMAL)
    assert np.sum(fr.ts >= 50_000.0) == ds.tail_frames
    # short frames survive with padding
    assert set(np.unique(fr.dlc)) == {2, 5, 8}
    assert np.all(fr.data[fr.dlc == 2][:, 2:] == config.PAD_VALUE)
    # every capture: 20 bursts; segments break at the time jump into the tail
    assert all(len(b) == 20 for b in ds.bursts.values())
    dos = fr.source == config.SOURCE_CODES["DoS"]
    assert len(np.unique(fr.segment[dos])) == 1
    assert not set(fr.segment[tail]) & set(fr.segment[dos])
    # normal_run: first line kept (no skiprows), truncated last line rejected
    st = ds.stats["normal_run"]
    assert st.rejected == 1 and st.kept == st.lines - 1
    assert len(ds.normal_run) == st.kept and np.all(ds.normal_run.label == NORMAL)


def test_prepare_writes_cache_rejects_and_summary(raw_template, tmp_path):
    out, rep = tmp_path / "proc", tmp_path / "rep"
    ds = data.prepare(raw_template, out, rep, strict=False)
    loaded = data.Frames.load(out / "captures.npz")
    assert len(loaded) == len(ds.captures) and np.array_equal(loaded.data, ds.captures.data)
    rejects = (out / "rejects.csv").read_text().splitlines()
    assert rejects[0] == "file,line_no,reason,raw_line" and len(rejects) == 2
    summary = json.loads((rep / "data_summary.json").read_text())
    assert summary["shared_tail_frames"] == ds.tail_frames


def test_strict_mode_rejects_synthetic_counts(dataset):
    with pytest.raises(data.DataIntegrityError, match="real-data checks failed"):
        data.check_real_expectations(dataset)


@pytest.mark.data
def test_real_data_matches_verification_report():
    if not (config.DEFAULT_RAW_DIR / "DoS_dataset.csv").exists():
        pytest.skip("raw data not present")
    ds = data.build_dataset(Path(config.DEFAULT_RAW_DIR))
    data.check_real_expectations(ds)  # line counts, DLC distribution, T counts, 300 bursts, tail
