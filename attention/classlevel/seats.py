"""Seat map: per-student attention identified BY SEAT (no face recognition).

A seat is the expected head position of whoever sits there, clicked once on a reference frame
from the fixed camera (`python -m attention.classlevel.seatmap`). Each frame, detected heads are
matched one-to-one to seats; a seat with no head within the match radius counts as absent.

Match radius per person = max(max_dist, radius_widths * person box width). A fixed pixel radius
was too tight for a student near the camera: in the 2026-12-16 back-view self-test (2560x1440,
max_dist 80) the head of a seated student using a laptop / writing / phone sat 80-125 px from the
clicked seat while the box was ~500 px wide, so the seat was matched in only ~10% of protocol
frames. 0.6 box widths matched 81-97% of present frames there, with no other head inside the radius.

Names live in a separate `seat_id,name` CSV that lists ONLY students who consented to per-student
analysis. Names are joined at report time and never written into the per-seat results CSV.
Per-student data requires the students' informed consent.
"""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


RADIUS_WIDTHS = 0.6


@dataclass(frozen=True)
class Seat:
    id: str
    x: float
    y: float


@dataclass
class SeatMap:
    seats: list[Seat]
    image_size: tuple[int, int]  # (w, h) of the reference frame the seats were clicked on
    max_dist: float = 80.0  # pixels in the reference frame (minimum match radius)
    radius_widths: float = RADIUS_WIDTHS  # match radius in person box widths (0 = fixed max_dist)

    def __post_init__(self) -> None:
        ids = [s.id for s in self.seats]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate seat ids in seat map.")

    @property
    def ids(self) -> list[str]:
        return [s.id for s in self.seats]

    def scaled(self, frame_size: tuple[int, int]) -> "SeatMap":
        """Seat map for a frame of size (w, h); positions and max_dist scale with the frame."""
        w0, h0 = self.image_size
        w, h = frame_size
        if (w, h) == (w0, h0):
            return self
        sx, sy = w / w0, h / h0
        return SeatMap(
            [Seat(s.id, s.x * sx, s.y * sy) for s in self.seats],
            (int(w), int(h)),
            self.max_dist * math.sqrt(sx * sy),
            self.radius_widths,
        )

    def save(self, path: str | Path) -> None:
        data = {
            "image_size": list(self.image_size),
            "max_dist": self.max_dist,
            "radius_widths": self.radius_widths,
            "seats": [{"id": s.id, "x": round(s.x, 1), "y": round(s.y, 1)} for s in self.seats],
        }
        Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "SeatMap":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            [Seat(str(s["id"]), float(s["x"]), float(s["y"])) for s in data["seats"]],
            (int(data["image_size"][0]), int(data["image_size"][1])),
            float(data.get("max_dist", 80.0)),
            float(data.get("radius_widths", RADIUS_WIDTHS)),  # absent in older seat maps
        )

    def radius(self, width: float | None) -> float:
        """Match radius for a person whose box is `width` pixels wide (None: max_dist)."""
        if width is None or self.radius_widths <= 0:
            return self.max_dist
        return max(self.max_dist, self.radius_widths * float(width))


def assign_seats(
    head_points: Sequence[tuple[float, float]],
    seat_map: SeatMap,
    widths: Sequence[float] | None = None,
) -> dict[int, str]:
    """Person index -> seat id; one-to-one, pairs farther than the match radius are dropped.

    `widths` are the person box widths (scale the radius, see `SeatMap.radius`); without them the
    radius is max_dist. Optimal matching via scipy if available, otherwise greedy nearest-pair
    first (which is optimal in the common case of well-separated seats).
    """
    seats = seat_map.seats
    if not head_points or not seats:
        return {}
    radii = [seat_map.radius(None if widths is None else widths[i]) for i in range(len(head_points))]
    dist = [[math.hypot(px - s.x, py - s.y) for s in seats] for px, py in head_points]
    ok = [[d <= radii[i] for d in row] for i, row in enumerate(dist)]
    try:
        import numpy as np
        from scipy.optimize import linear_sum_assignment
    except ImportError:
        pairs = sorted(
            (d, i, j) for i, row in enumerate(dist) for j, d in enumerate(row) if ok[i][j]
        )
        used_p, used_s, out = set(), set(), {}
        for d, i, j in pairs:
            if i in used_p or j in used_s:
                continue
            used_p.add(i)
            used_s.add(j)
            out[i] = seats[j].id
        return out
    cost = np.array(dist)
    allowed = np.array(ok)
    big = float(cost.max()) * 10 + 1e6
    rows, cols = linear_sum_assignment(np.where(allowed, cost, big))
    return {int(i): seats[j].id for i, j in zip(rows, cols) if allowed[i, j]}


def person_head_point(person) -> tuple[float, float]:
    """Head point used for seat matching: nose, else mean of visible ears/eyes (the back view
    usually hides the nose), else the detector's box-based fallback (`Person.head_point`)."""
    from .behaviour import head_point

    return head_point(person.keypoints) or person.head_point()


def assign_persons(persons: Sequence, seat_map: SeatMap) -> dict[int, str]:
    """`assign_seats` for detected persons (`sideview.detect.Person`): head point from
    `person_head_point`, match radius scaled by each person's box width."""
    return assign_seats(
        [person_head_point(p) for p in persons],
        seat_map,
        [p.box[2] - p.box[0] for p in persons],
    )


def load_names(path: str | Path) -> dict[str, str]:
    """`seat_id,name` CSV (consenting students only). A first row `seat_id,name` is a header."""
    names: dict[str, str] = {}
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        for n, row in enumerate(csv.reader(fh), start=1):
            if not row or not "".join(row).strip() or row[0].lstrip().startswith("#"):
                continue
            if n == 1 and row[0].strip().lower() in ("seat", "seat_id", "id"):
                continue
            if len(row) < 2 or not row[1].strip():
                raise ValueError(f"{path}:{n}: expected seat_id,name")
            names[row[0].strip()] = ",".join(row[1:]).strip()
    return names
