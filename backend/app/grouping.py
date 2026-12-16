"""Evidence-based grouping: a thin wrapper around attention.classlevel.roster / seating (no rewrite).

1. Registered students' 1-7 trait means x 2 -> the library's 2-14 TIPI-J scale, in roster.TRAITS order;
   roster.class_probs over the whole class at once (high/low is relative to the class median).
2. n_groups = ceil(N / k) with sizes differing by at most one; seat ids A1.., B1.., ..., Z1.., AA1.., ...
3. seating.assign(..., "traits", seed) searches the layout; seating.export_groups gives per-group
   score / tier / expected / risk_tier3 and the pseudonymous groups.json body.
4. The teacher-facing record maps the pseudonymous ids back to names and scores; groups.json keeps only
   seats and pseudonymous ids.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Optional, Sequence

from attention.classlevel import roster, seating

from .schemas import TRAIT_KEYS

SCALE = 2.0  # front end: mean of two items (1..7); library: sum of two items (2..14)
SECTION = "treatment"


def group_letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA, 27 -> AB, ... (spreadsheet-style column letters)."""
    if index < 0:
        raise ValueError("index must be >= 0")
    n, out = index + 1, ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        out = chr(ord("A") + r) + out
    return out


def group_sizes(n: int, k: int) -> list[int]:
    """ceil(n / k) groups whose sizes differ by at most one, larger groups first (16, 5 -> 4,4,4,4)."""
    if n <= 0:
        return []
    if k <= 0:
        raise ValueError("group size must be positive")
    g = math.ceil(n / k)
    base, extra = divmod(n, g)
    return [base + 1] * extra + [base] * (g - extra)


def seat_plan(n: int, k: int) -> list[tuple[str, list[str]]]:
    """[(letter, [seat ids])] in letter order, e.g. [("A", ["A1", "A2", "A3"]), ("B", [...])]."""
    plan = []
    for i, size in enumerate(group_sizes(n, k)):
        letter = group_letter(i)
        plan.append((letter, [f"{letter}{j}" for j in range(1, size + 1)]))
    return plan


def student_traits(scores: dict[str, float]) -> roster.Traits:
    """Front-end scores {E,A,C,N,O} (1..7) -> library traits (2..14) in roster.TRAITS order."""
    return tuple(float(scores[k]) * SCALE for k in TRAIT_KEYS)  # type: ignore[return-value]


def build_grouping(pool: Sequence[dict[str, Any]], group_size: int, *, now: Optional[datetime] = None,
                   record_id: Optional[str] = None, layout_id: Optional[str] = None,
                   seed: Optional[int] = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """(teacher-facing record, groups.json body) for `pool` = [{id, name, pseudo_id, scores}].

    `now` should be an aware local time (default: now); ids default to hist-<ms> / layout-<local time>.
    """
    if len(pool) < 2:
        raise ValueError("need at least 2 students")
    now = now or datetime.now().astimezone()
    ms = int(now.timestamp() * 1000)
    record_id = record_id or f"hist-{ms}"
    layout_id = layout_id or now.strftime("layout-%Y%m%d-%H%M%S")
    seed = ms if seed is None else seed

    traits = [student_traits(p["scores"]) for p in pool]
    probs = roster.class_probs(traits)  # once, over the whole class
    students = [roster.Student(p["pseudo_id"], pr, t) for p, pr, t in zip(pool, probs, traits)]
    by_pseudo = {p["pseudo_id"]: p for p in pool}

    plan = seat_plan(len(pool), group_size)
    seat_ids = [s for _, seats in plan for s in seats]
    assignment = seating.assign(students, seat_ids, "traits", seed)
    export = seating.export_groups(assignment, students, {letter: SECTION for letter, _ in plan},
                                   layout_id=layout_id, created=now.isoformat(timespec="seconds"))
    seating.validate_groups(export)

    groups = []
    for letter, _ in plan:  # letter order A..Z, AA.. (export's keys are sorted as strings)
        info = export["groups"][letter]
        members = []
        for m in info["members"]:
            p = by_pseudo[m["student_id"]]
            members.append({"id": p["id"], "name": p["name"], "scores": dict(p["scores"])})
        groups.append({
            "name": f"グループ{letter}",
            "letter": letter,
            "tier": info["tier"],
            "score": info["score"],
            "expected": info["expected"],
            "risk_tier3": info["risk_tier3"],
            "members": members,
        })
    record = {
        "id": record_id,
        "createdAt": now.strftime("%Y/%m/%d %H:%M"),
        "groupSize": int(group_size),
        "memberCount": len(pool),
        "layoutId": layout_id,
        "groups": groups,
    }
    return record, export
