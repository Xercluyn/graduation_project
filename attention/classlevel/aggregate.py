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
from .behaviour import Facing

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


# ---------- per seat behaviour / participation (requires consent) ----------

BEHAVIOUR_FIELDS = ("start", "end", "seat", "frames", "present", "judged", "participation",
                    "facing_front_share", "facing_laptop_share", "standing_share", "turned_share",
                    "mean_head_height", "activity")


@dataclass(frozen=True)
class SeatBehaviourObs:
    """Behaviour of the person matched to one seat in one processed frame."""
    facing: Facing
    standing: bool | None  # None = unknown (no seat reference)
    turned_back: bool
    head_height: float | None
    activity: float | None  # movement since the previous processed frame, None if not comparable


@dataclass(frozen=True)
class BehaviourWindowRow:
    start: float
    end: float
    seat: str
    frames: int  # processed frames in the window
    present: int  # frames in which someone was matched to this seat
    judged: int  # present frames with a known facing AND a known activity
    participation: float | None  # among judged frames: facing front/laptop and activity <= max
    facing_front_share: float  # among present frames
    facing_laptop_share: float  # among present frames
    standing_share: float  # among present frames with a known standing value
    turned_share: float  # among present frames
    mean_head_height: float | None
    activity: float | None


def _mean(values) -> float | None:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


def is_judged(o: SeatBehaviourObs) -> bool:
    return o.facing != Facing.UNKNOWN and o.activity is not None


def participates(o: SeatBehaviourObs, max_activity: float) -> bool:
    """Low movement AND facing either the own laptop or the front/teacher."""
    return (is_judged(o) and o.facing in (Facing.FRONT, Facing.LAPTOP)
            and o.activity <= max_activity)


def aggregate_behaviour_windows(
    observations: Sequence[tuple[float, dict[str, SeatBehaviourObs]]],
    seat_ids: Sequence[str],
    window: float,
    max_activity: float = 0.3,
) -> list[BehaviourWindowRow]:
    """observations: (t, {seat_id: SeatBehaviourObs}) per processed frame, in time order; seats
    missing from the dict were unoccupied. One row per seat per non-empty window."""
    if window <= 0:
        raise ValueError("window must be positive")
    buckets: dict[int, list[dict[str, SeatBehaviourObs]]] = {}
    for t, obs in sorted(observations, key=lambda o: o[0]):
        buckets.setdefault(int(math.floor(t / window)), []).append(obs)

    rows = []
    for k in sorted(buckets):
        group = buckets[k]
        for seat in seat_ids:
            seen = [obs[seat] for obs in group if seat in obs]
            n = len(seen)
            judged = [o for o in seen if is_judged(o)]
            standing = [o.standing for o in seen if o.standing is not None]
            rows.append(BehaviourWindowRow(
                start=k * window,
                end=(k + 1) * window,
                seat=seat,
                frames=len(group),
                present=n,
                judged=len(judged),
                participation=(sum(participates(o, max_activity) for o in judged) / len(judged)
                               if judged else None),
                facing_front_share=sum(o.facing == Facing.FRONT for o in seen) / n if n else 0.0,
                facing_laptop_share=sum(o.facing == Facing.LAPTOP for o in seen) / n if n else 0.0,
                standing_share=sum(standing) / len(standing) if standing else 0.0,
                turned_share=sum(o.turned_back for o in seen) / n if n else 0.0,
                mean_head_height=_mean(o.head_height for o in seen),
                activity=_mean(o.activity for o in seen),
            ))
    return rows


def _fmt(v: float | None) -> str:
    return "" if v is None else f"{v:.4f}"


def _opt(s: str) -> float | None:
    return float(s) if s not in ("", None) else None


def write_behaviour_csv(rows: Sequence[BehaviourWindowRow], path: str | Path) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(BEHAVIOUR_FIELDS)
        for r in rows:
            w.writerow([f"{r.start:g}", f"{r.end:g}", r.seat, r.frames, r.present, r.judged,
                        _fmt(r.participation), f"{r.facing_front_share:.4f}",
                        f"{r.facing_laptop_share:.4f}", f"{r.standing_share:.4f}",
                        f"{r.turned_share:.4f}", _fmt(r.mean_head_height), _fmt(r.activity)])


def read_behaviour_csv(path: str | Path) -> list[BehaviourWindowRow]:
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return [
            BehaviourWindowRow(
                start=float(r["start"]),
                end=float(r["end"]),
                seat=r["seat"],
                frames=int(r["frames"]),
                present=int(r["present"]),
                judged=int(r["judged"]),
                participation=_opt(r["participation"]),
                facing_front_share=float(r["facing_front_share"]),
                facing_laptop_share=float(r["facing_laptop_share"]),
                standing_share=float(r["standing_share"]),
                turned_share=float(r["turned_share"]),
                mean_head_height=_opt(r["mean_head_height"]),
                activity=_opt(r["activity"]),
            )
            for r in csv.DictReader(fh)
        ]
