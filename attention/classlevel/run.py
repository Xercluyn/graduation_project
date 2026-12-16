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
from .episodes import SUBS, PersonFrame, assign_subs, frame_sub
from .label import ClassThresholds, frame_detail, label_person  # noqa: F401 (label_person re-exported)
from .report import load_events
from .seats import SeatMap, assign_seats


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
) -> tuple[dict[str, SeatBehaviourObs], dict]:
    """Behaviour per occupied seat in one processed frame.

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
        obs[sid] = SeatBehaviourObs(
            facing, None if b.standing is None else bool(b.standing),
            bool(b.turned_back), b.head_height, act, hand)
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
                 seat_head_xy=None) -> PersonFrame:
    """Inputs of the time-based sub-labels for one person in one processed frame."""
    from . import behaviour

    b = behaviour.behaviour_flags(kp, seat_head_xy, view=view)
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
    )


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


def behaviour_marks(o: SeatBehaviourObs) -> str:
    """Debug-overlay letters: F = facing front, L = facing own laptop, S = standing,
    T = turned around."""
    facing = {"front": "F", "laptop": "L"}.get(getattr(o.facing, "value", o.facing), "")
    sub = {"writing": "W"}.get(getattr(o, "sub", ""), "")
    return facing + sub + "".join(c for c, on in (("S", o.standing), ("T", o.turned_back)) if on)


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


def run(args) -> int:
    thresholds = resolve_thresholds(args.thresholds, args.view)
    view = getattr(thresholds, "view", "front")
    print(f"Camera view: {view}")
    if args.events:
        events = load_events(args.events)  # validate early, before a long run
        print(f"{len(events)} lesson events loaded from {args.events}")

    from ..sideview.detect import SideViewDetector  # heavy import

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
        while True:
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
            object_labels = [[o.label for o in objs] for objs in objects]
            details = [frame_detail(p.keypoints, object_labels[i], thresholds)
                       for i, p in enumerate(det.persons)]
            labels = [d.state for d in details]
            marks: dict[int, str] = {}
            assignment: dict[int, str] = {}
            seat_xy: dict[str, tuple[float, float]] = {}
            if seat_base is not None:
                if seat_map is None:
                    seat_map = seat_base.scaled((frame.shape[1], frame.shape[0]))
                assignment = assign_seats([p.head_point() for p in det.persons], seat_map)
                seat_xy = {s.id: (s.x, s.y) for s in seat_map.seats}
                b_obs, prev_kpts = seat_behaviour(
                    assignment, [p.keypoints for p in det.persons], seat_map, view, prev_kpts,
                    labels=labels, object_labels=object_labels)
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
                                  thresholds, seat_xy.get(key) if seat_base is not None else None)
                persons.append((key, pf))
                if key is not None:
                    new_prev[key] = p.keypoints
            prev_person = new_prev
            times.append(t)
            records.append(persons)
            seat_assign.append(assignment)
            counts = frame_counts(t, labels, [frame_sub(pf) for _, pf in persons])
            frames.append(counts)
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
    # time-based sub-labels (writing motion, resting, laptop active/passive), then recount
    subs = resolve_subs(records, thresholds)
    frames = [frame_counts(t, [pf.state for _, pf in persons], fsubs)
              for t, persons, fsubs in zip(times, records, subs)]
    seat_obs = [(t, {sid: (persons[i][1].state, fsubs[i]) for i, sid in assignment.items()})
                for t, persons, fsubs, assignment in zip(times, records, subs, seat_assign)]
    if behaviour_obs:
        behaviour_obs = [
            (t, {sid: dataclasses.replace(b_obs[sid], sub=fsubs[i]) for i, sid in assignment.items()})
            for (t, b_obs), fsubs, assignment in zip(behaviour_obs, subs, seat_assign)]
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
