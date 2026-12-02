"""Seat map: per-student attention identified BY SEAT (no face recognition).

A seat is the expected head position of whoever sits there, clicked once on a reference frame
from the fixed camera (`python -m attention.classlevel.seatmap`). Each frame, detected heads are
matched one-to-one to seats; a seat with no head within `max_dist` pixels counts as absent.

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


@dataclass(frozen=True)
class Seat:
    id: str
    x: float
    y: float


@dataclass
class SeatMap:
    seats: list[Seat]
    image_size: tuple[int, int]  # (w, h) of the reference frame the seats were clicked on
    max_dist: float = 80.0  # pixels in the reference frame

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
        )

    def save(self, path: str | Path) -> None:
        data = {
            "image_size": list(self.image_size),
            "max_dist": self.max_dist,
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
        )


def assign_seats(head_points: Sequence[tuple[float, float]], seat_map: SeatMap) -> dict[int, str]:
    """Person index -> seat id; one-to-one, pairs farther than max_dist are dropped.

    Optimal matching via scipy if available, otherwise greedy nearest-pair first (which is
    optimal in the common case of well-separated seats).
    """
    seats = seat_map.seats
    if not head_points or not seats:
        return {}
    dist = [[math.hypot(px - s.x, py - s.y) for s in seats] for px, py in head_points]
    try:
        import numpy as np
        from scipy.optimize import linear_sum_assignment
    except ImportError:
        pairs = sorted(
            (d, i, j) for i, row in enumerate(dist) for j, d in enumerate(row) if d <= seat_map.max_dist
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
    big = seat_map.max_dist * 10 + 1e6
    rows, cols = linear_sum_assignment(np.where(cost <= seat_map.max_dist, cost, big))
    return {int(i): seats[j].id for i, j in zip(rows, cols) if cost[i, j] <= seat_map.max_dist}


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
