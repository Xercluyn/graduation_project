"""Calibration-free per-person label for the class-level view.

Students sit along long tables running front-to-back and face each other, so a camera at
either end of the room sees them in profile while they work. Which way they turn to look
at the teacher/front depends on where the camera is (`ClassThresholds.view`). No
per-student calibration (impossible to collect for a whole class).

Front view (camera at the teacher's end) -- rules, in order:
  1. head keypoints unusable                   -> UNKNOWN
  2. head down (pitch high or head low over the shoulders)
       with a laptop or phone                  -> UNKNOWN (own device: coursework or not?)
       otherwise                               -> HEAD_DOWN (writing, reading, sleeping)
  3. both eyes visible and nose centred between the ears -> ATTENTIVE (facing the front)
  4. otherwise (profile, looking at own laptop or a neighbour) -> UNKNOWN

Back view (camera on the back cabinet, looking at the front) -- rules, in order:
  1. no ear and no nose visible, or fewer than 2 shoulders -> UNKNOWN
  2. head down: ears barely above the shoulder line
       ((mean shoulder y - mean ear y) / shoulder width <= back_head_down_ear),
       or nose pitch >= head_down_pitch when no ear is visible
       with a laptop or phone                  -> UNKNOWN
       otherwise                               -> HEAD_DOWN
  3. nose and both eyes hidden, an ear visible -> ATTENTIVE (back of the head toward the
     camera = facing the front)
  4. otherwise (profile, or face turned toward the camera/back) -> UNKNOWN

Phones are NOT treated as distraction (decided 2026-12-02): students also use them for
learning, so a phone counts like a laptop. DISTRACTED is never produced here; the column is
kept in the CSVs (always 0) so the file format stays stable.

Thresholds are global and meant to be tuned on recordings (`ClassThresholds.load`).
The back-view defaults are untuned until a self-test is recorded from the back cabinet.
"""

from __future__ import annotations

import json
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
VIEWS = ("front", "back")


@dataclass(frozen=True)
class ClassThresholds:
    facing_yaw: float = 0.35  # |yaw| below this with both eyes visible => facing the camera (front)
    head_down_pitch: float = 45.0  # pitch (deg) at/above => head down
    head_down_height: float = 0.8  # head_height (head sizes above shoulders) at/below => head down
    view: str = "front"  # camera position: "front" (teacher's end) or "back" (back of the room)
    back_head_down_ear: float = 0.2  # back view: ear rise above shoulders (shoulder widths) at/below => head down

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


def _label_front(kpts: np.ndarray, labels: set[str], thresholds: ClassThresholds) -> State:
    features = extract_side_features(kpts)
    if features is None:
        return State.UNKNOWN

    head_down = features.pitch >= thresholds.head_down_pitch or (
        features.head_height is not None and features.head_height <= thresholds.head_down_height
    )
    if head_down:
        return State.UNKNOWN if labels & DEVICES else State.HEAD_DOWN

    both_eyes = kpts[L_EYE, 2] >= MIN_CONF and kpts[R_EYE, 2] >= MIN_CONF
    if both_eyes and abs(features.yaw) < thresholds.facing_yaw:
        return State.ATTENTIVE
    return State.UNKNOWN


def _label_back(kpts: np.ndarray, labels: set[str], thresholds: ClassThresholds) -> State:
    ears = [i for i in (L_EAR, R_EAR) if _visible(kpts, i)]
    nose = _visible(kpts, NOSE)
    shoulders_ok = _visible(kpts, L_SHOULDER) and _visible(kpts, R_SHOULDER)
    if (not ears and not nose) or not shoulders_ok:
        return State.UNKNOWN

    shoulder_y = (kpts[L_SHOULDER, 1] + kpts[R_SHOULDER, 1]) / 2
    shoulder_w = float(abs(kpts[L_SHOULDER, 0] - kpts[R_SHOULDER, 0]))
    if ears:
        ear_y = float(np.mean([kpts[i, 1] for i in ears]))
        head_down = shoulder_w > 1e-6 and (shoulder_y - ear_y) / shoulder_w <= thresholds.back_head_down_ear
    else:
        features = extract_side_features(kpts)
        head_down = features is not None and features.pitch >= thresholds.head_down_pitch
    if head_down:
        return State.UNKNOWN if labels & DEVICES else State.HEAD_DOWN

    face_hidden = not nose and not _visible(kpts, L_EYE) and not _visible(kpts, R_EYE)
    if face_hidden and ears:
        return State.ATTENTIVE
    return State.UNKNOWN


def label_person(
    keypoints: np.ndarray,
    object_labels: Iterable[str] = (),
    thresholds: ClassThresholds = ClassThresholds(),
) -> State:
    labels = set(object_labels)
    kpts = np.asarray(keypoints, dtype=float)
    if thresholds.view == "back":
        return _label_back(kpts, labels, thresholds)
    return _label_front(kpts, labels, thresholds)
