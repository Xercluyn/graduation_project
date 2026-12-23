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
- chin_on_hand(): a wrist close to the chin (head resting on a hand).
- standing_pose(): seat-free standing / walking check from the thigh (hip -> knee) direction.
- face_direction(): horizontal direction the face points in the image (+1 right, -1 left).
- peer_flags(): per frame, who is leaning over a same-depth neighbour's laptop (helper and
                helped). Same depth = similar body scale and head height (same row), because
                with the low camera far students' heads project inside near laptops' boxes.
- neighbour_sides(): per person, the image sides (+1 right, -1 left) where a same-depth
                neighbour sits close by. Mutual facing is NOT evidence at frame level (students
                across a table always face each other): turning toward a neighbour is decided
                against the person's own usual direction in baselines.py.

Meanings decided by the user on 2026-12-21 (mined from a live-class video):
- peer help / looking at a neighbour's screen = participation (helper and helped);
- chin on hand = thinking / engaged;
- out of seat / walking = a neutral category of its own (not participation);
- leaning back = attentive (focused on own task) unless other disengagement signs are present
  (resting, passive hands-off laptop, turned around, out of seat, fidgeting).
Headphones are not detectable (no COCO class).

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
from typing import Iterable, Sequence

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
L_HIP, R_HIP, L_KNEE, R_KNEE = 11, 12, 13, 14
BODY_POINTS = (NOSE, L_EYE, R_EYE, L_EAR, R_EAR, L_SHOULDER, R_SHOULDER)
HAND_POINTS = (L_WRIST, R_WRIST)

@dataclass(frozen=True)
class BehaviourThresholds:
    standing_rise: float = 1.5  # head point above the seat reference by >= this many body scales
    max_activity: float = 0.3  # movement per sampled frame (body scales) still counted as "still"
    # The fields below are untuned defaults (2026-12-21) until checked on a recording.
    chin_hand_dist: float = 0.6  # wrist within this many body scales of the chin point
    peer_head_dist: float = 2.5  # max head distance (body scales) for two people to be neighbours
    standing_thigh_min: float = 0.8  # hip->knee vertical drop, in body scales, for a standing pose
    standing_thigh_max_angle: float = 35.0  # thigh within this many degrees of vertical
    peer_laptop_margin: float = 0.25  # widen a neighbour's laptop box by this x its width
    peer_scale_ratio: float = 1.5  # same depth: max/min body scale of the two people <= this
    peer_row_dy: float = 1.0  # same row: |head y difference| <= this x the other person's scale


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


def _chin_point(k: np.ndarray, scale: float, min_conf: float = MIN_CONF
                ) -> tuple[float, float] | None:
    """Nose shifted down by 0.25 x scale; without a nose, the mean of the visible eyes/ears
    shifted down by 0.4 x scale."""
    if _vis(k, NOSE, min_conf):
        return float(k[NOSE, 0]), float(k[NOSE, 1]) + 0.25 * scale
    pts = [k[i, :2] for i in (L_EAR, R_EAR, L_EYE, R_EYE) if _vis(k, i, min_conf)]
    if not pts:
        return None
    m = np.mean(pts, axis=0)
    return float(m[0]), float(m[1]) + 0.4 * scale


def chin_on_hand(kpts, thresholds: BehaviourThresholds = BehaviourThresholds()) -> bool | None:
    """True if a visible wrist is within chin_hand_dist x body scale of the chin point.
    None without a head point, a body scale or a visible wrist."""
    k = np.asarray(kpts, dtype=float)
    scale = body_scale(k)
    if scale is None:
        return None
    chin = _chin_point(k, scale)
    wrists = [k[i, :2] for i in HAND_POINTS if i < len(k) and _vis(k, i, MIN_CONF)]
    if chin is None or not wrists:
        return None
    limit = thresholds.chin_hand_dist * scale
    return any(float(np.linalg.norm(w - np.asarray(chin))) <= limit for w in wrists)


def standing_pose(kpts, thresholds: BehaviourThresholds = BehaviourThresholds()) -> bool | None:
    """Seat-free standing / walking check: on some side with hip and knee visible, the thigh
    drops >= standing_thigh_min body scales and is within standing_thigh_max_angle degrees of
    vertical. Seated thighs are near horizontal; under a table the legs are usually hidden
    (-> None). None if no side has both hip and knee visible, or no body scale."""
    k = np.asarray(kpts, dtype=float)
    scale = body_scale(k)
    if scale is None or len(k) <= R_KNEE:
        return None
    usable = False
    for hip, knee in ((L_HIP, L_KNEE), (R_HIP, R_KNEE)):
        if not (_vis(k, hip, MIN_CONF) and _vis(k, knee, MIN_CONF)):
            continue
        usable = True
        dx = float(k[knee, 0] - k[hip, 0])
        dy = float(k[knee, 1] - k[hip, 1])
        drop = dy / scale
        angle = float(np.degrees(np.arctan2(abs(dx), dy)))  # 0 = straight down
        if drop >= thresholds.standing_thigh_min and angle <= thresholds.standing_thigh_max_angle:
            return True
    return False if usable else None


def face_direction(kpts) -> int | None:
    """+1 if the face points toward image right, -1 toward image left: sign of nose x minus the
    mean x of the visible ears (fallback: eyes). None if the nose or every ear/eye is hidden, no
    body scale, or |dx| < 0.1 x body scale (facing the camera or away)."""
    k = np.asarray(kpts, dtype=float)
    if not _vis(k, NOSE, MIN_CONF):
        return None
    scale = body_scale(k)
    if scale is None:
        return None
    refs = [k[i, 0] for i in (L_EAR, R_EAR) if _vis(k, i, MIN_CONF)]
    if not refs:
        refs = [k[i, 0] for i in (L_EYE, R_EYE) if _vis(k, i, MIN_CONF)]
    if not refs:
        return None
    dx = float(k[NOSE, 0] - np.mean(refs))
    if abs(dx) < 0.1 * scale:
        return None
    return 1 if dx > 0 else -1


def _peer_region(box, margin: float) -> tuple[float, float, float, float]:
    """Laptop box widened by margin x width on each side, extended above by 1.5 x height
    (where the head of someone leaning over the screen is)."""
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    return x1 - margin * w, y1 - 1.5 * h, x2 + margin * w, y2


def _in_region(pt: tuple[float, float], region) -> bool:
    x1, y1, x2, y2 = region
    return x1 <= pt[0] <= x2 and y1 <= pt[1] <= y2


def peer_flags(
    keypoints: Sequence,
    laptop_boxes: Sequence[Sequence[tuple]],
    thresholds: BehaviourThresholds = BehaviourThresholds(),
) -> list[bool]:
    """One flag per person: leaning over a same-depth neighbour's laptop.

    i's head is over j's laptop (region of `_peer_region`), not over one of i's own laptops, and
    i and j are at the same depth (`_same_depth`) -> flag i (helper) and j (helped).
    `laptop_boxes[i]` are the laptop boxes (x1, y1, x2, y2) assigned to person i. Mutual facing
    is not used here (see neighbour_sides / baselines.py).
    """
    n = len(keypoints)
    flags = [False] * n
    if n < 2:
        return flags
    ks = [np.asarray(k, dtype=float) for k in keypoints]
    heads = [head_point(k) for k in ks]
    scales = [body_scale(k) for k in ks]
    margin = thresholds.peer_laptop_margin
    boxes = [list(laptop_boxes[i]) if i < len(laptop_boxes) else [] for i in range(n)]

    for i in range(n):
        hi = heads[i]
        if hi is None:
            continue
        if any(_in_region(hi, _peer_region(b, margin)) for b in boxes[i]):
            continue  # at own screen
        for j in range(n):
            if j == i or not boxes[j]:
                continue
            if not _same_depth(hi, scales[i], heads[j], scales[j], thresholds):
                continue
            if any(_in_region(hi, _peer_region(b, margin)) for b in boxes[j]):
                flags[i] = flags[j] = True
    return flags


def _same_depth(hi, si, hj, sj, thresholds: BehaviourThresholds) -> bool:
    """Same depth / row: body scales within peer_scale_ratio of each other and head heights
    within peer_row_dy x sj. False if a head or scale is missing."""
    if hi is None or hj is None or si is None or sj is None:
        return False
    if max(si, sj) / min(si, sj) > thresholds.peer_scale_ratio:
        return False
    return abs(hi[1] - hj[1]) <= thresholds.peer_row_dy * sj


def neighbour_sides(
    keypoints: Sequence,
    thresholds: BehaviourThresholds = BehaviourThresholds(),
) -> list[set[int]]:
    """Per person, the horizontal signs (+1 image right, -1 image left) where another person's
    head is within peer_head_dist x min(scale_i, scale_j) and at the same depth
    (`_same_depth`). Persons without a head point or scale -> empty set."""
    ks = [np.asarray(k, dtype=float) for k in keypoints]
    heads = [head_point(k) for k in ks]
    scales = [body_scale(k) for k in ks]
    sides: list[set[int]] = [set() for _ in ks]
    for i, (hi, si) in enumerate(zip(heads, scales)):
        if hi is None or si is None:
            continue
        for j, (hj, sj) in enumerate(zip(heads, scales)):
            if j == i or not _same_depth(hi, si, hj, sj, thresholds):
                continue
            dx = hj[0] - hi[0]
            if dx == 0:
                continue
            if float(np.hypot(dx, hj[1] - hi[1])) <= thresholds.peer_head_dist * min(si, sj):
                sides[i].add(1 if dx > 0 else -1)
    return sides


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
