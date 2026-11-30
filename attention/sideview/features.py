"""Per-person head features from COCO body keypoints that still work in profile.

Keypoints are a (17, 3) array of (x, y, confidence) in image pixels (y points down),
in COCO order. Only the head and shoulders are used: from a front-corner camera the
lower body is hidden by desks anyway.

Features (all relative; the per-seat calibration in classify.py turns them into states):
- pitch:  angle of the ear->nose vector below horizontal, degrees. Positive = nose lower
          than the ear = head tilted down. Readable in profile, where face models fail.
- yaw:    nose x offset from the visible ear(s), divided by head size. ~0 when facing the
          camera (nose between both ears), ~+-1 in full profile; sign = facing direction.
- head_height: how far the nose is above the shoulder line, in head sizes. Drops when the
          head goes down to the desk.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

NOSE, L_EYE, R_EYE, L_EAR, R_EAR, L_SHOULDER, R_SHOULDER = range(7)
KEYPOINT_NAMES = (
    "nose", "left_eye", "right_eye", "left_ear", "right_ear", "left_shoulder", "right_shoulder",
)
MIN_CONF = 0.5


@dataclass(frozen=True)
class SideFeatures:
    pitch: float  # degrees, + = head tilted down
    yaw: float  # nose offset from ears / head size; sign = facing direction in the image
    head_height: float | None  # (shoulder_y - nose_y) / head size; None if no shoulder visible
    reference: str  # which keypoint pitch was measured against ("left_ear", "right_eye", ...)
    head_size: float  # pixels, nose-to-reference distance (useful to judge resolution)
    confidences: dict[str, float]


def _visible(kpts: np.ndarray, idx: int, min_conf: float) -> bool:
    return bool(kpts[idx, 2] >= min_conf)


def head_reference(kpts: np.ndarray, min_conf: float = MIN_CONF) -> int | None:
    """Most confident visible ear; falls back to the most confident eye."""
    for group in ((L_EAR, R_EAR), (L_EYE, R_EYE)):
        visible = [i for i in group if _visible(kpts, i, min_conf)]
        if visible:
            return max(visible, key=lambda i: kpts[i, 2])
    return None


def pitch_angle(nose: np.ndarray, ref: np.ndarray) -> float:
    """Degrees the ref->nose vector points below horizontal (image y grows downward)."""
    dx, dy = nose[0] - ref[0], nose[1] - ref[1]
    return math.degrees(math.atan2(dy, abs(dx)))


def extract_side_features(kpts: np.ndarray, min_conf: float = MIN_CONF) -> SideFeatures | None:
    """Head features for one person, or None if the head isn't visible enough."""
    kpts = np.asarray(kpts, dtype=float)
    if kpts.shape[0] < 7 or not _visible(kpts, NOSE, min_conf):
        return None
    ref = head_reference(kpts, min_conf)
    if ref is None:
        return None

    nose = kpts[NOSE, :2]
    head_size = float(np.linalg.norm(nose - kpts[ref, :2]))
    if head_size < 1e-6:
        return None

    ears = [i for i in (L_EAR, R_EAR) if _visible(kpts, i, min_conf)]
    anchor_x = float(np.mean([kpts[i, 0] for i in ears])) if ears else float(kpts[ref, 0])
    yaw = (nose[0] - anchor_x) / head_size

    shoulders = [i for i in (L_SHOULDER, R_SHOULDER) if _visible(kpts, i, min_conf)]
    head_height = None
    if shoulders:
        shoulder_y = float(np.mean([kpts[i, 1] for i in shoulders]))
        head_height = (shoulder_y - nose[1]) / head_size

    return SideFeatures(
        pitch=pitch_angle(nose, kpts[ref, :2]),
        yaw=float(yaw),
        head_height=head_height,
        reference=KEYPOINT_NAMES[ref],
        head_size=head_size,
        confidences={name: float(kpts[i, 2]) for i, name in enumerate(KEYPOINT_NAMES)},
    )


def has_usable_head(kpts: np.ndarray, min_conf: float = MIN_CONF) -> bool:
    """Nose plus at least one eye or ear above min_conf."""
    kpts = np.asarray(kpts, dtype=float)
    return _visible(kpts, NOSE, min_conf) and any(
        _visible(kpts, i, min_conf) for i in (L_EYE, R_EYE, L_EAR, R_EAR)
    )
