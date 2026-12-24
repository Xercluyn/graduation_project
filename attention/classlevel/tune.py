"""Tune the back-view class-level thresholds on self-test recordings (Stage 3).

    python -m attention.classlevel.cache runs/session_A.mp4          # once per video (slow, YOLO)
    python -m attention.classlevel.tune runs/session_A.mp4 runs/session_B.mp4 ... [--save]

Each video needs `<video>.detections.json.gz` (attention.classlevel.cache), `<video>.protocol.json`
(recorded with the protocol) and the one-seat map `runs/seats_<time>.json` (`--seats` to override,
same map for all videos). Only one person (the subject) is in the recordings: per frame the person
whose head is nearest the seat is the subject (no distance cut).

Ground truth per frame = the protocol step's `expected`, skipping the first `grace` seconds of each
step and everything before protocol start. Labels and sub-labels are replayed over ALL sampled
frames in time order (as `classlevel.run` does with a seat map: `frame_detail`, `person_frame`,
`resolve_subs`) and scored afterwards. The `absent` step is reported separately (no threshold
changes it).

Search, two stages (the main label depends mostly on back_head_down_ear and head_down_pitch):
  1. grid over back_head_down_ear x head_down_pitch, score = balanced accuracy over
     attentive / head_down / unknown;
  2. with those fixed, coordinate descent over the sub-label fields, score = mean accuracy of the
     sub-label tags (writing, resting, laptop_active, laptop_passive); a field moves only on a
     strict improvement. keyboard_margin and the sleep-pose fields also move the main label of
     head-down frames with a device near (label.py), so check the main accuracy after this stage.
With several sessions it also reports leave-one-session-out (fit on the others, test on one; the
folds run in parallel processes). "tag-balanced" = mean per-tag recall within each class, then the
mean over classes, so that a long step (laptop_passive, 180 s) does not decide its whole class.

The diagnosis at the end shows per tag how often each keypoint is visible and the ear-rise values,
plus a per-frame upper bound: the share of frames ANY threshold could get right. If the bound is
low, the rule (label.py), not the thresholds, is what misses.
"""

from __future__ import annotations

import argparse
import itertools
import math
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Sequence

import numpy as np

from ..classifier import State
from ..recording import SessionRecord, protocol_json_path
from ..sideview.features import (
    L_EAR, L_EYE, L_SHOULDER, MIN_CONF, NOSE, R_EAR, R_EYE, R_SHOULDER, extract_side_features,
)
from .behaviour import head_point
from .cache import cache_path, load_detections
from .episodes import LAPTOP_ACTIVE, LAPTOP_PASSIVE, RESTING, WRITING
from .label import (
    L_WRIST, R_WRIST, ClassThresholds, _head_down_state, back_pose, ear_rise, frame_detail,
    label_back_pose, label_person, sleep_pose, used_labels,
)
from .run import person_frame, resolve_subs
from .seats import SeatMap

DEFAULT_SAVE = Path("runs/thresholds_back.json")
MAIN = (State.ATTENTIVE, State.HEAD_DOWN, State.UNKNOWN)
SUB_TARGET = {"writing": WRITING, "resting": RESTING,
              "laptop_active": LAPTOP_ACTIVE, "laptop_passive": LAPTOP_PASSIVE}
KEY = "subject"

MAIN_GRID: dict[str, Sequence[float]] = {
    "back_head_down_ear": tuple(round(v, 2) for v in np.arange(-0.4, 1.01, 0.05)),
    "head_down_pitch": (20.0, 30.0, 40.0, 45.0, 50.0, 60.0, 70.0),
}
SUB_GRID: dict[str, Sequence[float]] = {
    "writing_wrist_dx": (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0),
    "writing_motion_min": (0.0, 0.02, 0.05, 0.08, 0.12, 0.16, 0.2),
    "writing_motion_max": (0.2, 0.3, 0.5, 0.8, 1.2, 5.0),
    "sleep_pitch": (55.0, 60.0, 65.0, 70.0, 75.0),
    "sleep_max_activity": (0.1, 0.2, 0.3, 0.4, 0.5),  # keypoint jitter alone can exceed 0.1
    "sleep_ear_rise": tuple(round(v, 2) for v in np.arange(-0.4, 0.61, 0.1)),
    "laptop_hand_motion_min": (0.01, 0.02, 0.03, 0.05, 0.08, 0.12, 0.2),
    "keyboard_margin": (0.0, 0.25, 0.5, 0.75, 1.0, 1.5),
    "lean_back_head_height": tuple(round(v, 2) for v in np.arange(0.2, 1.51, 0.1)),
}


# ---------- loading ----------

@dataclass
class SubjectFrame:
    t: float
    kpts: np.ndarray | None  # None = no person detected
    box: tuple | None = None
    objects: list = field(default_factory=list)  # DetectedObject-like (.label, .box)
    expected: State | None = None  # None = unscored (before start / grace / after the protocol)
    tag: str = ""

    @property
    def box_width(self) -> float | None:
        return None if self.box is None else self.box[2] - self.box[0]


@dataclass
class Session:
    name: str
    seat_xy: tuple[float, float]
    frames: list[SubjectFrame]
    memo: dict = field(default_factory=dict, repr=False, compare=False)  # `replay` results per setting

    def cached(self, key, make):
        if key not in self.memo:
            self.memo[key] = make()
        return self.memo[key]


# Fields that neither `frame_detail` nor `person_frame` reads differently per value are left out of
# the memo keys below; any other (or new) field is part of the key, so the cache cannot go stale.
EPISODE_FIELDS = frozenset({
    "writing_motion_min", "writing_motion_max", "sleep_max_activity", "sleep_pose_seconds",
    "sleep_break_seconds",
    "rest_minutes", "rest_gap_seconds", "laptop_hand_motion_min", "active_window_seconds",
    "passive_minutes",
})
PERSON_FIELDS = frozenset({"keyboard_margin", "lean_back_head_height"})  # read by person_frame
DETAIL_SKIP = EPISODE_FIELDS | {"lean_back_head_height"}  # not read by frame_detail


def _key(th: ClassThresholds, skip) -> tuple:
    return tuple((f.name, getattr(th, f.name)) for f in fields(th) if f.name not in skip)


def subject_head(kpts, box) -> tuple[float, float]:
    """behaviour.head_point, falling back to the box top-centre."""
    h = head_point(kpts)
    if h is not None:
        return h
    x1, y1, x2, _ = box
    return (x1 + x2) / 2, y1


def pick_subject(persons, seat_xy) -> int | None:
    """Index of the person whose head is nearest the seat (no distance cut)."""
    if not persons:
        return None
    sx, sy = seat_xy
    dists = [math.hypot(*(np.subtract(subject_head(p.keypoints, p.box), (sx, sy)))) for p in persons]
    return int(np.argmin(dists))


def ground_truth(record: SessionRecord, t: float) -> tuple[State | None, str]:
    """(expected or None if unscored, step tag) at video time t."""
    if record.protocol is None or record.protocol_start is None or t < record.protocol_start:
        return None, ""
    found = record.protocol.step_at(t - record.protocol_start)
    if found is None:
        return None, ""
    _, step, _ = found
    return record.expected_at(t), step.tag or step.instruction


def default_seats(video: Path) -> Path:
    """runs/session_20261216_152721.mp4 -> runs/seats_152721.json"""
    return video.with_name(f"seats_{video.stem.split('_')[-1]}.json")


def build_session(name: str, record: SessionRecord, cache, seat_map: SeatMap) -> Session:
    seat = seat_map.scaled(tuple(cache.frame_size)).seats[0]
    frames = []
    for f in cache.frames:
        expected, tag = ground_truth(record, f.t)
        i = pick_subject(f.persons, (seat.x, seat.y))
        if i is None:
            frames.append(SubjectFrame(f.t, None, expected=expected, tag=tag))
        else:
            p = f.persons[i]
            frames.append(SubjectFrame(f.t, np.asarray(p.keypoints, dtype=float), p.box,
                                       list(f.objects[i]), expected, tag))
    return Session(name, (seat.x, seat.y), frames)


def load_session(video: Path, seats: Path | None = None) -> Session:
    cpath, ppath = cache_path(video), protocol_json_path(video)
    if not cpath.exists():
        raise SystemExit(f"No detection cache {cpath}: run  python -m attention.classlevel.cache {video}  first")
    if not ppath.exists():
        raise SystemExit(f"No protocol sidecar {ppath}")
    spath = seats or default_seats(video)
    if not spath.exists():
        raise SystemExit(f"No seat map {spath} (pass --seats)")
    seat_map = SeatMap.load(spath)
    if len(seat_map.seats) != 1:
        raise SystemExit(f"{spath}: expected a one-seat map, got {len(seat_map.seats)} seats")
    return build_session(video.stem, SessionRecord.load(ppath), load_detections(cpath), seat_map)


# ---------- replay + scoring ----------

@dataclass(frozen=True)
class Pred:
    expected: State | None
    tag: str
    state: State  # ABSENT = no person detected
    sub: str


def replay(session: Session, th: ClassThresholds, subs: bool = True) -> list[Pred]:
    """Label every sampled frame in time order; sub-labels over the whole session (seat key)."""
    if not subs:
        return [Pred(f.expected, f.tag, st, "")
                for f, st in zip(session.frames, _main_states(session, th))]
    frames = session.cached(("frames", _key(th, EPISODE_FIELDS)), lambda: _person_frames(session, th))
    records = [[] if pf is None else [(KEY, pf)] for pf in frames]
    return [Pred(f.expected, f.tag, State.ABSENT if pf is None else pf.state, r[0] if r else "")
            for f, pf, r in zip(session.frames, frames, resolve_subs(records, th))]


def _main_states(session: Session, th: ClassThresholds) -> list[State]:
    labels = session.cached(("labels", th.view, th.keyboard_margin), lambda: [
        set() if f.kpts is None else used_labels(f.kpts, f.objects, th) for f in session.frames])
    if th.view != "back":
        return [State.ABSENT if f.kpts is None else label_person(f.kpts, lb, th, f.box_width)
                for f, lb in zip(session.frames, labels)]
    poses = session.cached("poses", lambda: [None if f.kpts is None else back_pose(f.kpts, f.box_width)
                                             for f in session.frames])
    return [State.ABSENT if f.kpts is None else label_back_pose(pose, lb, th)
            for f, pose, lb in zip(session.frames, poses, labels)]


def _person_frames(session: Session, th: ClassThresholds) -> list:
    """`run.person_frame` per sampled frame (None = nobody detected)."""
    details = session.cached(("details", _key(th, DETAIL_SKIP)), lambda: [
        None if f.kpts is None else frame_detail(f.kpts, f.objects, th, f.box_width)
        for f in session.frames])

    def raw():
        out, prev = [], None  # as run.py: activity restarts after an absence
        for f, detail in zip(session.frames, details):
            out.append(None if f.kpts is None else person_frame(
                f.t, f.kpts, detail, f.objects, prev, th.view, th, session.seat_xy))
            prev = f.kpts
        return out

    # everything but the detail fields is independent of the label: compute once per PERSON_FIELDS value
    base = session.cached(("raw", th.view, *(getattr(th, k) for k in sorted(PERSON_FIELDS))), raw)
    return [None if pf is None else replace(pf, state=d.state, book=d.book, hand_writing=d.hand_writing,
                                            sleep_pose=d.sleep_pose, laptop=d.laptop)
            for pf, d in zip(base, details)]


def scored(preds: Sequence[Pred]) -> list[Pred]:
    return [p for p in preds if p.expected in MAIN]


def main_score(preds: Sequence[Pred]) -> float:
    """Balanced accuracy (mean recall) over attentive / head_down / unknown frames."""
    recalls = []
    for cls in MAIN:
        rows = [p for p in preds if p.expected == cls]
        if rows:
            recalls.append(sum(p.state == cls for p in rows) / len(rows))
    return float(np.mean(recalls)) if recalls else 0.0


def tag_balanced_score(preds: Sequence[Pred]) -> float:
    """Mean per-tag recall within each class, then the mean over the classes."""
    per_class = []
    for cls in MAIN:
        rows = [p for p in preds if p.expected == cls]
        tags = dict.fromkeys(p.tag for p in rows)
        if tags:
            per_class.append(np.mean([np.mean([p.state == cls for p in rows if p.tag == t]) for t in tags]))
    return float(np.mean(per_class)) if per_class else 0.0


def sub_score(preds: Sequence[Pred]) -> float:
    """Mean accuracy over the sub-label tags (frame sub == the tag's sub-label)."""
    accs = []
    for tag, target in SUB_TARGET.items():
        rows = [p for p in preds if p.tag == tag and p.expected is not None]
        if rows:
            accs.append(sum(p.sub == target for p in rows) / len(rows))
    return float(np.mean(accs)) if accs else 0.0


def replay_all(sessions: Sequence[Session], th: ClassThresholds, subs: bool = True) -> list[Pred]:
    return [p for s in sessions for p in replay(s, th, subs)]


# ---------- search ----------

def _dist(th: ClassThresholds, base: ClassThresholds, keys) -> float:
    return sum(abs(getattr(th, k) - getattr(base, k)) / (abs(getattr(base, k)) + 1.0) for k in keys)


def search_main(sessions: Sequence[Session], base: ClassThresholds) -> tuple[float, ClassThresholds]:
    """Grid over the main-label fields; ties go to the setting closest to `base`."""
    keys = list(MAIN_GRID)
    best = None
    for values in itertools.product(*(MAIN_GRID[k] for k in keys)):
        th = replace(base, **dict(zip(keys, values)))
        score = main_score(scored(replay_all(sessions, th, subs=False)))
        cand = (-score, _dist(th, base, keys), th)
        if best is None or cand[:2] < best[:2]:
            best = cand
    return -best[0], best[2]


def _valid(th: ClassThresholds) -> bool:
    return th.writing_motion_min < th.writing_motion_max


def search_subs(sessions: Sequence[Session], base: ClassThresholds,
                rounds: int = 3) -> tuple[float, ClassThresholds]:
    """Coordinate descent over the sub-label fields; a field moves only on strict improvement."""
    th = base
    best = sub_score(replay_all(sessions, th))
    for _ in range(rounds):
        moved = False
        for key, values in SUB_GRID.items():
            for v in values:
                cand = replace(th, **{key: float(v)})
                if cand == th or not _valid(cand):
                    continue
                s = sub_score(replay_all(sessions, cand))
                if s > best + 1e-9:
                    best, th, moved = s, cand, True
        if not moved:
            break
    return best, th


def fit(sessions: Sequence[Session], base: ClassThresholds) -> ClassThresholds:
    _, th = search_main(sessions, base)
    _, th = search_subs(sessions, th)
    return th


def fit_fold(args: tuple[Sequence[Session], ClassThresholds]) -> ClassThresholds:
    """`fit` for a worker process (one leave-one-session-out fold)."""
    return fit(*args)


def fit_folds(sessions: Sequence[Session], base: ClassThresholds, workers: int = 4) -> list[ClassThresholds]:
    """First the fit on all sessions, then one fit per held-out session, in parallel."""
    jobs = [(list(sessions), base)]
    if len(sessions) > 1:
        jobs += [([s for j, s in enumerate(sessions) if j != i], base) for i in range(len(sessions))]
    if len(jobs) == 1:
        return [fit_fold(jobs[0])]
    with ProcessPoolExecutor(max_workers=min(workers, len(jobs))) as pool:
        return list(pool.map(fit_fold, jobs))


# ---------- report ----------

def _tags(preds: Sequence[Pred]) -> list[str]:
    return list(dict.fromkeys(p.tag for p in preds if p.expected is not None))


def format_tags(before: Sequence[Pred], after: Sequence[Pred]) -> str:
    lines = [f"  {'tag':15s} {'expected':9s} {'n':>4s}  {'before':>6s} {'after':>6s}   "
             f"after: predicted att/hd/unk/abs   sub (target before->after; after distribution)"]
    for tag in _tags(after):
        b = [p for p in before if p.tag == tag and p.expected is not None]
        a = [p for p in after if p.tag == tag and p.expected is not None]
        exp = a[0].expected
        acc_b = sum(p.state == exp for p in b) / len(b)
        acc_a = sum(p.state == exp for p in a) / len(a)
        c = Counter(p.state for p in a)
        dist = "/".join(f"{c.get(s, 0) / len(a):.0%}" for s in (*MAIN, State.ABSENT))
        if exp == State.ABSENT:
            dist += "  (absent: share with no person detected)"
        sub = ""
        if tag in SUB_TARGET:
            t = SUB_TARGET[tag]
            sb = sum(p.sub == t for p in b) / len(b)
            sa = sum(p.sub == t for p in a) / len(a)
            sub = f"{t} {sb:.0%}->{sa:.0%}"
        sc = Counter(p.sub or "-" for p in a)
        sub += "  [" + ", ".join(f"{k} {v / len(a):.0%}" for k, v in sc.most_common()) + "]"
        lines.append(f"  {tag:15s} {exp.value:9s} {len(a):4d}  {acc_b:6.0%} {acc_a:6.0%}   {dist:24s} {sub}")
    return "\n".join(lines)


def _vis(k, i) -> bool:
    return bool(k[i, 2] >= MIN_CONF)


def reachable(k, objects, expected: State, th: ClassThresholds = ClassThresholds(view="back")) -> bool:
    """Could SOME (back_head_down_ear, head_down_pitch) label this frame as expected (sleep pose and
    keyboard area as in `th`)?"""
    k = np.asarray(k, dtype=float)
    pose = back_pose(k)
    if pose is None:
        return expected == State.UNKNOWN
    # not head down is always possible (extreme thresholds); head down needs an ear rise or a pitch
    down_possible = pose.ear_rise is not None or pose.pitch is not None
    down = State.HEAD_DOWN if sleep_pose(k, th) else _head_down_state(used_labels(k, objects, th))
    return expected == pose.up_state or (down_possible and expected == down)


def _pct(values, qs=(10, 50, 90)) -> str:
    if not values:
        return "n/a"
    return " ".join(f"{v:+.2f}" for v in np.percentile(values, qs))


def diagnose(sessions: Sequence[Session]) -> str:
    rows = defaultdict(list)
    for s in sessions:
        for f in s.frames:
            if f.expected is not None:
                rows[f.tag].append(f)
    lines = ["  per tag, share of scored frames: subject detected | keypoints visible (conf >= "
             f"{MIN_CONF:g}) | objects assigned | upper bound | ear rise p10/p50/p90 | nose conf p50 | "
             "nose pitch p50 (deg)",
             f"  {'tag':15s} {'det':>4s} {'nose':>4s} {'eyes':>4s} {'1eye':>4s} {'ear':>4s} {'shld':>4s} "
             f"{'wrst':>4s} {'face-':>5s} {'lapt':>4s} {'book':>4s} {'phon':>4s} {'bound':>5s}  ear rise"
             "                nose  pitch"]
    for tag, fr in rows.items():
        det = [f for f in fr if f.kpts is not None]
        n, m = len(fr), max(len(det), 1)

        def share(pred) -> str:
            return f"{sum(1 for f in det if pred(f.kpts)) / m:4.0%}"

        def obj(label) -> str:
            return f"{sum(1 for f in det if any(o.label == label for o in f.objects)) / m:4.0%}"

        rises = [r for f in det if (r := ear_rise(f.kpts)) is not None]
        bound = (sum(1 for f in fr if f.kpts is None) if fr[0].expected == State.ABSENT else
                 sum(1 for f in det if reachable(f.kpts, f.objects, f.expected)))
        nose_c = [float(f.kpts[NOSE, 2]) for f in det]
        pitches = [ft.pitch for f in det if (ft := extract_side_features(f.kpts)) is not None]
        lines.append(
            f"  {tag:15s} {len(det) / n:4.0%} {share(lambda k: _vis(k, NOSE))} "
            f"{share(lambda k: _vis(k, L_EYE) and _vis(k, R_EYE))} "
            f"{share(lambda k: _vis(k, L_EYE) or _vis(k, R_EYE))} "
            f"{share(lambda k: _vis(k, L_EAR) or _vis(k, R_EAR))} "
            f"{share(lambda k: _vis(k, L_SHOULDER) and _vis(k, R_SHOULDER))} "
            f"{share(lambda k: _vis(k, L_WRIST) or _vis(k, R_WRIST))} "
            f"{share(lambda k: not (_vis(k, NOSE) or _vis(k, L_EYE) or _vis(k, R_EYE)))} "
            f" {obj('laptop')} {obj('book')} {obj('cell phone')} {bound / n:5.0%}  "
            f"{_pct(rises):22s} {np.median(nose_c) if nose_c else float('nan'):.2f}  "
            f"{np.median(pitches) if pitches else float('nan'):5.1f}")
    lines.append("  (eyes = both eyes, 1eye = at least one, face- = nose and both eyes hidden, "
                 "bound = share of frames some main-label threshold could get right)")
    return "\n".join(lines)


def structural_notes(sessions: Sequence[Session], th: ClassThresholds) -> list[str]:
    """Plain-language limits that thresholds cannot fix."""
    notes = []
    rise = defaultdict(list)  # per tag
    for s in sessions:
        for f in s.frames:
            if f.expected in (State.ATTENTIVE, State.HEAD_DOWN) and f.kpts is not None:
                if (r := ear_rise(f.kpts)) is not None:
                    rise[(f.expected, f.tag)].append(r)
    att = [r for (e, _), v in rise.items() if e == State.ATTENTIVE for r in v]
    down = {tag: float(np.median(v)) for (e, tag), v in rise.items() if e == State.HEAD_DOWN}
    if att and down and max(down.values()) >= np.percentile(att, 25):
        notes.append("ear rise alone does not separate head down from attentive (median: attentive tags "
                     f"{np.median(att):+.2f}, " + ", ".join(f"{t} {m:+.2f}" for t, m in down.items()) +
                     "): from the back the ears hardly drop when writing, so writing is caught by "
                     "head_down_pitch and missed whenever the nose is hidden.")
    for tag in ("attentive", "still", "fidget", "standing"):
        fr = [f for s in sessions for f in s.frames if f.tag == tag and f.expected is not None]
        det = [f for f in fr if f.kpts is not None]
        if not det:
            continue
        hidden = sum(1 for f in det if not (_vis(f.kpts, NOSE) or _vis(f.kpts, L_EYE) or _vis(f.kpts, R_EYE)))
        if hidden / len(fr) < 0.5:
            notes.append(f"'{tag}': the face (nose/eyes) is hidden in only {hidden / len(fr):.0%} of the "
                         "frames, so the back-view ATTENTIVE rule (nose and both eyes hidden) cannot fire "
                         "on the rest -- no threshold changes that; the rule in label.py needs to change.")
    for tag, field_name, secs in (("resting", "sleep_pose_seconds", th.sleep_pose_seconds),
                                  ("laptop_passive", "passive_minutes", th.passive_minutes * 60)):
        spans = [max(ts) - min(ts) for s in sessions
                 if (ts := [f.t for f in s.frames if f.tag == tag])]
        if spans:
            span = max(spans)
            if secs >= 0.5 * span:
                notes.append(f"'{tag}': {field_name} needs {secs:.0f}s of unbroken frames inside a "
                             f"~{span:.0f}s step; any break (e.g. one frame labelled ATTENTIVE) loses it. "
                             "Durations were not tuned (they would just be fitted to the protocol).")
    return notes


def describe(th: ClassThresholds, keys) -> str:
    return ", ".join(f"{k}={getattr(th, k):g}" for k in keys)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("videos", nargs="+", type=Path, help="runs/session_X.mp4 (cache must exist)")
    p.add_argument("--seats", type=Path, help="one-seat map for all videos (default runs/seats_<time>.json)")
    p.add_argument("--save", action="store_true", help="write the tuned thresholds JSON")
    p.add_argument("--out", type=Path, default=DEFAULT_SAVE, help=f"default {DEFAULT_SAVE}")
    args = p.parse_args(argv)

    sessions = [load_session(v, args.seats) for v in args.videos]
    for s in sessions:
        n = sum(1 for f in s.frames if f.expected is not None)
        print(f"{s.name}: {len(s.frames)} sampled frames, {n} scored, seat at "
              f"({s.seat_xy[0]:.0f}, {s.seat_xy[1]:.0f})")

    base = ClassThresholds(view="back")
    keys = list(MAIN_GRID) + list(SUB_GRID)
    before = replay_all(sessions, base)
    print("\nFitting (grid over the main-label fields, then coordinate descent over the sub-label fields)...")
    best, *fold_ths = fit_folds(sessions, base)
    after = replay_all(sessions, best)
    save_th = best

    print(f"\nDefaults: {describe(base, keys)}")
    print(f"Tuned:    {describe(best, keys)}")
    print(f"\nMain balanced accuracy (attentive/head_down/unknown): "
          f"{main_score(scored(before)):.1%} -> {main_score(scored(after)):.1%}")
    print(f"Tag-balanced (mean per-tag recall within each class): "
          f"{tag_balanced_score(scored(before)):.1%} -> {tag_balanced_score(scored(after)):.1%}")
    for cls in MAIN:
        b = [q for q in before if q.expected == cls]
        a = [q for q in after if q.expected == cls]
        if a:
            print(f"  {cls.value:9s} recall {sum(q.state == cls for q in b) / len(b):5.1%} -> "
                  f"{sum(q.state == cls for q in a) / len(a):5.1%}  (n={len(a)})")
    print(f"Sub-label score (mean over writing/resting/laptop_active/laptop_passive tags): "
          f"{sub_score(before):.1%} -> {sub_score(after):.1%}")
    print("\nPer tag (main-label accuracy before -> after):")
    print(format_tags(before, after))

    if len(sessions) > 1:
        print("\nLeave-one-session-out (fit on the others, test on the held-out one):")
        held_main, held_sub, def_main, def_sub, held_tag, def_tag = [], [], [], [], [], []
        for held, th in zip(sessions, fold_ths):
            preds, dpreds = replay(held, th), replay(held, base)
            held_main.append(main_score(scored(preds)))
            held_sub.append(sub_score(preds))
            def_main.append(main_score(scored(dpreds)))
            def_sub.append(sub_score(dpreds))
            held_tag.append(tag_balanced_score(scored(preds)))
            def_tag.append(tag_balanced_score(scored(dpreds)))
            print(f"  held out {held.name}: main {held_main[-1]:.1%} (defaults {def_main[-1]:.1%})  "
                  f"sub {held_sub[-1]:.1%} (defaults {def_sub[-1]:.1%})  "
                  f"tag-balanced {held_tag[-1]:.1%} (defaults {def_tag[-1]:.1%})  [{describe(th, MAIN_GRID)}]")
        print(f"  mean: main {np.mean(held_main):.1%} (defaults {np.mean(def_main):.1%}, in-sample "
              f"{main_score(scored(after)):.1%}), sub {np.mean(held_sub):.1%} (defaults "
              f"{np.mean(def_sub):.1%}, in-sample {sub_score(after):.1%}), "
              f"tag-balanced {np.mean(held_tag):.1%} (defaults {np.mean(def_tag):.1%})")
        # keep only what generalises: a stage that does worse than the defaults on held-out data
        # is reset to the defaults in the saved file
        for name, grid, tuned, default in (("main-label", MAIN_GRID, held_main, def_main),
                                           ("sub-label", SUB_GRID, held_sub, def_sub)):
            if np.mean(tuned) < np.mean(default) - 1e-9:
                save_th = replace(save_th, **{k: getattr(base, k) for k in grid})
                print(f"  -> {name} fields do worse than the defaults out of sample: "
                      "kept at the defaults in the saved file")

    print("\nKeypoint-visibility diagnosis (why rules miss):")
    print(diagnose(sessions))
    notes = structural_notes(sessions, best)
    if notes:
        print("\nLimits that thresholds cannot fix:")
        for n in notes:
            print("  - " + n)

    if save_th != best:
        saved = replay_all(sessions, save_th)
        print(f"\nSaved setting (in-sample): main {main_score(scored(saved)):.1%}, sub {sub_score(saved):.1%}")
        print(format_tags(before, saved))
    if args.save:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        save_th.save(args.out)
        print(f"\nSaved thresholds to {args.out}: {describe(save_th, keys)}\n"
              f"  (python -m attention.classlevel.run --thresholds {args.out} ...)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
