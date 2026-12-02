"""Aggregate per-person labels into class-level shares per time window.

Only counts are kept: no track ids, no identities, no frames.
"""

from __future__ import annotations

import csv
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from ..classifier import State

LABELS = (State.ATTENTIVE, State.HEAD_DOWN, State.DISTRACTED, State.UNKNOWN)
CSV_FIELDS = ("start", "end", "frames", "mean_persons", "attentive", "head_down", "distracted", "unknown")


@dataclass(frozen=True)
class FrameCounts:
    t: float
    persons: int
    counts: dict[State, int]


def frame_counts(t: float, labels: Sequence[State]) -> FrameCounts:
    c = Counter(labels)
    return FrameCounts(t=float(t), persons=len(labels), counts={s: c.get(s, 0) for s in LABELS})


@dataclass(frozen=True)
class WindowRow:
    start: float
    end: float
    frames: int
    mean_persons: float
    shares: dict[State, float]  # keys = LABELS


def aggregate_windows(frames: Sequence[FrameCounts], window: float) -> list[WindowRow]:
    """Windows [k*window, (k+1)*window) from t=0; empty windows are skipped.

    Shares = label count / persons, summed over the window's frames (all 0.0 if no persons).
    """
    if window <= 0:
        raise ValueError("window must be positive")
    buckets: dict[int, list[FrameCounts]] = {}
    for f in frames:
        buckets.setdefault(int(math.floor(f.t / window)), []).append(f)

    rows = []
    for k in sorted(buckets):
        group = buckets[k]
        persons = sum(f.persons for f in group)
        shares = {
            s: (sum(f.counts.get(s, 0) for f in group) / persons if persons else 0.0) for s in LABELS
        }
        rows.append(WindowRow(
            start=k * window,
            end=(k + 1) * window,
            frames=len(group),
            mean_persons=persons / len(group),
            shares=shares,
        ))
    return rows


def write_csv(rows: Sequence[WindowRow], path: str | Path) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(CSV_FIELDS)
        for r in rows:
            w.writerow([f"{r.start:g}", f"{r.end:g}", r.frames, f"{r.mean_persons:.3f}",
                        *(f"{r.shares[s]:.4f}" for s in LABELS)])


def read_csv(path: str | Path) -> list[WindowRow]:
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return [
            WindowRow(
                start=float(r["start"]),
                end=float(r["end"]),
                frames=int(r["frames"]),
                mean_persons=float(r["mean_persons"]),
                shares={s: float(r[s.value]) for s in LABELS},
            )
            for r in csv.DictReader(fh)
        ]


# ---------- per seat (per student; requires consent) ----------

SEAT_CSV_FIELDS = ("start", "end", "seat", "frames", "present",
                   "attentive", "head_down", "distracted", "unknown")


@dataclass(frozen=True)
class SeatWindowRow:
    start: float
    end: float
    seat: str
    frames: int  # processed frames in the window
    present: int  # frames in which someone was matched to this seat
    shares: dict[State, float]  # keys = LABELS, among the present frames (all 0.0 if never present)

    @property
    def absent_share(self) -> float:
        return 1.0 - self.present / self.frames if self.frames else 1.0


def aggregate_seat_windows(
    observations: Sequence[tuple[float, dict[str, State]]],
    seat_ids: Sequence[str],
    window: float,
) -> list[SeatWindowRow]:
    """observations: (t, {seat_id: label}) per processed frame; seats missing from the dict were
    unoccupied in that frame. One row per seat per non-empty window, ordered by window then seat."""
    if window <= 0:
        raise ValueError("window must be positive")
    buckets: dict[int, list[dict[str, State]]] = {}
    for t, labels in observations:
        buckets.setdefault(int(math.floor(t / window)), []).append(labels)

    rows = []
    for k in sorted(buckets):
        group = buckets[k]
        for seat in seat_ids:
            seen = [labels[seat] for labels in group if seat in labels]
            c = Counter(seen)
            rows.append(SeatWindowRow(
                start=k * window,
                end=(k + 1) * window,
                seat=seat,
                frames=len(group),
                present=len(seen),
                shares={s: (c.get(s, 0) / len(seen) if seen else 0.0) for s in LABELS},
            ))
    return rows


def write_seat_csv(rows: Sequence[SeatWindowRow], path: str | Path) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(SEAT_CSV_FIELDS)
        for r in rows:
            w.writerow([f"{r.start:g}", f"{r.end:g}", r.seat, r.frames, r.present,
                        *(f"{r.shares[s]:.4f}" for s in LABELS)])


def read_seat_csv(path: str | Path) -> list[SeatWindowRow]:
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return [
            SeatWindowRow(
                start=float(r["start"]),
                end=float(r["end"]),
                seat=r["seat"],
                frames=int(r["frames"]),
                present=int(r["present"]),
                shares={s: float(r[s.value]) for s in LABELS},
            )
            for r in csv.DictReader(fh)
        ]
