"""Calibration-free per-person label for the class-level view.

The single camera sits on the teacher's table at the front. Students sit along long
tables running front-to-back and face each other, so from the camera they are seen in
profile while working, and turn their face toward the camera when they look at the
teacher/front. "Facing the camera" therefore means "facing the front", with no
per-student calibration (impossible to collect for a whole class).

Rules, in order:
  1. head keypoints unusable                   -> UNKNOWN
  2. head down (pitch high or head low over the shoulders)
       with a laptop or phone                  -> UNKNOWN (own device: coursework or not?)
       otherwise                               -> HEAD_DOWN (writing, reading, sleeping)
  3. both eyes visible and nose centred between the ears -> ATTENTIVE (facing the front)
  4. otherwise (profile, looking at own laptop or a neighbour) -> UNKNOWN

Phones are NOT treated as distraction (decided 2026-12-02): students also use them for
learning, so a phone counts like a laptop. DISTRACTED is never produced here; the column is
kept in the CSVs (always 0) so the file format stays stable.

Thresholds are global and meant to be tuned on recordings (`ClassThresholds.load`).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Iterable

import numpy as np

from ..classifier import State
from ..sideview.features import L_EYE, MIN_CONF, R_EYE, extract_side_features


# Own devices: looking down at them may or may not be coursework.
DEVICES = frozenset({"laptop", "cell phone"})


@dataclass(frozen=True)
class ClassThresholds:
    facing_yaw: float = 0.35  # |yaw| below this with both eyes visible => facing the camera (front)
    head_down_pitch: float = 45.0  # pitch (deg) at/above => head down
    head_down_height: float = 0.8  # head_height (head sizes above shoulders) at/below => head down

    @classmethod
    def load(cls, path: str | Path) -> "ClassThresholds":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"Unknown threshold fields: {sorted(unknown)}")
        return cls(**{k: float(v) for k, v in data.items()})

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


def label_person(
    keypoints: np.ndarray,
    object_labels: Iterable[str] = (),
    thresholds: ClassThresholds = ClassThresholds(),
) -> State:
    labels = set(object_labels)
    kpts = np.asarray(keypoints, dtype=float)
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
