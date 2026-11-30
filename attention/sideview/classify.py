"""Baseline per-seat rule classifier for the side view.

Mirrors the face-based classifier: each tracked person is calibrated with two short
windows -- "looking at the screen/teacher" and "head down at the desk" -- so the camera
angle and each student's posture cancel out. States:

  ABSENT     no person detected for this track
  UNKNOWN    person seen but head keypoints unusable, not calibrated yet, or head down
             over their own laptop (coursework or not? undecidable from pose alone)
  DISTRACTED head turned away from the calibrated direction, looking up, or head down
             with a phone associated
  HEAD_DOWN  head down with no laptop/phone (writing, reading paper, or sleeping)
  ATTENTIVE  otherwise

This is a documented baseline to be tuned on recorded side-view sessions, not a final model.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable, Sequence

from ..classifier import State
from .features import SideFeatures

MIN_DOWN_RANGE_DEG = 5.0


@dataclass(frozen=True)
class SideCalibration:
    front_pitch: float
    down_pitch: float
    front_yaw: float

    @classmethod
    def from_samples(
        cls, front: Sequence[SideFeatures], down: Sequence[SideFeatures]
    ) -> "SideCalibration":
        if not front or not down:
            raise ValueError("Need head keypoints in both calibration windows.")
        calib = cls(
            front_pitch=statistics.median(f.pitch for f in front),
            down_pitch=statistics.median(f.pitch for f in down),
            front_yaw=statistics.median(f.yaw for f in front),
        )
        if calib.down_pitch - calib.front_pitch < MIN_DOWN_RANGE_DEG:
            raise ValueError("Head pitch barely changed between the two calibration poses.")
        return calib


@dataclass(frozen=True)
class SideThresholds:
    head_down_fraction: float = 0.5  # share of the way from front pose to down pose
    pitch_up_tolerance: float = 20.0  # degrees above the front pose before it's "looking away"
    yaw_tolerance: float = 0.6  # change in yaw proxy (head sizes) before it's "turned away"


class CalibrationCollector:
    """Collect features per track id during the two calibration windows."""

    def __init__(self) -> None:
        self._samples: dict[str, dict[int, list[SideFeatures]]] = {
            "front": defaultdict(list),
            "down": defaultdict(list),
        }

    def add(self, phase: str, track_id: int, features: SideFeatures | None) -> None:
        if features is not None:
            self._samples[phase][track_id].append(features)

    def build(self) -> tuple[dict[int, SideCalibration], dict[int, str]]:
        """Return (calibrations, errors) keyed by track id."""
        calibrations: dict[int, SideCalibration] = {}
        errors: dict[int, str] = {}
        ids = set(self._samples["front"]) | set(self._samples["down"])
        for tid in sorted(ids):
            try:
                calibrations[tid] = SideCalibration.from_samples(
                    self._samples["front"].get(tid, []), self._samples["down"].get(tid, [])
                )
            except ValueError as exc:
                errors[tid] = str(exc)
        return calibrations, errors


def classify_side(
    features: SideFeatures | None,
    calibration: SideCalibration | None,
    object_labels: Iterable[str] = (),
    thresholds: SideThresholds = SideThresholds(),
    person_present: bool = True,
) -> State:
    if not person_present:
        return State.ABSENT
    if features is None or calibration is None:
        return State.UNKNOWN

    labels = set(object_labels)
    down_range = calibration.down_pitch - calibration.front_pitch
    down_progress = (features.pitch - calibration.front_pitch) / down_range

    if down_progress >= thresholds.head_down_fraction:
        if "cell phone" in labels:
            return State.DISTRACTED
        if "laptop" in labels:
            return State.UNKNOWN
        return State.HEAD_DOWN

    up_deg = -down_progress * down_range
    if up_deg > thresholds.pitch_up_tolerance:
        return State.DISTRACTED
    if abs(features.yaw - calibration.front_yaw) > thresholds.yaw_tolerance:
        return State.DISTRACTED
    return State.ATTENTIVE
