"""Per-person behaviour flags from body keypoints (pure, numpy only).

Complements the attention label (`label.py`) with participation / body-language signals:

- standing:     head well above the seat's reference head position (needs a seat map).
- turned_back:  back view only -- face visible toward the back camera, i.e. the student
                turned around (to people behind, or away from the front).
- head_height:  head height above the shoulder line, in body scales (low = slumped / leaning down).
- activity():   mean keypoint movement between two sampled frames, in body scales (fidgeting).

Body scale = shoulder width when both shoulders are visible, else twice the nose-to-ear/eye
distance. Thresholds are untuned defaults until checked on a self-test recording.

Participation (decided 2026-12-02; hand raising was dropped because it is rare in this class):
a student participates in a frame when they move little (activity <= max_activity) AND their
head faces either their own laptop or the front/teacher (`facing_target`). On a still image the
detector jitter alone gave activity ~0.02-0.12, so max_activity=0.3 sits above that noise floor.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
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
)

@dataclass(frozen=True)
class BehaviourThresholds:
    standing_rise: float = 1.5  # head point above the seat reference by >= this many body scales
    max_activity: float = 0.3  # movement per sampled frame (body scales) still counted as "still"


class Facing(str, Enum):
    FRONT = "front"  # the teacher / board (the attention label is ATTENTIVE)
    LAPTOP = "laptop"  # own laptop (a laptop is detected near the student)
    OTHER = "other"  # turned around, profile without a laptop, head down without a device, ...
    UNKNOWN = "unknown"  # head keypoints not usable


@dataclass(frozen=True)
class Behaviour:
    standing: bool | None  # None without a seat reference or scale
    turned_back: bool  # back view only: nose + both eyes visible (face toward camera)
    head_height: float | None  # (mean shoulder y - head point y) / body scale


def _vis(kpts: np.ndarray, idx: int, min_conf: float) -> bool:
    return bool(kpts[idx, 2] >= min_conf)


def head_point(kpts, min_conf: float = MIN_CONF) -> tuple[float, float] | None:
    """Nose if visible, else the mean of the visible ears/eyes."""
    k = np.asarray(kpts, dtype=float)
    if _vis(k, NOSE, min_conf):
        return float(k[NOSE, 0]), float(k[NOSE, 1])
    pts = [k[i, :2] for i in (L_EAR, R_EAR, L_EYE, R_EYE) if _vis(k, i, min_conf)]
    if not pts:
        return None
    m = np.mean(pts, axis=0)
    return float(m[0]), float(m[1])


def body_scale(kpts, min_conf: float = MIN_CONF) -> float | None:
    """Shoulder width if both shoulders are visible, else 2 * nose-to-ear/eye distance."""
    k = np.asarray(kpts, dtype=float)
    if _vis(k, L_SHOULDER, min_conf) and _vis(k, R_SHOULDER, min_conf):
        w = float(np.linalg.norm(k[L_SHOULDER, :2] - k[R_SHOULDER, :2]))
        if w > 1e-6:
            return w
    if _vis(k, NOSE, min_conf):
        for i in (L_EAR, R_EAR, L_EYE, R_EYE):
            if _vis(k, i, min_conf):
                d = float(np.linalg.norm(k[NOSE, :2] - k[i, :2]))
                if d > 1e-6:
                    return 2 * d
    return None


def behaviour_flags(
    kpts,
    seat_head_xy: tuple[float, float] | None = None,
    view: str = "front",
    thresholds: BehaviourThresholds = BehaviourThresholds(),
) -> Behaviour:
    k = np.asarray(kpts, dtype=float)
    head = head_point(k)
    scale = body_scale(k)

    standing = None
    if seat_head_xy is not None and head is not None and scale is not None:
        standing = (seat_head_xy[1] - head[1]) / scale >= thresholds.standing_rise

    turned_back = view == "back" and all(_vis(k, i, MIN_CONF) for i in (NOSE, L_EYE, R_EYE))

    head_height = None
    shoulders = [i for i in (L_SHOULDER, R_SHOULDER) if _vis(k, i, MIN_CONF)]
    if head is not None and scale is not None and shoulders:
        shoulder_y = float(np.mean([k[i, 1] for i in shoulders]))
        head_height = (shoulder_y - head[1]) / scale

    return Behaviour(standing, turned_back, head_height)


def activity(prev_kpts, kpts, min_conf: float = MIN_CONF) -> float | None:
    """Mean displacement of keypoints visible in both frames, divided by body_scale(kpts)."""
    a = np.asarray(prev_kpts, dtype=float)
    b = np.asarray(kpts, dtype=float)
    shared = (a[:, 2] >= min_conf) & (b[:, 2] >= min_conf)
    if shared.sum() < 3:
        return None
    scale = body_scale(b, min_conf)
    if scale is None:
        return None
    return float(np.linalg.norm(b[shared, :2] - a[shared, :2], axis=1).mean() / scale)


def facing_target(
    state: State, object_labels: Iterable[str], behaviour: Behaviour, head_usable: bool
) -> Facing:
    """Where the head is facing, for participation.

    ATTENTIVE -> FRONT; turned around -> OTHER; head not usable -> UNKNOWN; looking down or in
    profile (UNKNOWN / HEAD_DOWN) with a laptop detected near the student -> LAPTOP; anything
    else (profile without a laptop, head down without a device, e.g. writing or sleeping) -> OTHER.
    `head_usable` is `head_point(kpts) is not None`, computed by the caller.
    """
    if state == State.ATTENTIVE:
        return Facing.FRONT
    if behaviour.turned_back:
        return Facing.OTHER
    if not head_usable:
        return Facing.UNKNOWN
    if "laptop" in set(object_labels) and state in (State.UNKNOWN, State.HEAD_DOWN):
        return Facing.LAPTOP
    return Facing.OTHER
