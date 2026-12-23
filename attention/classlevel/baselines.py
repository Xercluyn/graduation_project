"""Per-person baselines for the 2026-12-21 behaviour flags (approved by the user 2026-12-21).

Frame-level rules misfired on a live-class video (peer 9-62% on students working alone, leaning
back up to 89%, out of seat 54% at one seat): posture and camera angle differ per seat, so a fixed
threshold reads one student's normal posture as a behaviour. Here each flag is judged against the
person's OWN usual pose over the run (one key = one seat, or one in-memory tracker id):

  peer          frame-level lean over a same-depth neighbour's laptop (`peer_lean`), OR a turn
                toward a neighbour: the face points sideways, away from the person's usual
                direction, toward a side where a same-depth neighbour sits (`neighbour_sides`).
                The usual direction needs >= min_frames frames with a known face direction.
                A pair across a table that always face each other is their usual pose -> no peer.
  leaning_back  head height >= own median head height + lean_delta (needs >= min_frames values).
  out_of_seat   seat-free standing pose, OR the head risen >= stand_rise body scales above the
                person's own median head y (needs >= min_frames values). Replaces the seat
                reference for out_of_seat (the seat-based `standing` columns are unchanged).

Untracked persons (no key): peer = peer_lean, leaning_back = None, out_of_seat = standing pose.
Pure functions, numpy only; nothing is written. Defaults are untuned.
"""

from __future__ import annotations

import dataclasses
from collections import Counter
from dataclasses import dataclass
from typing import Sequence

import numpy as np

from .episodes import PersonFrame


@dataclass(frozen=True)
class BaselineThresholds:
    min_frames: int = 20  # known values needed before a baseline is trusted
    lean_delta: float = 0.3  # body scales above the own median head height
    stand_rise: float = 1.5  # body scales of head rise above the own median head y


def _median(values) -> float | None:
    vals = [v for v in values if v is not None]
    return float(np.median(vals)) if vals else None


def usual_direction(frames: Sequence[PersonFrame], min_frames: int) -> int | None:
    """Most common known face direction, or None with fewer than min_frames known values
    (ties -> None: no usual side)."""
    dirs = [f.face_dir for f in frames if f.face_dir is not None]
    if len(dirs) < min_frames:
        return None
    common = Counter(dirs).most_common()
    if len(common) > 1 and common[0][1] == common[1][1]:
        return None
    return common[0][0]


def untracked_frame(f: PersonFrame) -> PersonFrame:
    """Flags for a person without a key (no baseline possible)."""
    return dataclasses.replace(f, peer=bool(f.peer_lean), leaning_back=None,
                               out_of_seat=f.standing_pose is True)


def apply_baselines(frames: Sequence[PersonFrame],
                    th: BaselineThresholds = BaselineThresholds()) -> list[PersonFrame]:
    """Frames of ONE key with peer / leaning_back / out_of_seat recomputed against the key's own
    baselines (see the module docstring). Other fields are unchanged."""
    usual = usual_direction(frames, th.min_frames)
    heights = [f.head_height for f in frames if f.head_height is not None]
    med_height = _median(heights) if len(heights) >= th.min_frames else None
    ys = [f.head_y for f in frames if f.head_y is not None]
    med_y = _median(ys) if len(ys) >= th.min_frames else None

    out = []
    for f in frames:
        turn = (usual is not None and f.face_dir is not None and f.face_dir != usual
                and f.face_dir in f.neighbour_sides)
        lean = (None if med_height is None or f.head_height is None
                else f.head_height >= med_height + th.lean_delta)
        rise = (med_y is not None and f.head_y is not None and f.scale is not None
                and f.scale > 0 and (med_y - f.head_y) / f.scale >= th.stand_rise)
        out.append(dataclasses.replace(
            f, peer=bool(f.peer_lean) or turn, leaning_back=lean,
            out_of_seat=f.standing_pose is True or rise))
    return out
