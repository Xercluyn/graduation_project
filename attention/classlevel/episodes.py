"""Sub-labels that need time: writing (motion check), resting, laptop active / passive.

Pure functions over one person's frames (one seat, or one in-memory tracker id), in time order.
Nothing here is written to disk: the caller keeps the person key only while the run is in memory.

Sub-labels (decided 2026-12-09):

  writing         HEAD_DOWN with a book/notebook, or with the hand proxy (wrist on the desk under the
                  head). When the hand movement is known, the hand proxy also needs steady motion:
                  writing_motion_min <= hand activity <= writing_motion_max.
  resting         HEAD_DOWN not writing, in an episode that either
                    - holds the sleep pose (head at/below the shoulder line, median body activity
                      over STILL_WINDOW seconds <= sleep_max_activity) for sleep_pose_seconds;
                      interruptions up to sleep_break_seconds do not restart the hold, or
                    - lasts rest_minutes in total.
                  An episode is a run of head-down-not-writing frames with gaps (other states,
                  absence) of at most rest_gap_seconds. The WHOLE episode is relabelled.
  laptop_active   UNKNOWN with a laptop, a wrist on the keyboard area now, and hand motion >=
                  laptop_hand_motion_min on the keyboard within the last active_window_seconds
                  (leaning back while typing is focused work, 2026-12-21).
  laptop_passive  UNKNOWN with a laptop, not active, hands away from the keyboard or still, and not
                  leaning in (leaning back or unknown), for passive_minutes (same gap rule).

Leaning back (decided 2026-12-21, `apply_leaning_back`): an UNKNOWN frame with the head upright
(leaning back) is ATTENTIVE -- focused on the own task -- unless a disengagement sign is present:
a laptop at hand (looking at it is the neutral "on laptop" state, posture does not show focus,
2026-12-24), resting or laptop_passive sub-label, turned around, out of seat, or fidgeting (body activity >
max_activity). Applied after the sub-labels; HEAD_DOWN and other states are never changed.

Limits: games with keyboard/mouse look active, and a video watched while leaning in looks active.
This is "hands-on vs hands-off", not whether the work is on-task. Screen content is never analysed.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Sequence

from ..classifier import State
from .label import ClassThresholds

WRITING = "writing"
RESTING = "resting"
LAPTOP_ACTIVE = "laptop_active"
LAPTOP_PASSIVE = "laptop_passive"
STILL_WINDOW = 10.0  # seconds; single jittery frames must not count as movement
SUBS = (WRITING, RESTING, LAPTOP_ACTIVE, LAPTOP_PASSIVE)
PARENT = {WRITING: State.HEAD_DOWN, RESTING: State.HEAD_DOWN,
          LAPTOP_ACTIVE: State.UNKNOWN, LAPTOP_PASSIVE: State.UNKNOWN}


@dataclass(frozen=True)
class PersonFrame:
    t: float
    state: State
    book: bool = False
    hand_writing: bool = False
    sleep_pose: bool = False
    laptop: bool = False
    body_activity: float | None = None
    hand_activity: float | None = None
    wrist_on_keyboard: bool | None = None
    leaning_back: bool | None = None
    turned_back: bool = False
    out_of_seat: bool = False  # standing / walking (seat-based or seat-free pose)
    peer: bool = False  # interacting with a neighbour (peer help, looking at their screen)
    chin_on_hand: bool | None = None
    # raw per-frame inputs of the per-person baselines (`baselines.apply_baselines`)
    face_dir: int | None = None  # +1 face toward image right, -1 left
    neighbour_sides: frozenset = frozenset()  # signs of same-depth neighbours within reach
    peer_lean: bool = False  # leaning over a neighbour's laptop (frame-level)
    head_height: float | None = None  # body scales above the shoulder line
    head_y: float | None = None  # head point y (pixels)
    scale: float | None = None  # body scale (pixels)
    standing_pose: bool | None = None  # seat-free standing / walking pose


def frame_sub(f: PersonFrame) -> str:
    """Sub-label from one frame alone (untracked person): only writing can be decided."""
    if f.state == State.HEAD_DOWN and (f.book or f.hand_writing):
        return WRITING
    return ""


def _writing(f: PersonFrame, th: ClassThresholds) -> bool:
    if f.state != State.HEAD_DOWN:
        return False
    if f.book:
        return True
    if not f.hand_writing:
        return False
    if f.hand_activity is None:
        return True
    return th.writing_motion_min <= f.hand_activity <= th.writing_motion_max


def _episodes(times: Sequence[float], flags: Sequence[bool], gap: float) -> list[list[int]]:
    """Index runs of flagged frames; a run continues while the time since the last flagged frame
    is <= gap (unflagged frames in between are tolerated)."""
    runs: list[list[int]] = []
    cur: list[int] = []
    for i, on in enumerate(flags):
        if not on:
            continue
        if cur and times[i] - times[cur[-1]] > gap:
            runs.append(cur)
            cur = []
        cur.append(i)
    if cur:
        runs.append(cur)
    return runs


def _longest_hold(times: Sequence[float], idx: Sequence[int], ok: Sequence[bool], gap: float,
                  max_break: float) -> float:
    """Longest span of episode frames that satisfy `ok`. Frames that fail `ok` may interrupt it for
    up to `max_break` seconds; missing frames (other states, absence) for up to `gap`."""
    best = 0.0
    start = last = None
    failed = False
    for i in idx:
        if not ok[i]:
            failed = True
            continue
        if start is None or times[i] - times[last] > (max_break if failed else gap):
            start = i
        last, failed = i, False
        best = max(best, times[i] - times[start])
    return best


def _still(frames: Sequence[PersonFrame], limit: float) -> list[bool]:
    """Median known body activity within STILL_WINDOW (centred) <= limit; unknown counts as still."""
    out = []
    lo = hi = 0
    for f in frames:
        while frames[lo].t < f.t - STILL_WINDOW / 2:
            lo += 1
        while hi < len(frames) and frames[hi].t <= f.t + STILL_WINDOW / 2:
            hi += 1
        vals = [g.body_activity for g in frames[lo:hi] if g.body_activity is not None]
        out.append(not vals or median(vals) <= limit)
    return out


def assign_subs(frames: Sequence[PersonFrame], thresholds: ClassThresholds = ClassThresholds()) -> list[str]:
    """Sub-label per frame ('' = none) for one tracked person; frames must be in time order."""
    th = thresholds
    n = len(frames)
    times = [f.t for f in frames]
    subs = [""] * n

    # writing
    writing = [_writing(f, th) for f in frames]
    for i in range(n):
        if writing[i]:
            subs[i] = WRITING

    # resting: head down, not writing
    down = [f.state == State.HEAD_DOWN and not writing[i] for i, f in enumerate(frames)]
    still = _still(frames, th.sleep_max_activity)
    sleeping = [f.sleep_pose and still[i] for i, f in enumerate(frames)]
    for ep in _episodes(times, down, th.rest_gap_seconds):
        duration = times[ep[-1]] - times[ep[0]]
        held = _longest_hold(times, ep, sleeping, th.rest_gap_seconds, th.sleep_break_seconds)
        if duration >= th.rest_minutes * 60 - 1e-9 or held >= th.sleep_pose_seconds - 1e-9:
            for i in ep:
                subs[i] = RESTING

    # laptop active
    moving = [f.laptop and f.wrist_on_keyboard is True and f.hand_activity is not None
              and f.hand_activity >= th.laptop_hand_motion_min for f in frames]
    j = 0
    recent: list[int] = []
    for i, f in enumerate(frames):
        while j <= i:
            if moving[j]:
                recent.append(j)
            j += 1
        recent = [r for r in recent if times[i] - times[r] <= th.active_window_seconds]
        if f.laptop and f.wrist_on_keyboard is True and recent:
            subs[i] = LAPTOP_ACTIVE

    # laptop passive
    hands_off = [f.laptop and subs[i] == "" and f.leaning_back is not False and (
        f.wrist_on_keyboard is False
        or (f.hand_activity is not None and f.hand_activity < th.laptop_hand_motion_min))
        for i, f in enumerate(frames)]
    for ep in _episodes(times, hands_off, th.rest_gap_seconds):
        if times[ep[-1]] - times[ep[0]] >= th.passive_minutes * 60 - 1e-9:
            for i in ep:
                subs[i] = LAPTOP_PASSIVE
    return subs


def apply_leaning_back(frames: Sequence[PersonFrame], subs: Sequence[str],
                       max_activity: float) -> list[State]:
    """State per frame after the leaning-back rule: UNKNOWN + leaning back -> ATTENTIVE unless
    a laptop is at hand, resting / laptop_passive, turned around, out of seat, or body activity > max_activity.
    Only UNKNOWN is overridden. `subs` are the frames' sub-labels (same order)."""
    out = []
    for f, sub in zip(frames, subs):
        if (f.state == State.UNKNOWN and f.leaning_back is True and not f.laptop
                and sub not in (RESTING, LAPTOP_PASSIVE) and not f.turned_back
                and not f.out_of_seat
                and (f.body_activity is None or f.body_activity <= max_activity)):
            out.append(State.ATTENTIVE)
        else:
            out.append(f.state)
    return out
