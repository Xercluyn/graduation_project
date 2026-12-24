"""Class-level atmosphere from one camera: share of the class facing the front, head down,
or unknown (own laptop/phone, profile), per time window.

    python -m attention.classlevel.run --source lesson.mp4
    python -m attention.classlevel.run --source rtsp://user:pass@192.168.x.x:554/stream1 --max-seconds 5400
    python -m attention.classlevel.run --source lesson.mp4 --events events.csv --window 30
    python -m attention.classlevel.run --source lesson.mp4 --seats runs/seats.json   # + per seat
    python -m attention.classlevel.run --source lesson.mp4 --seats runs/seats.json --view back

Privacy: only per-window aggregates are written (no frames, no keypoints, no identities, no
track ids). `--debug-video` is an explicit opt-in for tuning on your own recordings only.
With `--seats`, per-seat windows are also written to `<out>.seats.csv` (seat ids only, no
names), and per-seat behaviour (participation, facing front/laptop, standing, turned around, posture,
activity) to
`<out>.behaviour.csv`. People not matched to a seat are left out of per-student outputs (they
still count in the class-level shares). Per-student analysis requires informed consent.

Participation = low body movement (head + shoulders, <= --max-activity) AND head facing either
the own laptop or the front/teacher, or writing; resting and passive laptop use never count.

Sub-labels (2026-12-09): head down is split into writing (book/notebook, or the hand on the desk
under the head) and resting (sleep pose held, or long head-down); laptop time (UNKNOWN with a
laptop) into laptop_active / laptop_passive from the hands. They are decided after the run over
each person's frames: per seat with `--seats`, otherwise per in-memory tracker id (nearest head
from the previous frame, `HeadTracker`). Tracker ids are only kept in memory and never written. Class / seat CSVs get the columns writing, resting,
laptop_active, laptop_passive; with `--seats` also `<out>.groups.csv` (per group = seat letter).

Behaviours mined from a live-class video, meanings decided by the user (2026-12-21):
  peer          helping a neighbour / looking at a neighbour's screen = participation (no movement
                cap: talking and pointing move the body).
  chin on hand  thinking = engaged (counts as participation when still).
  out of seat   standing / walking (seat-based rise, or a seat-free upright thigh) = a neutral
                category of its own: never participation, not off-task.
  leaning back  an UNKNOWN frame with the head upright becomes ATTENTIVE (focused on the own task)
                unless a laptop is at hand, resting, laptop_passive (hands off for minutes), turned around, out of seat,
                or fidgeting (body activity > --max-activity) -- `episodes.apply_leaning_back`,
                applied after the sub-labels per tracked person. Also counts as participation.
peer (the turn part), leaning back and out of seat are judged against each person's OWN usual
pose over the run (`baselines.py`, approved 2026-12-21: fixed thresholds misfired per seat) -- a
pair that always face each other across a table is their usual pose, not peer interaction. The
debug-overlay letters show the raw frame-level flags (before the baselines).
The class CSV gets the per-window shares of persons with peer, chin_on_hand, out_of_seat and
leaning_back; the behaviour CSV the matching per-seat shares. Headphones are not detectable.

`--view back` switches the attention rule for a camera at the back of the room (facing the front
= back of the head toward the camera). Default thresholds are untuned.
"""

from __future__ import annotations

import argparse
import dataclasses
from collections import defaultdict
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2

from ..classifier import State
from ..live import FrameSource, is_stream_url
from ..recording import SessionRecord, protocol_json_path
from .aggregate import (
    LABELS, FrameCounts, SeatBehaviourObs, aggregate_behaviour_windows, aggregate_group_windows,
    aggregate_seat_windows, aggregate_windows, frame_counts, write_behaviour_csv, write_csv,
    write_group_csv, write_seat_csv,
)
from .baselines import BaselineThresholds, apply_baselines, untracked_frame
from .episodes import SUBS, PersonFrame, apply_leaning_back, assign_subs, frame_sub
from .label import ClassThresholds, frame_detail, label_person, used_labels  # noqa: F401 (label_person re-exported)
from .report import load_events
from .seats import SeatMap, assign_persons, assign_seats


def sample_due(t: float, next_t: float | None, fps: float) -> tuple[bool, float | None]:
    """Decide whether the frame at source time `t` should be processed.

    Returns (due, new_next_t). fps <= 0 processes every frame. If processing fell behind
    (live source), the schedule resyncs to `t` instead of bursting to catch up.
    """
    if fps <= 0:
        return True, None
    if next_t is not None and t < next_t:
        return False, next_t
    interval = 1.0 / fps
    new_next = (t if next_t is None else next_t) + interval
    if new_next <= t:
        new_next = t + interval
    return True, new_next


def load_sidecar(source: str) -> SessionRecord | None:
    """For a recorded video file, its `<video>.protocol.json` (real per-frame capture times).

    Recordings from an RTSP camera can carry a wrong frame rate in the mp4 header and real
    gaps between frames, so index / header-fps is not real time; the sidecar's frame_times are.
    """
    if source.isdigit() or is_stream_url(source):
        return None
    path = protocol_json_path(Path(source))
    if not path.exists():
        return None
    record = SessionRecord.load(path)
    print(f"Using per-frame timing from {path} ({len(record.frame_times)} frames, "
          f"{record.frame_times[-1] if record.frame_times else 0:.0f}s real time)")
    return record


def default_out(source: str) -> Path:
    if source.isdigit() or is_stream_url(source):
        return Path("runs") / f"class_{datetime.now():%Y%m%d_%H%M%S}.csv"
    return Path(source).with_suffix(".class.csv")


def format_shares(counts: FrameCounts) -> str:
    total = max(counts.persons, 1)
    parts = [f"{s.value} {counts.counts.get(s, 0) / total:4.0%}" for s in LABELS]
    if counts.subs.get("writing"):
        parts.append(f"writing {counts.subs['writing'] / total:4.0%}")
    for name in ("peer", "out_of_seat"):
        if counts.flags.get(name):
            parts.append(f"{name} {counts.flags[name] / total:4.0%}")
    return f"t={counts.t:7.1f}s persons={counts.persons:2d}  " + "  ".join(parts)


def seat_observation(head_points, labels: list[State], seat_map: SeatMap | None) -> dict[str, State]:
    """{seat_id: label} for persons matched to a seat in this frame."""
    if seat_map is None:
        return {}
    return {sid: labels[i] for i, sid in assign_seats(head_points, seat_map).items()}


def labels_by_seat(assignment: dict[int, str], labels: list[State]) -> dict[str, State]:
    """{seat_id: label} from a person-index -> seat assignment."""
    return {sid: labels[i] for i, sid in assignment.items()}


def seat_behaviour(
    assignment: dict[int, str],
    keypoints: list,
    seat_map: SeatMap,
    view: str,
    prev: dict,
    flags_fn=None,
    activity_fn=None,
    labels: list[State] | None = None,
    object_labels: list | None = None,
    facing_fn=None,
    head_fn=None,
    hand_activity_fn=None,
    peer: list | None = None,
    chin: list | None = None,
    standing_pose: list | None = None,
    lean_back_head_height: float | None = None,
) -> tuple[dict[str, SeatBehaviourObs], dict]:
    """Behaviour per occupied seat in one processed frame.

    `peer` / `chin` / `standing_pose` are per-person values (behaviour.peer_flags, chin_on_hand,
    standing_pose); out_of_seat = seat-based standing OR the seat-free standing pose. With
    `lean_back_head_height`, leaning_back is filled from the head height.

    `prev` maps seat id -> keypoints of the previous processed frame; seats that are empty now
    drop out of it, so activity restarts (None) after an absence. Returns (observations, new prev).
    `labels` / `object_labels` are the attention label and detected objects per person (used for
    the facing target). The *_fn arguments default to the `behaviour` module's functions.
    """
    from . import behaviour

    flags_fn = flags_fn or behaviour.behaviour_flags
    activity_fn = activity_fn or behaviour.body_activity
    hand_fn = hand_activity_fn or behaviour.hand_activity
    facing_fn = facing_fn or behaviour.facing_target
    head_fn = head_fn or behaviour.head_point
    seat_xy = {s.id: (s.x, s.y) for s in seat_map.seats}
    obs: dict[str, SeatBehaviourObs] = {}
    new_prev = {}
    for i, sid in assignment.items():
        kp = keypoints[i]
        b = flags_fn(kp, seat_xy.get(sid), view=view)
        act = activity_fn(prev[sid], kp) if sid in prev else None
        hand = hand_fn(prev[sid], kp) if sid in prev else None
        state = labels[i] if labels is not None else State.UNKNOWN
        objs = object_labels[i] if object_labels is not None else []
        facing = facing_fn(state, objs, b, head_fn(kp) is not None)
        pose = standing_pose[i] if standing_pose is not None else None
        obs[sid] = SeatBehaviourObs(
            facing, None if b.standing is None else bool(b.standing),
            bool(b.turned_back), b.head_height, act, hand,
            peer=bool(peer[i]) if peer is not None else False,
            chin_on_hand=chin[i] if chin is not None else None,
            out_of_seat=b.standing is True or pose is True,
            leaning_back=(behaviour.leaning_back(b.head_height, lean_back_head_height)
                          if lean_back_head_height is not None else None))
        new_prev[sid] = kp
    return obs, new_prev


class HeadTracker:
    """Minimal in-memory tracker: greedy nearest-head matching to the previous processed frame
    (within `max_dist` x the person's box width). Ids are never written. Used only when there is no
    seat map, so the time-based sub-labels can follow a person. No extra dependency (ByteTrack
    needs the `lap` package, which is not installed)."""

    def __init__(self, max_dist: float = 0.75, max_missing: float = 20.0):
        self.max_dist = max_dist
        self.max_missing = max_missing  # seconds an id is kept without a match
        self.tracks: dict[int, tuple[float, float, float]] = {}  # id -> (x, y, last t)
        self._next = 0

    def update(self, t: float, heads, widths) -> dict[int, int]:
        self.tracks = {k: v for k, v in self.tracks.items() if t - v[2] <= self.max_missing}
        pairs = sorted(
            (((hx - x) ** 2 + (hy - y) ** 2) ** 0.5, i, k)
            for i, ((hx, hy), w) in enumerate(zip(heads, widths))
            for k, (x, y, _) in self.tracks.items()
            if ((hx - x) ** 2 + (hy - y) ** 2) ** 0.5 <= self.max_dist * max(w, 1.0))
        out: dict[int, int] = {}
        used: set[int] = set()
        for _, i, k in pairs:
            if i in out or k in used:
                continue
            out[i] = k
            used.add(k)
        for i in range(len(heads)):
            if i not in out:
                out[i] = self._next
                self._next += 1
        for i, k in out.items():
            self.tracks[k] = (heads[i][0], heads[i][1], t)
        return out


def person_frame(t: float, kp, detail, objects, prev_kp, view: str, thresholds: ClassThresholds,
                 seat_head_xy=None, *, peer: bool = False, chin_on_hand: bool | None = None,
                 out_of_seat: bool = False, neighbour_sides=frozenset()) -> PersonFrame:
    """Inputs of the time-based sub-labels for one person in one processed frame.

    `peer` (frame-level lean over a neighbour's laptop) / `neighbour_sides` need the whole frame
    and come from the caller, like `chin_on_hand` / `out_of_seat`; out_of_seat is also set when
    the seat-based standing check fires. peer / leaning_back / out_of_seat are frame-level here;
    `baselines.apply_baselines` recomputes them per person after the run. The raw inputs of the
    baselines (face direction, head height / y, body scale, standing pose) are filled too."""
    from . import behaviour

    b = behaviour.behaviour_flags(kp, seat_head_xy, view=view)
    head = behaviour.head_point(kp)
    laptops = [o.box for o in objects if o.label == "laptop"]
    return PersonFrame(
        t=float(t),
        state=detail.state,
        book=detail.book,
        hand_writing=detail.hand_writing,
        sleep_pose=detail.sleep_pose,
        laptop=detail.laptop,
        body_activity=behaviour.body_activity(prev_kp, kp) if prev_kp is not None else None,
        hand_activity=behaviour.hand_activity(prev_kp, kp) if prev_kp is not None else None,
        wrist_on_keyboard=behaviour.wrist_on_keyboard(kp, laptops, thresholds.keyboard_margin),
        leaning_back=behaviour.leaning_back(b.head_height, thresholds.lean_back_head_height),
        turned_back=bool(b.turned_back),
        out_of_seat=bool(out_of_seat) or b.standing is True,
        peer=bool(peer),
        chin_on_hand=chin_on_hand,
        face_dir=behaviour.face_direction(kp),
        neighbour_sides=frozenset(neighbour_sides),
        peer_lean=bool(peer),
        head_height=b.head_height,
        head_y=head[1] if head is not None else None,
        scale=behaviour.body_scale(kp),
        standing_pose=behaviour.standing_pose(kp),
    )


def baseline_records(records, th: BaselineThresholds = BaselineThresholds()):
    """records with peer / leaning_back / out_of_seat recomputed against each key's own
    baselines (`baselines.apply_baselines`); untracked persons via `baselines.untracked_frame`."""
    out = [[(key, untracked_frame(pf) if key is None else pf) for key, pf in persons]
           for persons in records]
    by_key: dict = defaultdict(list)
    for fi, persons in enumerate(records):
        for pi, (key, pf) in enumerate(persons):
            if key is not None:
                by_key[key].append((fi, pi, pf))
    for key, items in by_key.items():
        for (fi, pi, _), pf in zip(items, apply_baselines([pf for _, _, pf in items], th)):
            out[fi][pi] = (key, pf)
    return out


def resolve_subs(records, thresholds: ClassThresholds) -> list[list[str]]:
    """records: per processed frame, a list of (key, PersonFrame); key = seat id or tracker id, or
    None for an untracked person. Returns the sub-label per frame and person: time-based rules
    per key (`episodes.assign_subs`), frame-only rules for untracked persons."""
    out = [[frame_sub(pf) for _, pf in persons] for persons in records]
    by_key: dict = defaultdict(list)
    for fi, persons in enumerate(records):
        for pi, (key, pf) in enumerate(persons):
            if key is not None:
                by_key[key].append((fi, pi, pf))
    for items in by_key.values():
        subs = assign_subs([pf for _, _, pf in items], thresholds)
        for (fi, pi, _), sub in zip(items, subs):
            out[fi][pi] = sub
    return out


def resolve_states(records, subs, max_activity: float) -> list[list[State]]:
    """State per frame and person after the leaning-back rule (`episodes.apply_leaning_back`),
    per key like `resolve_subs`; untracked persons per single frame."""
    out = [[pf.state for _, pf in persons] for persons in records]
    by_key: dict = defaultdict(list)
    for fi, persons in enumerate(records):
        for pi, (key, pf) in enumerate(persons):
            if key is None:
                out[fi][pi] = apply_leaning_back([pf], [subs[fi][pi]], max_activity)[0]
            else:
                by_key[key].append((fi, pi, pf))
    for items in by_key.values():
        states = apply_leaning_back([pf for _, _, pf in items],
                                    [subs[fi][pi] for fi, pi, _ in items], max_activity)
        for (fi, pi, _), st in zip(items, states):
            out[fi][pi] = st
    return out


def person_flags(pf: PersonFrame) -> dict[str, bool]:
    """Behaviour flags of one person-frame for the class CSV (aggregate.FLAGS)."""
    return {"peer": pf.peer, "chin_on_hand": pf.chin_on_hand is True,
            "out_of_seat": pf.out_of_seat, "leaning_back": pf.leaning_back is True}


def behaviour_marks(o: SeatBehaviourObs) -> str:
    """Debug-overlay letters (raw frame-level flags, before the per-person baselines):
    F = facing front, L = facing own laptop, W = writing, S = standing,
    T = turned around, P = peer interaction, C = chin on hand, O = out of seat, B = leaning back."""
    facing = {"front": "F", "laptop": "L"}.get(getattr(o.facing, "value", o.facing), "")
    sub = {"writing": "W"}.get(getattr(o, "sub", ""), "")
    flags = (("S", o.standing), ("T", o.turned_back), ("P", getattr(o, "peer", False)),
             ("C", getattr(o, "chin_on_hand", None) is True),
             ("O", getattr(o, "out_of_seat", False)),
             ("B", getattr(o, "leaning_back", None) is True))
    return facing + sub + "".join(c for c, on in flags if on)


def resolve_thresholds(path: Path | None, view: str | None) -> ClassThresholds:
    """Thresholds from JSON (or defaults); an explicit --view overrides the JSON's view."""
    th = ClassThresholds.load(path) if path else ClassThresholds()
    if view is not None:
        if "view" not in {f.name for f in dataclasses.fields(th)}:
            raise SystemExit("This version of label.py has no back-view mode (ClassThresholds.view).")
        th = dataclasses.replace(th, view=view)
    return th


def annotate_labels(frame, det, labels: list[State], seat_map: SeatMap | None = None,
                    marks: dict[int, str] | None = None):
    """Debug overlay (opt-in only): detector drawing + class-level label per person."""
    from ..sideview.demo import annotate

    out, _ = annotate(frame, det)
    scale = max(out.shape[:2]) / 1500
    if seat_map is not None:
        for s in seat_map.seats:
            c = (int(s.x), int(s.y))
            cv2.circle(out, c, int(seat_map.max_dist), (0, 200, 255), 1)
            cv2.putText(out, s.id, (c[0] + 4, c[1] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5 * scale,
                        (0, 200, 255), max(1, round(scale)), cv2.LINE_AA)
    for i, (p, state) in enumerate(zip(det.persons, labels)):
        x1, _, _, y2 = map(int, p.box)
        text = state.value + (f" {marks[i]}" if marks and marks.get(i) else "")
        cv2.putText(out, text, (x1, y2 + int(18 * scale)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6 * scale, (255, 255, 255), max(1, round(2 * scale)), cv2.LINE_AA)
    return out


def run(args, on_frame=None, should_stop=None) -> int:
    """`on_frame(FrameCounts, {seat_id: State})` gets each processed frame's provisional labels
    (before the after-run rules); `should_stop()` is polled every loop and ends the run normally."""
    thresholds = resolve_thresholds(args.thresholds, args.view)
    view = getattr(thresholds, "view", "front")
    print(f"Camera view: {view}")
    if args.events:
        events = load_events(args.events)  # validate early, before a long run
        print(f"{len(events)} lesson events loaded from {args.events}")

    from ..sideview.detect import SideViewDetector  # heavy import
    from . import behaviour

    out = args.out or default_out(args.source)
    out.parent.mkdir(parents=True, exist_ok=True)
    detector = SideViewDetector(imgsz=args.imgsz)
    src = FrameSource(args.source, record=load_sidecar(args.source))  # t in real seconds
    live = not src.is_file
    if live and args.max_seconds is None:
        print("Live source: press Ctrl+C to stop (or pass --max-seconds).")

    seat_base = SeatMap.load(args.seats) if args.seats else None
    seat_map: SeatMap | None = None
    tracker = HeadTracker() if seat_base is None else None  # in-memory ids, never written
    times: list[float] = []
    records: list[list[tuple[object, PersonFrame]]] = []  # per frame: (seat or tracker id, frame)
    seat_assign: list[dict[int, str]] = []
    behaviour_obs: list[tuple[float, dict[str, SeatBehaviourObs]]] = []
    prev_kpts: dict = {}  # seat_behaviour's, keyed by seat
    prev_person: dict = {}  # person_frame's, keyed by seat or tracker id
    frames: list[FrameCounts] = []
    writer = None
    next_t: float | None = None
    try:
        while should_stop is None or not should_stop():
            item = src.read()
            if item is None:
                break
            frame, t, _ = item
            if args.max_seconds is not None and t > args.max_seconds:
                break
            due, next_t = sample_due(t, next_t, args.fps)
            if not due:
                continue
            det = detector.detect(frame, track=False)
            objects = [det.assignments.get(i, []) for i in range(len(det.persons))]
            details = [frame_detail(p.keypoints, objects[i], thresholds, p.box[2] - p.box[0])
                       for i, p in enumerate(det.persons)]
            # a head-down person is not "facing the laptop" they are not using (front view: all labels)
            object_labels = [
                used_labels(p.keypoints, objs, thresholds) if d.state == State.HEAD_DOWN
                else {o.label for o in objs}
                for p, objs, d in zip(det.persons, objects, details)]
            labels = [d.state for d in details]
            kpts = [p.keypoints for p in det.persons]
            peer = behaviour.peer_flags(
                kpts, [[o.box for o in objs if o.label == "laptop"] for objs in objects])
            chin = [behaviour.chin_on_hand(kp) for kp in kpts]
            sides = behaviour.neighbour_sides(kpts)
            pose = [behaviour.standing_pose(kp) for kp in kpts]
            marks: dict[int, str] = {}
            assignment: dict[int, str] = {}
            seat_xy: dict[str, tuple[float, float]] = {}
            if seat_base is not None:
                if seat_map is None:
                    seat_map = seat_base.scaled((frame.shape[1], frame.shape[0]))
                assignment = assign_persons(det.persons, seat_map)
                seat_xy = {s.id: (s.x, s.y) for s in seat_map.seats}
                b_obs, prev_kpts = seat_behaviour(
                    assignment, kpts, seat_map, view, prev_kpts,
                    labels=labels, object_labels=object_labels, peer=peer, chin=chin,
                    standing_pose=pose, lean_back_head_height=thresholds.lean_back_head_height)
                behaviour_obs.append((t, b_obs))
                marks = {i: behaviour_marks(b_obs[sid]) for i, sid in assignment.items()}
                keys = dict(assignment)
            else:
                keys = tracker.update(t, [p.head_point() for p in det.persons],
                                      [p.box[2] - p.box[0] for p in det.persons])
            persons, new_prev = [], {}
            for i, p in enumerate(det.persons):
                key = keys.get(i)
                pf = person_frame(t, p.keypoints, details[i], objects[i],
                                  prev_person.get(key) if key is not None else None, view,
                                  thresholds, seat_xy.get(key) if seat_base is not None else None,
                                  peer=peer[i], chin_on_hand=chin[i], out_of_seat=pose[i] is True,
                                  neighbour_sides=sides[i])
                persons.append((key, pf))
                if key is not None:
                    new_prev[key] = p.keypoints
            prev_person = new_prev
            times.append(t)
            records.append(persons)
            seat_assign.append(assignment)
            counts = frame_counts(t, labels, [frame_sub(pf) for _, pf in persons],
                                  [person_flags(pf) for _, pf in persons])
            frames.append(counts)
            if on_frame is not None:
                on_frame(counts, labels_by_seat(assignment, labels))
            if len(frames) % max(1, round(args.fps * args.window)) == 0:
                print(format_shares(counts))
            if args.debug_video:
                vis = annotate_labels(frame, det, labels, seat_map, marks)
                if writer is None:
                    h, w = vis.shape[:2]
                    writer = cv2.VideoWriter(str(args.debug_video), cv2.VideoWriter_fourcc(*"mp4v"),
                                             max(args.fps, 1.0), (w, h))
                writer.write(vis)
    except KeyboardInterrupt:
        print("Stopped by user.")
    finally:
        src.release()
        if writer is not None:
            writer.release()

    if not frames:
        print("No frames processed; nothing written.")
        return 1
    # per-person baselines (peer turn / leaning back / out of seat against the person's own
    # usual pose), then the time-based sub-labels (writing motion, resting, laptop
    # active/passive), then the leaning-back rule (needs the sub-labels), then recount
    records = baseline_records(records)
    subs = resolve_subs(records, thresholds)
    states = resolve_states(records, subs, args.max_activity)
    frames = [frame_counts(t, fstates, fsubs, [person_flags(pf) for _, pf in persons])
              for t, persons, fstates, fsubs in zip(times, records, states, subs)]
    seat_obs = [(t, {sid: (fstates[i], fsubs[i]) for i, sid in assignment.items()})
                for t, fstates, fsubs, assignment in zip(times, states, subs, seat_assign)]
    if behaviour_obs:
        behaviour_obs = [
            (t, {sid: dataclasses.replace(
                b_obs[sid], sub=fsubs[i], peer=persons[i][1].peer,
                out_of_seat=persons[i][1].out_of_seat, leaning_back=persons[i][1].leaning_back,
                chin_on_hand=persons[i][1].chin_on_hand)
                for i, sid in assignment.items()})
            for (t, b_obs), fsubs, assignment, persons
            in zip(behaviour_obs, subs, seat_assign, records)]
    rows = aggregate_windows(frames, args.window)
    write_csv(rows, out)
    print(f"{len(frames)} frames -> {len(rows)} windows of {args.window:g}s; saved {out}")
    seats_out = None
    if seat_base is not None:
        seats_out = out.with_suffix(".seats.csv")
        write_seat_csv(aggregate_seat_windows(seat_obs, seat_base.ids, args.window), seats_out)
        print(f"per-seat windows for {len(seat_base.ids)} seats saved to {seats_out}")
        behaviour_out = out.with_suffix(".behaviour.csv")
        write_behaviour_csv(
            aggregate_behaviour_windows(behaviour_obs, seat_base.ids, args.window,
                                        max_activity=args.max_activity), behaviour_out)
        print(f"per-seat behaviour saved to {behaviour_out}")
        groups_out = out.with_suffix(".groups.csv")
        write_group_csv(
            aggregate_group_windows(seat_obs, seat_base.ids, args.window, behaviour_obs,
                                    max_activity=args.max_activity), groups_out)
        print(f"per-group windows saved to {groups_out}")
    if args.events:
        events_out = out.with_suffix(".events.csv")
        if Path(args.events).resolve() != events_out.resolve():
            shutil.copyfile(args.events, events_out)
        print(f"events copied to {events_out}")
    if not getattr(args, "no_history", True):
        try:  # best effort: the run's outputs are already written
            from .history import add_lesson

            row = add_lesson(out, args.history, events_csv=args.events,
                             groups_json=args.groups, thresholds=args.thresholds)
            print(f"lesson {row['lesson_id']} added to history {args.history}")
        except Exception as e:  # noqa: BLE001
            print(f"warning: history not updated ({e}); outputs above are kept")
    print(f"Plot: python -m attention.classlevel.report {out}"
          + (f" --events {out.with_suffix('.events.csv')}" if args.events else "")
          + (f" --seats-csv {seats_out} --behaviour-csv {out.with_suffix('.behaviour.csv')}"
             " [--names names.csv]" if seats_out else ""))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", required=True, help="video file, webcam index, or rtsp:// URL")
    p.add_argument("--fps", type=float, default=2.0, help="frames processed per second (0 = all)")
    p.add_argument("--window", type=float, default=10.0, help="aggregation window in seconds")
    p.add_argument("--thresholds", type=Path, help="ClassThresholds JSON")
    p.add_argument("--events", type=Path, help="lesson events CSV: t_seconds,label")
    p.add_argument("--out", type=Path, help="output CSV (default <video>.class.csv or runs/class_<time>.csv)")
    p.add_argument("--max-seconds", type=float, help="stop after this many seconds of source time")
    p.add_argument("--debug-video", type=Path,
                   help="OPT-IN: write an annotated video (own recordings only, never class footage)")
    p.add_argument("--seats", type=Path,
                   help="seat map JSON (attention.classlevel.seatmap): also write per-seat windows")
    p.add_argument("--view", choices=("front", "back"),
                   help="camera position (default: from --thresholds, else front)")
    p.add_argument("--max-activity", type=float, default=None,
                   help="max movement per sampled frame (body scales) still counted as participating "
                        "(default: BehaviourThresholds.max_activity)")
    p.add_argument("--imgsz", type=int, default=1280)
    p.add_argument("--no-history", action="store_true",
                   help="do not add this lesson to the local history (runs/history/history.csv)")
    p.add_argument("--history", type=Path, default=Path("runs/history/history.csv"),
                   help="local lesson history CSV")
    p.add_argument("--groups", type=Path, help="groups.json of the seating layout (history layout_id)")
    args = p.parse_args(argv)
    if args.window <= 0:
        raise SystemExit("--window must be positive")
    if args.max_activity is None:
        from .behaviour import BehaviourThresholds

        args.max_activity = BehaviourThresholds().max_activity
    if not (args.source.isdigit() or is_stream_url(args.source)) and not Path(args.source).exists():
        raise SystemExit(f"Video not found: {args.source}")
    if args.seats and not args.seats.exists():
        raise SystemExit(f"Seat map not found: {args.seats}")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
