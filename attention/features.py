"""Per-frame face features: head pose (yaw/pitch/roll) and eye openness (EAR)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

# MediaPipe Face Mesh landmark indices, ordered p1..p6 for the EAR formula:
# p1/p4 = eye corners, p2/p3 = upper lid, p6/p5 = lower lid.
LEFT_EYE = (33, 160, 158, 133, 153, 144)
RIGHT_EYE = (362, 385, 387, 263, 373, 380)


@dataclass(frozen=True)
class FaceFeatures:
    yaw: float  # degrees, rotation left/right
    pitch: float  # degrees, rotation up/down (sign depends on model; calibration handles it)
    roll: float  # degrees, head tilt
    ear: float  # eye aspect ratio, averaged over both eyes
    bbox: tuple[int, int, int, int]  # x1, y1, x2, y2 in pixels
    eye_closed: float | None = None  # mean blendshape eyeBlink score 0..1 (None if unavailable)


def euler_from_matrix(matrix: Any) -> tuple[float, float, float]:
    """Return (yaw, pitch, roll) in degrees from a 3x3 or 4x4 transform (ZYX order)."""
    r = np.asarray(matrix, dtype=float)[:3, :3]
    r = r / np.linalg.norm(r, axis=0)  # strip any uniform/per-axis scale
    pitch = math.degrees(math.atan2(r[2, 1], r[2, 2]))
    yaw = math.degrees(math.atan2(-r[2, 0], math.hypot(r[2, 1], r[2, 2])))
    roll = math.degrees(math.atan2(r[1, 0], r[0, 0]))
    return yaw, pitch, roll


def eye_aspect_ratio(points: np.ndarray) -> float:
    """EAR = (|p2-p6| + |p3-p5|) / (2 |p1-p4|). Roughly 0.25-0.35 open, <0.15 closed."""
    p1, p2, p3, p4, p5, p6 = np.asarray(points, dtype=float)
    width = np.linalg.norm(p1 - p4)
    if width == 0:
        return 0.0
    return float((np.linalg.norm(p2 - p6) + np.linalg.norm(p3 - p5)) / (2.0 * width))


def eye_closed_score(result: Any) -> float | None:
    """Mean of the 'eyeBlinkLeft'/'eyeBlinkRight' blendshape scores for the first face."""
    blendshapes = getattr(result, "face_blendshapes", None)
    if not blendshapes:
        return None
    scores = {c.category_name: c.score for c in blendshapes[0]}
    if "eyeBlinkLeft" not in scores or "eyeBlinkRight" not in scores:
        return None
    return float((scores["eyeBlinkLeft"] + scores["eyeBlinkRight"]) / 2)


def extract_features(result: Any, width: int, height: int) -> FaceFeatures | None:
    """Convert a MediaPipe FaceLandmarkerResult into FaceFeatures (first face only)."""
    if not result.face_landmarks or not result.facial_transformation_matrixes:
        return None
    pts = np.array([[p.x * width, p.y * height] for p in result.face_landmarks[0]])
    ear = (eye_aspect_ratio(pts[list(LEFT_EYE)]) + eye_aspect_ratio(pts[list(RIGHT_EYE)])) / 2
    yaw, pitch, roll = euler_from_matrix(result.facial_transformation_matrixes[0])
    x1, y1 = pts.min(axis=0).astype(int)
    x2, y2 = pts.max(axis=0).astype(int)
    bbox = (int(x1), int(y1), int(x2), int(y2))
    return FaceFeatures(yaw, pitch, roll, ear, bbox, eye_closed_score(result))
