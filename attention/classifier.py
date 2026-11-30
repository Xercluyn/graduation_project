"""Rule-based attention classifier (Stage 1).

"Attentive" = head pointed into the calibrated front-of-room zone (screen or teacher).
Calibration uses two poses: looking at the screen, and looking down at the desk. The
second pose tells us which pitch direction is "down" for this camera and how far it is,
which also makes the same code work per seat in the classroom later.
"""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
from typing import Sequence

from .features import FaceFeatures


class State(str, Enum):
    ATTENTIVE = "attentive"  # facing screen / teacher
    DISTRACTED = "distracted"  # facing elsewhere (side, neighbour, ceiling)
    HEAD_DOWN = "head_down"  # writing OR sleeping; Stage 2 separates these
    EYES_CLOSED = "eyes_closed"  # eyes shut longer than a blink
    ABSENT = "absent"  # no face found
    UNKNOWN = "unknown"  # can't judge, e.g. looking down at own laptop (coursework or not?)


ATTENTIVE_STATES = frozenset({State.ATTENTIVE})

MIN_DOWN_RANGE_DEG = 5.0


def sidecar_calibration_path(csv_path: Path) -> Path:
    """runs/session_X.csv -> runs/session_X.calibration.json (calibration used for that session)."""
    return Path(csv_path).with_suffix(".calibration.json")


@dataclass(frozen=True)
class Calibration:
    front_yaw: float
    front_pitch: float
    down_pitch: float
    open_ear: float

    @classmethod
    def from_samples(
        cls, front: Sequence[FaceFeatures], down: Sequence[FaceFeatures]
    ) -> "Calibration":
        if not front or not down:
            raise ValueError("No face detected during calibration.")
        calib = cls(
            front_yaw=statistics.median(f.yaw for f in front),
            front_pitch=statistics.median(f.pitch for f in front),
            down_pitch=statistics.median(f.pitch for f in down),
            open_ear=statistics.median(f.ear for f in front),
        )
        if abs(calib.down_pitch - calib.front_pitch) < MIN_DOWN_RANGE_DEG:
            raise ValueError("Head barely moved when looking down; please look further down.")
        return calib

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2))

    @classmethod
    def load(cls, path: Path) -> "Calibration":
        return cls(**json.loads(path.read_text()))


@dataclass(frozen=True)
class Thresholds:
    yaw_tolerance: float = 35.0  # deg either side of the screen; wide enough to cover the teacher
    pitch_up_tolerance: float = 20.0  # deg above the screen before it counts as looking away
    head_down_fraction: float = 0.5  # how far from "screen" toward "desk" pose counts as head down
    eyes_closed_score: float = 0.5  # blendshape eyeBlink score at/above this = closed
    eyes_closed_ratio: float = 0.6  # fallback: EAR below this fraction of open EAR = closed
    eyes_closed_seconds: float = 2.0  # longer than a blink
    # Eyes closed (blendshape score) beats head-down unless the head is this many times
    # further down than head_down_fraction (then it really is head on desk).
    eyes_closed_override_factor: float = 1.5

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2))

    @classmethod
    def load(cls, path: Path) -> "Thresholds":
        return cls(**json.loads(path.read_text()))


def _angle_diff(a: float, b: float) -> float:
    return (a - b + 180.0) % 360.0 - 180.0


class RuleClassifier:
    def __init__(self, calibration: Calibration, thresholds: Thresholds = Thresholds()):
        self.calibration = calibration
        self.thresholds = thresholds
        self._closed_since: float | None = None

    def update(self, t: float, features: FaceFeatures | None) -> State:
        """Classify one frame at time t (seconds). Call with increasing t."""
        if features is None:
            self._closed_since = None
            return State.ABSENT

        c, th = self.calibration, self.thresholds
        down_range = c.down_pitch - c.front_pitch
        down_progress = _angle_diff(features.pitch, c.front_pitch) / down_range
        head_down = down_progress >= th.head_down_fraction

        if features.eye_closed is not None:
            # Blendshape blink score stays usable with a mildly lowered head, and closing
            # the eyes often tips the head forward, so it takes precedence over mild head-down.
            eyes_long_closed = self._track_closed(t, features.eye_closed >= th.eyes_closed_score)
            very_far_down = down_progress >= th.head_down_fraction * th.eyes_closed_override_factor
            if eyes_long_closed and not very_far_down:
                return State.EYES_CLOSED
            if head_down:
                return State.HEAD_DOWN
        else:
            if head_down:
                self._closed_since = None  # EAR is unreliable when looking down
                return State.HEAD_DOWN
            if self._track_closed(t, features.ear < c.open_ear * th.eyes_closed_ratio):
                return State.EYES_CLOSED

        yaw_off = abs(_angle_diff(features.yaw, c.front_yaw))
        up_off = -down_progress * abs(down_range)
        if yaw_off <= th.yaw_tolerance and up_off <= th.pitch_up_tolerance:
            return State.ATTENTIVE
        return State.DISTRACTED

    def _track_closed(self, t: float, closed: bool) -> bool:
        """Update the eyes-closed timer; True once closed for eyes_closed_seconds."""
        if not closed:
            self._closed_since = None
            return False
        if self._closed_since is None:
            self._closed_since = t
        return t - self._closed_since >= self.thresholds.eyes_closed_seconds
