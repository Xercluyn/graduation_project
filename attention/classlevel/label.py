"""Calibration-free per-person label for the class-level view.

Students sit along long tables running front-to-back and face each other, so a camera at
either end of the room sees them in profile while they work. Which way they turn to look
at the teacher/front depends on where the camera is (`ClassThresholds.view`). No
per-student calibration (impossible to collect for a whole class).

Front view (camera at the teacher's end) -- rules, in order:
  1. head keypoints unusable                   -> UNKNOWN
  2. head down (pitch high or head low over the shoulders)
       with a book/notebook                    -> HEAD_DOWN (writing; the book wins over a device)
       with a laptop or phone                  -> UNKNOWN (own device: coursework or not?)
       otherwise                               -> HEAD_DOWN (writing, reading, sleeping)
  3. both eyes visible and nose centred between the ears -> ATTENTIVE (facing the front)
  4. otherwise (profile, looking at own laptop or a neighbour) -> UNKNOWN

Back view (camera on the back cabinet, looking at the front) -- rules, in order:
  1. no ear and no nose visible, or fewer than 2 shoulders -> UNKNOWN
  2. head down: nose visible and pitched down (pitch >= head_down_pitch), also when an ear is
       visible (from behind / diagonally the ears hardly drop when writing, the nose does), or ears
       barely above the shoulder line (`ear_rise` <= back_head_down_ear; the rise is divided by the
       full shoulder distance, not its horizontal part, which collapses for edge-on shoulders)
       with a book/notebook                    -> HEAD_DOWN (writing)
       in the sleep pose (`sleep_pose`)        -> HEAD_DOWN, whatever device is near
       with a phone                            -> UNKNOWN
       with a laptop and a visible wrist on its keyboard area -> UNKNOWN (using the laptop)
       otherwise                               -> HEAD_DOWN (also beside a laptop nobody is using:
                                                  laptops lie on every desk, decided 2026-12-23)
  3. nose and both eyes hidden, an ear visible -> ATTENTIVE (back of the head toward the
     camera = facing the front)
  4. otherwise (profile, or face turned toward the camera/back) -> UNKNOWN

Back view, raised diagonal camera (added 2026-12-24, OFF by default, switched on by thresholds):
  - `box_head_down` / `box_sleep`: head height above the shoulders in person-box widths replaces
    `ear_rise`, whose shoulder distance collapses when the shoulders are edge-on to the camera.
  - `front_dir`: the image side where the board/TV is (-1 left, +1 right). From one side of the table
    a student looking at the front shows a profile, not the back of the head: nose pointing to that
    side, far eye hidden, head not pitched down -> ATTENTIVE. Looking at the laptop shows both eyes.
  Both need the person's box width; without it the older rules above apply.

Phones are NOT treated as distraction (decided 2026-12-02): students also use them for
learning, so a phone counts like a laptop. DISTRACTED is never produced here; the column is
kept in the CSVs (always 0) so the file format stays stable.

Sub-labels (decided 2026-12-09; reading is not separated for now):
  HEAD_DOWN -> writing: a book/notebook is assigned to the person, OR (no device in use) the hand proxy:
               a wrist below the shoulder line within `writing_wrist_dx` body scales of the head
               horizontally (`frame_detail`). When the person is tracked over time, the hand proxy
               also needs steady wrist motion (`episodes.py`). COCO has no pen/pencil class.
               A frame in the sleep pose is never writing through the hand proxy.
  HEAD_DOWN -> resting: sleep pose held, or long head-down without writing (`episodes.py`).
  UNKNOWN with a laptop -> laptop_active / laptop_passive from the hands (`episodes.py`).
Screen content is never analysed.

Thresholds are global and meant to be tuned on recordings (`ClassThresholds.load`).
The back-view values come from a few single-person self-tests; re-tune them for each camera position.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Iterable

import numpy as np

from ..classifier import State
from ..sideview.features import (
    L_EAR,
    L_EYE,
    L_SHOULDER,
    MIN_CONF,
    NOSE,
    R_EAR,
    R_EYE,
    R_SHOULDER,
    extract_side_features,
)

# Own devices: looking down at them may or may not be coursework.
DEVICES = frozenset({"laptop", "cell phone"})
WRITING_OBJECTS = frozenset({"book"})  # COCO "book" also covers notebooks; no pen class in COCO
L_WRIST, R_WRIST = 9, 10  # COCO keypoint order
VIEWS = ("front", "back")
BOX_OFF = -9.0  # box_head_down / box_sleep value that switches the box-height rule off
LOW_CONF = 0.3  # box height and profile direction still work with weak keypoints
PROFILE_MIN_DX = 0.05  # nose at least this many box widths from the ear = a direction


@dataclass(frozen=True)
class ClassThresholds:
    facing_yaw: float = 0.35  # |yaw| below this with both eyes visible => facing the camera (front)
    head_down_pitch: float = 45.0  # pitch (deg) at/above => head down
    head_down_height: float = 0.8  # head_height (head sizes above shoulders) at/below => head down
    view: str = "front"  # camera position: "front" (teacher's end) or "back" (back of the room)
    back_head_down_ear: float = 0.2  # back view: ear rise above shoulders (shoulder distances) at/below => head down
    # --- raised diagonal back camera (box widths; off by default) ---
    box_head_down: float = BOX_OFF  # head height above the shoulders at/below => head down (replaces ear rise)
    box_sleep: float = BOX_OFF  # ... at/below => sleep pose
    front_dir: float = 0.0  # image side of the board/TV: -1 left, +1 right, 0 = profile rule off
    front_far_eye: float = 0.5  # profile rule: far-eye confidence below this = hidden
    front_max_pitch: float = 35.0  # profile rule: nose pitch (deg) must be below this
    # --- writing (HEAD_DOWN sub-label) ---
    writing_wrist_dx: float = 1.0  # hand proxy: wrist within this many body scales of the head (x)
    writing_motion_min: float = 0.12  # tracked: wrist motion per sampled frame (body scales), above jitter
    writing_motion_max: float = 0.3  # tracked: ... and at most this (bigger = gesturing / moving)
    # --- resting (HEAD_DOWN sub-label, over time) ---
    sleep_ear_rise: float = 0.0  # back view: ear rise above shoulders (shoulder distances) at/below => sleep pose
    sleep_pitch: float = 65.0  # back view: nose pitch (deg) at/above => sleep pose
    sleep_head_height: float = 0.3  # front view: head_height (head sizes) at/below => sleep pose
    sleep_max_activity: float = 0.1  # sleep pose also needs body activity at/below this
    sleep_pose_seconds: float = 30.0  # sleep pose held this long => resting
    sleep_break_seconds: float = 5.0  # a hold survives interruptions up to this long (keypoint jitter)
    rest_minutes: float = 7.0  # continuous head-down without writing this long => resting
    rest_gap_seconds: float = 20.0  # gaps up to this long do not break an episode
    # --- laptop use (UNKNOWN-with-laptop sub-labels, over time) ---
    keyboard_margin: float = 0.5  # keyboard area = lower half of the laptop box, widened by this x box size
    laptop_hand_motion_min: float = 0.05  # wrist motion per sampled frame (body scales) = hands working
    active_window_seconds: float = 10.0  # active = hand motion on the keyboard within this many seconds
    passive_minutes: float = 2.0  # hands off / still (+ leaning back) this long => passive
    lean_back_head_height: float = 0.6  # behaviour head_height (body scales) at/above => upright / leaning back

    def __post_init__(self) -> None:
        if self.view not in VIEWS:
            raise ValueError(f"view must be one of {VIEWS}, got {self.view!r}")

    @classmethod
    def load(cls, path: str | Path) -> "ClassThresholds":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"Unknown threshold fields: {sorted(unknown)}")
        return cls(**{k: (str(v) if k == "view" else float(v)) for k, v in data.items()})

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


def _visible(kpts: np.ndarray, idx: int) -> bool:
    return bool(kpts[idx, 2] >= MIN_CONF)


def used_labels(kpts: np.ndarray, objects: Iterable, thresholds: ClassThresholds) -> set[str]:
    """Labels of a person's objects without the laptops they are not using.

    `objects` are detections (`.label`, `.box`) or plain label strings. Back view: a laptop counts only
    with a visible wrist on its keyboard area (`behaviour.wrist_on_keyboard`, `keyboard_margin`).
    A plain "laptop" string has no position, so it is assumed to be in use. Front view: all labels."""
    from .behaviour import wrist_on_keyboard

    labels, laptops = set(), []
    for o in objects:
        if isinstance(o, str):
            labels.add(o)
        elif o.label == "laptop" and thresholds.view == "back":
            laptops.append(o.box)
        else:
            labels.add(o.label)
    if laptops and wrist_on_keyboard(kpts, laptops, thresholds.keyboard_margin) is True:
        labels.add("laptop")
    return labels


def _head_down_state(labels: set[str]) -> State:
    """Head down: a book/notebook means writing (wins over a device); a device alone is UNKNOWN."""
    if labels & WRITING_OBJECTS:
        return State.HEAD_DOWN
    return State.UNKNOWN if labels & DEVICES else State.HEAD_DOWN


def _label_front(kpts: np.ndarray, labels: set[str], thresholds: ClassThresholds) -> State:
    features = extract_side_features(kpts)
    if features is None:
        return State.UNKNOWN

    head_down = features.pitch >= thresholds.head_down_pitch or (
        features.head_height is not None and features.head_height <= thresholds.head_down_height
    )
    if head_down:
        return _head_down_state(labels)

    both_eyes = kpts[L_EYE, 2] >= MIN_CONF and kpts[R_EYE, 2] >= MIN_CONF
    if both_eyes and abs(features.yaw) < thresholds.facing_yaw:
        return State.ATTENTIVE
    return State.UNKNOWN


def ear_rise(kpts: np.ndarray) -> float | None:
    """Mean visible ear height above the mid-shoulder line, in shoulder distances. None without a
    visible ear or without both shoulders."""
    ears = [i for i in (L_EAR, R_EAR) if _visible(kpts, i)]
    if not ears or not (_visible(kpts, L_SHOULDER) and _visible(kpts, R_SHOULDER)):
        return None
    dist = math.hypot(kpts[L_SHOULDER, 0] - kpts[R_SHOULDER, 0], kpts[L_SHOULDER, 1] - kpts[R_SHOULDER, 1])
    if dist <= 1e-6:
        return None
    shoulder_y = (kpts[L_SHOULDER, 1] + kpts[R_SHOULDER, 1]) / 2
    return float((shoulder_y - sum(kpts[i, 1] for i in ears) / len(ears)) / dist)


@dataclass(frozen=True)
class BackPose:
    """Threshold-free inputs of the back-view rule."""
    ear_rise: float | None
    pitch: float | None  # nose pitch (deg); None if the nose or its reference point is hidden
    up_state: State  # label when the head is not down
    usable: bool = True  # False: only `box_rise` can be trusted
    box_rise: float | None = None  # head height above the shoulders, box widths
    nose_dx: float | None = None  # nose x minus the visible ear's x, box widths (sign = image side)
    far_eye: float = 1.0  # confidence of the eye on the other side of the visible ear


def box_rise(kpts: np.ndarray, box_width: float | None) -> float | None:
    """Confidence-weighted head height above the mid-shoulder line, in person-box widths."""
    conf = kpts[: R_EAR + 1, 2]
    if not box_width or conf.max() < LOW_CONF or min(kpts[L_SHOULDER, 2], kpts[R_SHOULDER, 2]) < LOW_CONF:
        return None
    head_y = float(np.average(kpts[: R_EAR + 1, 1], weights=conf))
    return ((kpts[L_SHOULDER, 1] + kpts[R_SHOULDER, 1]) / 2 - head_y) / box_width


def _profile(kpts: np.ndarray, box_width: float | None) -> tuple[float | None, float]:
    """(nose_dx, far_eye) of `BackPose`; nose_dx None without a box, a visible ear or a nose."""
    ear = max((L_EAR, R_EAR), key=lambda i: kpts[i, 2])
    if not box_width or not _visible(kpts, ear) or kpts[NOSE, 2] < LOW_CONF:
        return None, 1.0
    far = R_EYE if ear == L_EAR else L_EYE
    return float((kpts[NOSE, 0] - kpts[ear, 0]) / box_width), float(kpts[far, 2])


def back_pose(kpts: np.ndarray, box_width: float | None = None) -> BackPose | None:
    """None = unusable (no ear and no nose, or a shoulder missing, and no `box_rise` either)."""
    rise = box_rise(kpts, box_width)
    ears = _visible(kpts, L_EAR) or _visible(kpts, R_EAR)
    nose = _visible(kpts, NOSE)
    if not (ears or nose) or not (_visible(kpts, L_SHOULDER) and _visible(kpts, R_SHOULDER)):
        return None if rise is None else BackPose(None, None, State.UNKNOWN, usable=False, box_rise=rise)
    features = extract_side_features(kpts)
    nose_dx, far_eye = _profile(kpts, box_width)
    face_hidden = not nose and not _visible(kpts, L_EYE) and not _visible(kpts, R_EYE)
    return BackPose(ear_rise(kpts), None if features is None else features.pitch,
                    State.ATTENTIVE if face_hidden and ears else State.UNKNOWN,
                    box_rise=rise, nose_dx=nose_dx, far_eye=far_eye)


def _low_head(pose: BackPose, ear_limit: float, box_limit: float, thresholds: ClassThresholds) -> bool:
    """Head low over the shoulders: box height when that rule is on and measurable, else ear rise."""
    if thresholds.box_head_down > BOX_OFF and pose.box_rise is not None:
        return pose.box_rise <= box_limit
    return pose.ear_rise is not None and pose.ear_rise <= ear_limit


def _faces_front(pose: BackPose, thresholds: ClassThresholds) -> bool:
    """Profile toward the board/TV (`front_dir`) with the far eye hidden and the head up."""
    return (thresholds.front_dir != 0 and pose.nose_dx is not None
            and pose.nose_dx * thresholds.front_dir > PROFILE_MIN_DX
            and pose.far_eye < thresholds.front_far_eye
            and (pose.pitch is None or pose.pitch < thresholds.front_max_pitch))


def _back_sleep(pose: BackPose, thresholds: ClassThresholds) -> bool:
    return (_low_head(pose, thresholds.sleep_ear_rise, thresholds.box_sleep, thresholds)
            or (pose.pitch is not None and pose.pitch >= thresholds.sleep_pitch))


def label_back_pose(pose: BackPose | None, labels: set[str], thresholds: ClassThresholds) -> State:
    """`labels` = `used_labels` of the person."""
    if pose is None:
        return State.UNKNOWN
    if (pose.pitch is not None and pose.pitch >= thresholds.head_down_pitch) or _low_head(
            pose, thresholds.back_head_down_ear, thresholds.box_head_down, thresholds):
        return State.HEAD_DOWN if _back_sleep(pose, thresholds) else _head_down_state(labels)
    return State.ATTENTIVE if _faces_front(pose, thresholds) else pose.up_state


def label_person(
    keypoints: np.ndarray,
    objects: Iterable = (),
    thresholds: ClassThresholds = ClassThresholds(),
    box_width: float | None = None,
) -> State:
    """`objects`: the person's detections, or plain label strings (see `used_labels`).
    `box_width`: width of the person's box (pixels), for the diagonal back-view rules."""
    kpts = np.asarray(keypoints, dtype=float)
    labels = used_labels(kpts, objects, thresholds)
    if thresholds.view == "back":
        return label_back_pose(back_pose(kpts, box_width), labels, thresholds)
    return _label_front(kpts, labels, thresholds)


# ---------- per-frame details for the sub-labels ----------

def _body_scale(kpts: np.ndarray) -> float | None:
    from .behaviour import body_scale

    return body_scale(kpts)


def hand_writing_proxy(kpts, objects: Iterable = (),
                       thresholds: ClassThresholds = ClassThresholds()) -> bool:
    """No device in use (`used_labels`), and a visible wrist below the shoulder line within
    `writing_wrist_dx` body scales of the head horizontally (hand on the desk under the head)."""
    from .behaviour import head_point

    k = np.asarray(kpts, dtype=float)
    if used_labels(k, objects, thresholds) & DEVICES:
        return False
    head = head_point(k)
    scale = _body_scale(k)
    shoulders = [i for i in (L_SHOULDER, R_SHOULDER) if _visible(k, i)]
    if head is None or scale is None or not shoulders or k.shape[0] <= R_WRIST:
        return False
    shoulder_y = float(np.mean([k[i, 1] for i in shoulders]))
    for w in (L_WRIST, R_WRIST):
        if _visible(k, w) and k[w, 1] > shoulder_y and abs(k[w, 0] - head[0]) <= thresholds.writing_wrist_dx * scale:
            return True
    return False


def sleep_pose(kpts, thresholds: ClassThresholds = ClassThresholds(),
               box_width: float | None = None) -> bool:
    """Head at or below the shoulder line, or (back view) nose pointing steeply down: head on the
    arms / desk. Body stillness and the hold time are checked over time in `episodes.py`."""
    k = np.asarray(kpts, dtype=float)
    if thresholds.view == "back":
        pose = back_pose(k, box_width)
        return pose is not None and _back_sleep(pose, thresholds)
    features = extract_side_features(k)
    return (features is not None and features.head_height is not None
            and features.head_height <= thresholds.sleep_head_height)


@dataclass(frozen=True)
class FrameDetail:
    """Per-person, per-frame label plus the inputs of the sub-labels."""
    state: State
    book: bool  # head down with a book/notebook -> writing
    hand_writing: bool  # head down, not the sleep pose, hand proxy (needs motion when tracked)
    sleep_pose: bool  # head down in the sleep pose
    laptop: bool  # UNKNOWN with a laptop assigned (candidate for laptop_active / laptop_passive)

    @property
    def writing(self) -> bool:
        """Frame-level writing (without the motion check)."""
        return self.book or self.hand_writing


def frame_detail(
    keypoints: np.ndarray,
    objects: Iterable = (),
    thresholds: ClassThresholds = ClassThresholds(),
    box_width: float | None = None,
) -> FrameDetail:
    """`objects`: the person's detections, or plain label strings (see `used_labels`)."""
    objects = list(objects)
    kpts = np.asarray(keypoints, dtype=float)
    assigned = {o if isinstance(o, str) else o.label for o in objects}
    labels = used_labels(kpts, objects, thresholds)
    state = label_person(kpts, labels, thresholds, box_width)
    down = state == State.HEAD_DOWN
    book = down and bool(labels & WRITING_OBJECTS)
    sleep = down and not book and sleep_pose(kpts, thresholds, box_width)
    hand = down and not book and not sleep and hand_writing_proxy(kpts, labels, thresholds)
    return FrameDetail(
        state=state,
        book=book,
        hand_writing=hand,
        sleep_pose=sleep,
        laptop=state == State.UNKNOWN and "laptop" in assigned,
    )
