"""Aggregate per-person labels into class-level shares per time window.

Only counts are kept: no track ids, no identities, no frames.

Sub-labels (2026-12-09): `writing` and `resting` are subsets of `head_down`; `laptop_active` and
`laptop_passive` are subsets of `unknown` (see `episodes.py`). Their shares are extra columns; CSVs
written before they existed still read (the sub-label shares are then None = not measured).

Behaviour flags (2026-12-21): the class CSV also has the share of persons per window with
`peer` (interacting with a neighbour = participation), `chin_on_hand` (thinking = engaged),
`out_of_seat` (standing / walking = neutral, its own category) and `leaning_back` (attentive unless
other disengagement signs show). They are not attention labels (a person can be ATTENTIVE and
leaning back); older CSVs read with None for them. The per-seat behaviour CSV gets the matching
peer / chin / out_of_seat / leaning_back shares.
"""

from __future__ import annotations

import csv
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from ..classifier import State
from .behaviour import Facing
from .episodes import LAPTOP_PASSIVE, RESTING, SUBS, WRITING

LABELS = (State.ATTENTIVE, State.HEAD_DOWN, State.DISTRACTED, State.UNKNOWN)
CSV_FIELDS = ("start", "end", "frames", "mean_persons", "attentive", "head_down", "distracted", "unknown",
              *SUBS, "peer", "chin_on_hand", "out_of_seat", "leaning_back")
FLAGS = ("peer", "chin_on_hand", "out_of_seat", "leaning_back")


def group_of(seat_id: str) -> str:
    """Group (table) of a seat: its leading letters, 'A12' -> 'A' (same rule as compare.table_of)."""
    m = re.match(r"[A-Za-z]+", seat_id.strip())
    return m.group(0).upper() if m else ""


def _split(value) -> tuple[State, str]:
    """A seat observation is a State or a (State, sub-label) pair."""
    if isinstance(value, tuple):
        return value[0], value[1] or ""
    return value, ""


def _read_subs(r: dict) -> dict[str, float | None]:
    return {k: (float(r[k]) if r.get(k) not in (None, "") else None) for k in SUBS}


def _read_flags(r: dict) -> dict[str, float | None]:
    return {k: (float(r[k]) if r.get(k) not in (None, "") else None) for k in FLAGS}


def _fmt_sub(v: float | None) -> str:
    return "" if v is None else f"{v:.4f}"


@dataclass(frozen=True)
class FrameCounts:
    t: float
    persons: int
    counts: dict[State, int]
    subs: dict[str, int] = field(default_factory=dict)  # keys = SUBS
    flags: dict[str, int] = field(default_factory=dict)  # keys = FLAGS: persons with the flag


def frame_counts(t: float, labels: Sequence[State], subs: Sequence[str] | None = None,
                 flags: Sequence | None = None) -> FrameCounts:
    """`flags`: per person, a collection of the FLAGS names that are on (set, list, or a dict
    name -> truthy value)."""
    c = Counter(labels)
    sc = Counter(subs or [])
    fc: Counter = Counter()
    for pf in flags or []:
        on = [k for k, v in pf.items() if v] if isinstance(pf, dict) else list(pf)
        fc.update(k for k in set(on) if k in FLAGS)
    return FrameCounts(t=float(t), persons=len(labels), counts={s: c.get(s, 0) for s in LABELS},
                       subs={k: sc.get(k, 0) for k in SUBS}, flags={k: fc.get(k, 0) for k in FLAGS})


@dataclass(frozen=True)
class WindowRow:
    start: float
    end: float
    frames: int
    mean_persons: float
    shares: dict[State, float]  # keys = LABELS
    subs: dict[str, float | None] = field(default_factory=dict)  # keys = SUBS; None = not measured
    flags: dict[str, float | None] = field(default_factory=dict)  # keys = FLAGS; None = not measured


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
        subs = {
            x: (sum(f.subs.get(x, 0) for f in group) / persons if persons else 0.0) for x in SUBS
        }
        flags = {
            x: (sum(f.flags.get(x, 0) for f in group) / persons if persons else 0.0) for x in FLAGS
        }
        rows.append(WindowRow(
            start=k * window,
            end=(k + 1) * window,
            frames=len(group),
            mean_persons=persons / len(group),
            shares=shares,
            subs=subs,
            flags=flags,
        ))
    return rows


def write_csv(rows: Sequence[WindowRow], path: str | Path) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(CSV_FIELDS)
        for r in rows:
            w.writerow([f"{r.start:g}", f"{r.end:g}", r.frames, f"{r.mean_persons:.3f}",
                        *(f"{r.shares[s]:.4f}" for s in LABELS),
                        *(_fmt_sub(r.subs.get(x)) for x in SUBS),
                        *(_fmt_sub(r.flags.get(x)) for x in FLAGS)])


def read_csv(path: str | Path) -> list[WindowRow]:
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return [
            WindowRow(
                start=float(r["start"]),
                end=float(r["end"]),
                frames=int(r["frames"]),
                mean_persons=float(r["mean_persons"]),
                shares={s: float(r[s.value]) for s in LABELS},
                subs=_read_subs(r),
                flags=_read_flags(r),
            )
            for r in csv.DictReader(fh)
        ]


# ---------- per seat (per student; requires consent) ----------

SEAT_CSV_FIELDS = ("start", "end", "seat", "frames", "present",
                   "attentive", "head_down", "distracted", "unknown", *SUBS)


@dataclass(frozen=True)
class SeatWindowRow:
    start: float
    end: float
    seat: str
    frames: int  # processed frames in the window
    present: int  # frames in which someone was matched to this seat
    shares: dict[State, float]  # keys = LABELS, among the present frames (all 0.0 if never present)
    subs: dict[str, float | None] = field(default_factory=dict)  # keys = SUBS; None = not measured

    @property
    def absent_share(self) -> float:
        return 1.0 - self.present / self.frames if self.frames else 1.0


def aggregate_seat_windows(
    observations: Sequence[tuple[float, dict]],
    seat_ids: Sequence[str],
    window: float,
) -> list[SeatWindowRow]:
    """observations: (t, {seat_id: label or (label, sub-label)}) per processed frame; seats missing
    from the dict were unoccupied in that frame. One row per seat per non-empty window, ordered by
    window then seat."""
    if window <= 0:
        raise ValueError("window must be positive")
    buckets: dict[int, list[dict[str, State]]] = {}
    for t, labels in observations:
        buckets.setdefault(int(math.floor(t / window)), []).append(labels)

    rows = []
    for k in sorted(buckets):
        group = buckets[k]
        for seat in seat_ids:
            seen = [_split(labels[seat]) for labels in group if seat in labels]
            c = Counter(st for st, _ in seen)
            sc = Counter(sub for _, sub in seen)
            rows.append(SeatWindowRow(
                start=k * window,
                end=(k + 1) * window,
                seat=seat,
                frames=len(group),
                present=len(seen),
                shares={s: (c.get(s, 0) / len(seen) if seen else 0.0) for s in LABELS},
                subs={x: (sc.get(x, 0) / len(seen) if seen else 0.0) for x in SUBS},
            ))
    return rows


def write_seat_csv(rows: Sequence[SeatWindowRow], path: str | Path) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(SEAT_CSV_FIELDS)
        for r in rows:
            w.writerow([f"{r.start:g}", f"{r.end:g}", r.seat, r.frames, r.present,
                        *(f"{r.shares[s]:.4f}" for s in LABELS),
                        *(_fmt_sub(r.subs.get(x)) for x in SUBS)])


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
                subs=_read_subs(r),
            )
            for r in csv.DictReader(fh)
        ]


# ---------- per seat behaviour / participation (requires consent) ----------

BEHAVIOUR_FIELDS = ("start", "end", "seat", "frames", "present", "judged", "participation",
                    "facing_front_share", "facing_laptop_share", "standing_share", "turned_share",
                    "mean_head_height", "activity", "body_activity", "hand_activity",
                    "peer_share", "chin_share", "out_of_seat_share", "leaning_back_share")


@dataclass(frozen=True)
class SeatBehaviourObs:
    """Behaviour of the person matched to one seat in one processed frame."""
    facing: Facing
    standing: bool | None  # None = unknown (no seat reference)
    turned_back: bool
    head_height: float | None
    activity: float | None  # BODY movement (head + shoulders) since the previous processed frame
    hand_activity: float | None = None  # wrist movement since the previous processed frame
    sub: str = ""  # sub-label: writing / resting / laptop_active / laptop_passive / ""
    peer: bool = False  # interacting with a neighbour (participation)
    chin_on_hand: bool | None = None  # thinking (engaged)
    out_of_seat: bool = False  # standing / walking (neutral, never participation)
    leaning_back: bool | None = None  # attentive unless other disengagement signs show


@dataclass(frozen=True)
class BehaviourWindowRow:
    start: float
    end: float
    seat: str
    frames: int  # processed frames in the window
    present: int  # frames in which someone was matched to this seat
    judged: int  # present frames that can be judged (see is_judged)
    participation: float | None  # among judged frames, see participates()
    facing_front_share: float  # among present frames
    facing_laptop_share: float  # among present frames
    standing_share: float  # among present frames with a known standing value
    turned_share: float  # among present frames
    mean_head_height: float | None
    activity: float | None  # = body activity (head + shoulders)
    body_activity: float | None = None
    hand_activity: float | None = None
    peer_share: float = 0.0  # among present frames
    chin_share: float = 0.0  # among present frames
    out_of_seat_share: float = 0.0  # among present frames
    leaning_back_share: float = 0.0  # among present frames with a known leaning-back value


def _mean(values) -> float | None:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


def is_judged(o: SeatBehaviourObs) -> bool:
    """Known facing and activity, or a flag that decides by itself (peer, out of seat)."""
    return ((o.facing != Facing.UNKNOWN and o.activity is not None)
            or getattr(o, "peer", False) or getattr(o, "out_of_seat", False))


def participates(o: SeatBehaviourObs, max_activity: float) -> bool:
    """Meanings decided 2026-12-21 (on top of 2026-12-02 / 2026-12-09):

    - out of seat / walking: never (neutral category);
    - resting and passive laptop use: never;
    - peer interaction (helping / looking at a neighbour's screen): always, with no movement cap
      (talking and pointing move the body);
    - otherwise low body movement (<= max_activity) AND (facing the own laptop or the front, OR
      writing, OR chin on hand = thinking, OR leaning back = focused on the own task when not
      turned around).
    """
    if getattr(o, "out_of_seat", False) or o.sub in (RESTING, LAPTOP_PASSIVE):
        return False
    if getattr(o, "peer", False):
        return True
    if not is_judged(o) or o.activity is None or o.activity > max_activity:
        return False
    return (o.facing in (Facing.FRONT, Facing.LAPTOP) or o.sub == WRITING
            or getattr(o, "chin_on_hand", None) is True
            or (getattr(o, "leaning_back", None) is True and not o.turned_back))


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
            lean = [o.leaning_back for o in seen if o.leaning_back is not None]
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
                body_activity=_mean(o.activity for o in seen),
                hand_activity=_mean(o.hand_activity for o in seen),
                peer_share=sum(bool(o.peer) for o in seen) / n if n else 0.0,
                chin_share=sum(o.chin_on_hand is True for o in seen) / n if n else 0.0,
                out_of_seat_share=sum(bool(o.out_of_seat) for o in seen) / n if n else 0.0,
                leaning_back_share=sum(lean) / len(lean) if lean else 0.0,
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
                        f"{r.turned_share:.4f}", _fmt(r.mean_head_height), _fmt(r.activity),
                        _fmt(r.activity if r.body_activity is None else r.body_activity),
                        _fmt(r.hand_activity), f"{r.peer_share:.4f}", f"{r.chin_share:.4f}",
                        f"{r.out_of_seat_share:.4f}", f"{r.leaning_back_share:.4f}"])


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
                body_activity=_opt(r.get("body_activity", r["activity"])),
                hand_activity=_opt(r.get("hand_activity", "")),
                peer_share=_opt(r.get("peer_share", "")) or 0.0,
                chin_share=_opt(r.get("chin_share", "")) or 0.0,
                out_of_seat_share=_opt(r.get("out_of_seat_share", "")) or 0.0,
                leaning_back_share=_opt(r.get("leaning_back_share", "")) or 0.0,
            )
            for r in csv.DictReader(fh)
        ]


# ---------- per group (seat letter; group-level output) ----------

GROUP_FIELDS = ("start", "end", "group", "frames", "present", "attentive", "head_down", "writing",
                "resting", "unknown", "laptop_active", "laptop_passive", "attentive_of_judged",
                "participation")


@dataclass(frozen=True)
class GroupWindowRow:
    start: float
    end: float
    group: str
    frames: int  # processed frames in the window
    present: int  # member-frames: sum over the group's seats of the frames they were occupied
    shares: dict[str, float]  # attentive, head_down, writing, resting, unknown, laptop_active,
    #                           laptop_passive (+ distracted), among the present member-frames
    attentive_of_judged: float | None  # attentive / (attentive + head_down + distracted)
    participation: float | None  # among the judged member-frames (needs behaviour observations)


GROUP_SHARES = ("attentive", "head_down", "writing", "resting", "unknown", "laptop_active",
                "laptop_passive")


def aggregate_group_windows(
    seat_observations: Sequence[tuple[float, dict]],
    seat_ids: Sequence[str],
    window: float,
    behaviour_observations: Sequence[tuple[float, dict[str, SeatBehaviourObs]]] = (),
    max_activity: float = 0.3,
) -> list[GroupWindowRow]:
    """Group = seat letter (A1, A2 -> A). One row per group per non-empty window, groups in the
    order they first appear in `seat_ids`."""
    if window <= 0:
        raise ValueError("window must be positive")
    groups: dict[str, list[str]] = {}
    for sid in seat_ids:
        groups.setdefault(group_of(sid), []).append(sid)
    buckets: dict[int, list[dict]] = {}
    for t, obs in seat_observations:
        buckets.setdefault(int(math.floor(t / window)), []).append(obs)
    bbuckets: dict[int, list[dict[str, SeatBehaviourObs]]] = {}
    for t, obs in behaviour_observations:
        bbuckets.setdefault(int(math.floor(t / window)), []).append(obs)

    rows = []
    for k in sorted(buckets):
        frames = buckets[k]
        for g, seats in groups.items():
            seen = [_split(obs[s]) for obs in frames for s in seats if s in obs]
            n = len(seen)
            c = Counter(st.value for st, _ in seen)
            c.update(sub for _, sub in seen if sub)
            shares = {x: (c.get(x, 0) / n if n else 0.0) for x in (*GROUP_SHARES, "distracted")}
            judged = c.get("attentive", 0) + c.get("head_down", 0) + c.get("distracted", 0)
            b_seen = [obs[s] for obs in bbuckets.get(k, []) for s in seats if s in obs]
            b_judged = [o for o in b_seen if is_judged(o)]
            rows.append(GroupWindowRow(
                start=k * window,
                end=(k + 1) * window,
                group=g,
                frames=len(frames),
                present=n,
                shares=shares,
                attentive_of_judged=c.get("attentive", 0) / judged if judged else None,
                participation=(sum(participates(o, max_activity) for o in b_judged) / len(b_judged)
                               if b_judged else None),
            ))
    return rows


def write_group_csv(rows: Sequence[GroupWindowRow], path: str | Path) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(GROUP_FIELDS)
        for r in rows:
            w.writerow([f"{r.start:g}", f"{r.end:g}", r.group, r.frames, r.present,
                        *(f"{r.shares[x]:.4f}" for x in GROUP_SHARES),
                        _fmt(r.attentive_of_judged), _fmt(r.participation)])


def read_group_csv(path: str | Path) -> list[GroupWindowRow]:
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return [
            GroupWindowRow(
                start=float(r["start"]),
                end=float(r["end"]),
                group=r["group"],
                frames=int(r["frames"]),
                present=int(r["present"]),
                shares={x: float(r[x]) for x in GROUP_SHARES},
                attentive_of_judged=_opt(r["attentive_of_judged"]),
                participation=_opt(r["participation"]),
            )
            for r in csv.DictReader(fh)
        ]
