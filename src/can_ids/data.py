"""Load the raw HCRL Car-Hacking files into typed arrays, failing loudly on any loss.

Fixes B4 (silent file/row loss), B5 (DLC < 8 frames dropped), N1 (normal_run misparsed),
N2 (pandas chunk parser dropped 30-46% of rows), N3 (short rows mislabelled), N4 (shared tail),
N7 (regex escape) and N12 (time jump before the shared tail).

Raw capture line:   <timestamp>,<id hex>,<dlc>,<dlc data bytes hex...>,<R|T>
normal_run line:    Timestamp: <ts>  ID: <id hex>  000  DLC: <dlc>  <dlc data bytes hex...>
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import config

FIELDS = ("ts", "can_id", "dlc", "data", "label", "source", "segment")


class DataIntegrityError(RuntimeError):
    """Raised when the data does not match what the pipeline requires."""


@dataclass
class Frames:
    """Column arrays for CAN frames. `data` is (n, 8) with PAD_VALUE for absent bytes."""

    ts: np.ndarray  # float64 seconds
    can_id: np.ndarray  # int32
    dlc: np.ndarray  # int8
    data: np.ndarray  # int16, shape (n, 8)
    label: np.ndarray  # int8, index into config.CLASSES
    source: np.ndarray  # int8, config.SOURCE_CODES
    segment: np.ndarray = field(default=None)  # int32, contiguous stream piece (set by assign_segments)

    def __len__(self) -> int:
        return len(self.ts)

    def take(self, idx) -> Frames:
        return Frames(**{f: getattr(self, f)[idx] for f in FIELDS})

    @staticmethod
    def concat(parts: list[Frames]) -> Frames:
        return Frames(**{f: np.concatenate([getattr(p, f) for p in parts]) for f in FIELDS})

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez(path, **{f: getattr(self, f) for f in FIELDS})

    @staticmethod
    def load(path: Path) -> Frames:
        with np.load(path) as z:
            return Frames(**{f: z[f] for f in FIELDS})


@dataclass
class FileStats:
    name: str
    lines: int = 0
    kept: int = 0
    rejected: int = 0
    dlc: Counter = field(default_factory=Counter)
    flags: Counter = field(default_factory=Counter)
    rejects: list = field(default_factory=list)  # (line_no, reason, raw_line)

    def summary(self) -> dict:
        return {
            "lines": self.lines,
            "kept": self.kept,
            "rejected": self.rejected,
            "dlc": {int(k): v for k, v in sorted(self.dlc.items())},
            "flags": dict(self.flags),
        }


# ----------------------------------------------------------------------------- parsing


def _hex_bytes(tokens: list[str]) -> list[int]:
    out = [int(t, 16) for t in tokens]
    if any(b < 0 or b > 255 for b in out):
        raise ValueError("byte_out_of_range")
    return out


def parse_capture_line(line: str) -> tuple[float, int, int, list[int], str]:
    """Parse one attack-capture line. Raises ValueError(reason) on any malformed line."""
    p = line.rstrip("\r\n").split(",")
    if len(p) < 4:
        raise ValueError("too_few_fields")
    try:
        ts = float(p[0])
        can_id = int(p[1], 16)
        dlc = int(p[2])
    except ValueError:
        raise ValueError("unparsable_header") from None
    if not 0 <= dlc <= 8:
        raise ValueError("bad_dlc")
    if len(p) != 4 + dlc:
        raise ValueError("field_count_mismatch")
    try:
        data = _hex_bytes(p[3 : 3 + dlc])
    except ValueError:
        raise ValueError("bad_data_byte") from None
    flag = p[3 + dlc]  # the flag sits right after the DLC data bytes (N3)
    if flag not in ("R", "T"):
        raise ValueError("bad_flag")
    return ts, can_id, dlc, data, flag


def parse_normal_run_line(line: str) -> tuple[float, int, int, list[int]]:
    """Parse one normal_run_data.txt line by its token labels (N1)."""
    t = line.split()
    if len(t) < 7 or t[0] != "Timestamp:" or t[2] != "ID:" or t[5] != "DLC:":
        raise ValueError("bad_layout")
    try:
        ts = float(t[1])
        can_id = int(t[3], 16)
        dlc = int(t[6])
    except ValueError:
        raise ValueError("unparsable_header") from None
    if not 0 <= dlc <= 8:
        raise ValueError("bad_dlc")
    if len(t) != 7 + dlc:
        raise ValueError("field_count_mismatch")
    try:
        data = _hex_bytes(t[7 : 7 + dlc])
    except ValueError:
        raise ValueError("bad_data_byte") from None
    return ts, can_id, dlc, data


def count_lines(path: Path) -> int:
    """Count lines from the raw bytes, independently of the parser."""
    n, last = 0, b"\n"
    with open(path, "rb") as fh:
        while chunk := fh.read(1 << 24):
            n += chunk.count(b"\n")
            last = chunk[-1:]
    return n + (1 if last != b"\n" else 0)


def resolve_exact(raw_dir: Path, name: str) -> Path:
    """Return raw_dir/name, requiring an exact, case-sensitive match on every OS (B4)."""
    raw_dir = Path(raw_dir)
    if not raw_dir.is_dir():
        raise FileNotFoundError(f"raw data folder not found: {raw_dir}")
    if name not in os.listdir(raw_dir):
        raise FileNotFoundError(f"{name} not found in {raw_dir} (file names are case-sensitive)")
    return raw_dir / name


def _to_frames(ts, ids, dlcs, flat, labels, source_code) -> Frames:
    n = len(ts)
    return Frames(
        ts=np.asarray(ts, dtype=np.float64),
        can_id=np.asarray(ids, dtype=np.int32),
        dlc=np.asarray(dlcs, dtype=np.int8),
        data=np.asarray(flat, dtype=np.int16).reshape(n, 8),
        label=np.asarray(labels, dtype=np.int8),
        source=np.full(n, source_code, dtype=np.int8),
        segment=np.zeros(n, dtype=np.int32),
    )


def _check_counts(stats: FileStats) -> None:
    if stats.kept + stats.rejected != stats.lines:
        raise DataIntegrityError(
            f"{stats.name}: kept {stats.kept} + rejected {stats.rejected} != {stats.lines} lines"
        )


def load_capture(path: Path, attack_label: str) -> tuple[Frames, FileStats]:
    """Load one attack capture. Flag R -> Normal, T -> attack_label."""
    attack_code = config.CLASSES.index(attack_label)
    normal_code = config.CLASSES.index(config.NORMAL)
    stats = FileStats(Path(path).name, lines=count_lines(path))
    ts, ids, dlcs, flat, labels = [], [], [], [], []
    pad = [config.PAD_VALUE] * 8
    with open(path, encoding="ascii", newline="") as fh:
        for line_no, line in enumerate(fh, start=1):
            try:
                t, i, d, data, flag = parse_capture_line(line)
            except ValueError as e:
                stats.rejected += 1
                stats.rejects.append((line_no, str(e), line.rstrip("\r\n")))
                continue
            ts.append(t)
            ids.append(i)
            dlcs.append(d)
            flat.extend(data)
            flat.extend(pad[: 8 - d])
            labels.append(attack_code if flag == "T" else normal_code)
            stats.kept += 1
            stats.dlc[d] += 1
            stats.flags[flag] += 1
    _check_counts(stats)
    return _to_frames(ts, ids, dlcs, flat, labels, config.SOURCE_CODES[attack_label]), stats


def load_normal_run(path: Path) -> tuple[Frames, FileStats]:
    normal_code = config.CLASSES.index(config.NORMAL)
    stats = FileStats(Path(path).name, lines=count_lines(path))
    ts, ids, dlcs, flat = [], [], [], []
    pad = [config.PAD_VALUE] * 8
    with open(path, encoding="ascii", newline="") as fh:
        for line_no, line in enumerate(fh, start=1):  # no skiprows: the file has no header (N1)
            try:
                t, i, d, data = parse_normal_run_line(line)
            except ValueError as e:
                stats.rejected += 1
                stats.rejects.append((line_no, str(e), line.rstrip("\r\n")))
                continue
            ts.append(t)
            ids.append(i)
            dlcs.append(d)
            flat.extend(data)
            flat.extend(pad[: 8 - d])
            stats.kept += 1
            stats.dlc[d] += 1
    _check_counts(stats)
    labels = [normal_code] * len(ts)
    return _to_frames(ts, ids, dlcs, flat, labels, config.SOURCE_CODES["normal_run"]), stats


# ----------------------------------------------------------------------------- structure


def common_suffix_length(parts: list[Frames]) -> int:
    """Number of trailing frames that are identical (all fields) in every part (N4)."""
    n = min(len(p) for p in parts)
    if n == 0:
        return 0
    ref = parts[0]
    same = np.ones(n, dtype=bool)
    for other in parts[1:]:
        for f in ("ts", "can_id", "dlc", "label"):
            same &= getattr(ref, f)[-n:][::-1] == getattr(other, f)[-n:][::-1]
        same &= (ref.data[-n:][::-1] == other.data[-n:][::-1]).all(axis=1)
    return int(n if same.all() else np.argmin(same))


def assign_segments(fr: Frames, gap: float = config.SEGMENT_GAP_S, start_id: int = 0) -> int:
    """Set fr.segment in place: a new segment starts at every time gap > `gap`. Returns next id."""
    if len(fr) == 0:
        return start_id
    if np.any(np.diff(fr.ts) < 0):
        raise DataIntegrityError("timestamps must be non-decreasing within a file")
    breaks = np.r_[0, (np.diff(fr.ts) > gap).astype(np.int32)]
    fr.segment = (start_id + np.cumsum(breaks)).astype(np.int32)
    return int(fr.segment[-1]) + 1


def find_bursts(attack_ts: np.ndarray, gap: float = config.BURST_GAP_S) -> np.ndarray:
    """(n_bursts, 2) array of [start, end] times of attack frames separated by more than `gap`."""
    if len(attack_ts) == 0:
        return np.empty((0, 2))
    cut = np.where(np.diff(attack_ts) > gap)[0]
    starts = np.r_[attack_ts[0], attack_ts[cut + 1]]
    ends = np.r_[attack_ts[cut], attack_ts[-1]]
    return np.column_stack([starts, ends])


@dataclass
class Dataset:
    captures: Frames  # the four attack captures, shared tail kept once (source "tail")
    normal_run: Frames  # held-out false-alarm test only
    stats: dict[str, FileStats]
    tail_frames: int
    bursts: dict[str, np.ndarray]  # per capture label

    def summary(self) -> dict:
        lab = Counter(config.CLASSES[i] for i in self.captures.label.tolist())
        return {
            "files": {k: s.summary() for k, s in self.stats.items()},
            "shared_tail_frames": self.tail_frames,
            "shared_tail_copies_removed": 3 * self.tail_frames if self.tail_frames else 0,
            "class_counts_after_dedup": {c: lab.get(c, 0) for c in config.CLASSES},
            "bursts_per_capture": {k: int(len(v)) for k, v in self.bursts.items()},
            "segments": int(len(np.unique(self.captures.segment))),
            "normal_run_frames": int(len(self.normal_run)),
        }


def build_dataset(raw_dir: Path = config.DEFAULT_RAW_DIR) -> Dataset:
    raw_dir = Path(raw_dir)
    paths = {lab: resolve_exact(raw_dir, name) for lab, name in config.CAPTURES.items()}
    nr_path = resolve_exact(raw_dir, config.NORMAL_RUN_FILE)

    parts, stats = {}, {}
    for lab, path in paths.items():
        parts[lab], stats[lab] = load_capture(path, lab)
        print(f"{path.name}: {stats[lab].kept:,} kept, {stats[lab].rejected:,} rejected", flush=True)
    normal_run, stats["normal_run"] = load_normal_run(nr_path)
    print(f"{nr_path.name}: {stats['normal_run'].kept:,} kept, {stats['normal_run'].rejected:,} rejected")

    # Shared tail (N4): keep the copy in the first capture, drop it from the others.
    labels = list(parts)
    k = common_suffix_length([parts[lab] for lab in labels])
    if k:
        tail = parts[labels[0]].take(slice(len(parts[labels[0]]) - k, None))
        if np.any(tail.label != config.CLASSES.index(config.NORMAL)):
            raise DataIntegrityError("shared tail contains attack frames")
        parts[labels[0]].source[-k:] = config.SOURCE_CODES["tail"]
        for lab in labels[1:]:
            parts[lab] = parts[lab].take(slice(0, len(parts[lab]) - k))

    # Segments per original file stream (N12); the kept tail stays with its own stream.
    next_id = 0
    for lab in labels:
        next_id = assign_segments(parts[lab], start_id=next_id)
    assign_segments(normal_run, start_id=next_id)

    normal_code = config.CLASSES.index(config.NORMAL)
    bursts = {lab: find_bursts(parts[lab].ts[parts[lab].label != normal_code]) for lab in labels}
    captures = Frames.concat([parts[lab] for lab in labels])

    missing = set(config.CLASSES) - {config.CLASSES[i] for i in np.unique(captures.label)}
    if missing:
        raise DataIntegrityError(f"classes missing after loading: {sorted(missing)}")
    return Dataset(captures, normal_run, stats, k, bursts)


def check_real_expectations(ds: Dataset, expected: dict = config.EXPECTED_REAL) -> None:
    """Compare against the counts measured in VERIFICATION_REPORT.md. Raises on any mismatch."""
    errors = []
    for name, st in ds.stats.items():
        if st.lines != expected["lines"][name]:
            errors.append(f"{name}: {st.lines} lines, expected {expected['lines'][name]}")
        if dict(st.dlc) != expected["dlc"][name]:
            errors.append(f"{name}: DLC {dict(st.dlc)}, expected {expected['dlc'][name]}")
        if st.rejected != expected["rejected"][name]:
            errors.append(f"{name}: {st.rejected} rejected, expected {expected['rejected'][name]}")
    for lab, n in expected["attack_frames"].items():
        if ds.stats[lab].flags["T"] != n:
            errors.append(f"{lab}: {ds.stats[lab].flags['T']} T frames, expected {n}")
        if len(ds.bursts[lab]) != expected["bursts_per_capture"]:
            errors.append(f"{lab}: {len(ds.bursts[lab])} bursts, expected {expected['bursts_per_capture']}")
    if ds.tail_frames != expected["shared_tail_frames"]:
        errors.append(f"shared tail {ds.tail_frames}, expected {expected['shared_tail_frames']}")
    if errors:
        raise DataIntegrityError("real-data checks failed:\n  " + "\n  ".join(errors))


def write_rejects(ds: Dataset, path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "line_no", "reason", "raw_line"])
        for st in ds.stats.values():
            for line_no, reason, raw in st.rejects:
                w.writerow([st.name, line_no, reason, raw])
                n += 1
    return n


def prepare(raw_dir: Path, out_dir: Path, reports_dir: Path, strict: bool = True) -> Dataset:
    ds = build_dataset(raw_dir)
    if strict:
        check_real_expectations(ds)
    ds.captures.save(out_dir / "captures.npz")
    ds.normal_run.save(out_dir / "normal_run.npz")
    write_rejects(ds, out_dir / "rejects.csv")
    np.savez(out_dir / "bursts.npz", **ds.bursts)
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "data_summary.json").write_text(json.dumps(ds.summary(), indent=2))
    return ds


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Parse the raw HCRL files and cache them as .npz.")
    ap.add_argument("--raw-dir", type=Path, default=config.DEFAULT_RAW_DIR)
    ap.add_argument("--out-dir", type=Path, default=config.PROCESSED_DIR)
    ap.add_argument("--reports-dir", type=Path, default=config.REPORTS_DIR)
    ap.add_argument("--no-strict", action="store_true", help="skip the real-data count checks")
    a = ap.parse_args(argv)
    ds = prepare(a.raw_dir, a.out_dir, a.reports_dir, strict=not a.no_strict)
    print(json.dumps(ds.summary()["class_counts_after_dedup"]))


if __name__ == "__main__":
    main()
