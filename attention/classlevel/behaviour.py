"""Per-person behaviour flags from body keypoints (pure, numpy only).

Complements the attention label (`label.py`) with participation / body-language signals:

- standing:     head well above the seat's reference head position (needs a seat map).
- turned_back:  back view only -- face visible toward the back camera, i.e. the student
                turned around (to people behind, or away from the front).
- head_height:  head height above the shoulder line, in body scales (low = slumped / leaning down).
- activity():   mean keypoint movement between two sampled frames, in body scales (fidgeting).
- body_activity(): the same on head + shoulders only (used for participation, so typing does not
                count as fidgeting); hand_activity(): the same on the wrists (writing / typing).
- wrist_on_keyboard(): a wrist inside the keyboard area of a detected laptop.
- leaning_back(): head upright above the shoulders (not hunched toward the screen).

Body scale = shoulder width when both shoulders are visible, else twice the nose-to-ear/eye
distance. Thresholds are untuned defaults until checked on a self-test recording.

Participation (decided 2026-12-02; hand raising was dropped because it is rare in this class):
a student participates in a frame when they move little (body activity <= max_activity) AND their
head faces either their own laptop or the front/teacher (`facing_target`), or they are writing.
Resting and passive laptop use (hands off / leaning back for minutes) never count (2026-12-09). On a still image the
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

L_WRIST, R_WRIST = 9, 10  # COCO keypoint order
BODY_POINTS = (NOSE, L_EYE, R_EYE, L_EAR, R_EAR, L_SHOULDER, R_SHOULDER)
HAND_POINTS = (L_WRIST, R_WRIST)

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


def activity(prev_kpts, kpts, min_conf: float = MIN_CONF, points=None,
             min_points: int = 3) -> float | None:
    """Mean displacement of keypoints visible in both frames, divided by body_scale(kpts).
    `points` restricts it to some keypoint indices (default: all)."""
    a = np.asarray(prev_kpts, dtype=float)
    b = np.asarray(kpts, dtype=float)
    shared = (a[:, 2] >= min_conf) & (b[:, 2] >= min_conf)
    if points is not None:
        mask = np.zeros(len(shared), dtype=bool)
        mask[[i for i in points if i < len(shared)]] = True
        shared &= mask
    if shared.sum() < min_points:
        return None
    scale = body_scale(b, min_conf)
    if scale is None:
        return None
    return float(np.linalg.norm(b[shared, :2] - a[shared, :2], axis=1).mean() / scale)


def body_activity(prev_kpts, kpts, min_conf: float = MIN_CONF) -> float | None:
    """Head + shoulder movement (body scales): fidgeting, moving the body. Wrists excluded."""
    return activity(prev_kpts, kpts, min_conf, points=BODY_POINTS, min_points=3)


def hand_activity(prev_kpts, kpts, min_conf: float = MIN_CONF) -> float | None:
    """Wrist movement (body scales): writing, typing, using the mouse. None without a wrist."""
    return activity(prev_kpts, kpts, min_conf, points=HAND_POINTS, min_points=1)


def keyboard_area(box, margin: float = 0.5) -> tuple[float, float, float, float]:
    """Lower half of a laptop box, widened by `margin` x box width and extended below by
    `margin` x box height (hands rest in front of the keyboard)."""
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    return x1 - margin * w, y1 + 0.5 * h, x2 + margin * w, y2 + margin * h


def wrist_on_keyboard(kpts, laptop_boxes, margin: float = 0.5,
                      min_conf: float = MIN_CONF) -> bool | None:
    """True if a visible wrist is inside the keyboard area of one of the laptops; None if no wrist
    (or no laptop) is visible."""
    k = np.asarray(kpts, dtype=float)
    wrists = [k[i, :2] for i in HAND_POINTS if i < len(k) and _vis(k, i, min_conf)]
    boxes = list(laptop_boxes)
    if not wrists or not boxes:
        return None
    for box in boxes:
        ax1, ay1, ax2, ay2 = keyboard_area(box, margin)
        if any(ax1 <= x <= ax2 and ay1 <= y <= ay2 for x, y in wrists):
            return True
    return False


def leaning_back(head_height: float | None, threshold: float = 0.6) -> bool | None:
    """Head upright well above the shoulders (sitting back), not hunched toward the screen."""
    return None if head_height is None else head_height >= threshold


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
