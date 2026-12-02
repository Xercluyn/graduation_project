"""Seating layouts for the MBTI seating experiment.

    python -m attention.classlevel.seating --roster students.csv --seats runs/seats.json \
        --section A,B --mode mbti --seed 0 --out runs/seating_next.csv

`mbti` mode balances every MBTI axis (E/I, S/N, T/F, J/P) inside each table; `random` mode is the
control condition. MBTI comes from the students' own questionnaire answers (roster.py), never from video.
The output `seat_id,student_id` CSV is the per-lesson "names" file used by the report
(`seats.load_names`), with pseudonymous ids instead of names.
"""

from __future__ import annotations

import argparse
import csv
import random
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Sequence

from .roster import Student, axes, load_roster
from .seats import SeatMap

MODES = ("mbti", "random")


def table_of(seat_id: str) -> str:
    """Table = leading letters of the seat id (A12 -> A)."""
    m = re.match(r"[A-Za-z]+", seat_id)
    if not m:
        raise ValueError(f"seat id {seat_id!r} has no table letter")
    return m.group(0)


def _table_cost(members: Sequence[tuple[int, int, int, int]]) -> float:
    """sum over axes of n * |share_of_1 - 0.5| == |count_of_1 - n/2|."""
    n = len(members)
    if n == 0:
        return 0.0
    return sum(abs(sum(m[a] for m in members) - n / 2) for a in range(4))


def imbalance(assignment: dict[str, str], students: Sequence[Student]) -> float:
    """Sum over tables and the 4 axes of |share_of_1 - 0.5|, weighted by table size. Lower is better."""
    by_id = {s.student_id: s for s in students}
    tables: dict[str, list] = defaultdict(list)
    for seat, sid in assignment.items():
        tables[table_of(seat)].append(axes(by_id[sid].mbti))
    return sum(_table_cost(m) for m in tables.values())


def _random_slots(students: Sequence[Student], seat_ids: Sequence[str], seed: int) -> list[str | None]:
    """Occupant (student id or None) per seat, in seat_ids order."""
    if len(students) > len(seat_ids):
        raise ValueError(f"{len(students)} students but only {len(seat_ids)} seats")
    if len(set(seat_ids)) != len(seat_ids):
        raise ValueError("duplicate seat ids")
    occupants: list[str | None] = [s.student_id for s in students]
    occupants += [None] * (len(seat_ids) - len(students))
    random.Random(seed).shuffle(occupants)
    return occupants


def _local_search(seat_ids: Sequence[str], slots: list[str | None], students: Sequence[Student]) -> None:
    """First-improvement swaps between seats of different tables until none helps (in place)."""
    ax = {s.student_id: axes(s.mbti) for s in students}
    tables = [table_of(s) for s in seat_ids]
    members: dict[str, list[int]] = defaultdict(list)  # table -> slot indices
    for i, t in enumerate(tables):
        members[t].append(i)

    def cost(table: str) -> float:
        return _table_cost([ax[slots[i]] for i in members[table] if slots[i] is not None])

    improved = True
    while improved:
        improved = False
        for i in range(len(slots)):
            for j in range(i + 1, len(slots)):
                ti, tj = tables[i], tables[j]
                if ti == tj or slots[i] == slots[j]:  # same table, or both empty
                    continue
                before = cost(ti) + cost(tj)
                slots[i], slots[j] = slots[j], slots[i]
                if cost(ti) + cost(tj) < before - 1e-9:
                    improved = True
                else:
                    slots[i], slots[j] = slots[j], slots[i]


def assign(students: Sequence[Student], seat_ids: Sequence[str], mode: str = "mbti",
           seed: int = 0) -> dict[str, str]:
    """seat_id -> student_id. Every student seated once; extra seats stay empty."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    slots = _random_slots(students, seat_ids, seed)
    if mode == "mbti":
        _local_search(seat_ids, slots, students)
    return {seat: sid for seat, sid in zip(seat_ids, slots) if sid is not None}


def write_seating(assignment: dict[str, str], path: str | Path) -> None:
    """`seat_id,student_id` CSV, readable by seats.load_names."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["seat_id", "student_id"])
        for seat in sorted(assignment, key=lambda s: (table_of(s), len(s), s)):
            w.writerow([seat, assignment[seat]])


def table_summary(assignment: dict[str, str], students: Sequence[Student]) -> list[str]:
    by_id = {s.student_id: s for s in students}
    tables: dict[str, list] = defaultdict(list)
    for seat, sid in assignment.items():
        tables[table_of(seat)].append(axes(by_id[sid].mbti))
    lines = []
    for t in sorted(tables):
        m = tables[t]
        counts = [sum(x[a] for x in m) for a in range(4)]
        lines.append(f"  table {t}: n={len(m):2d}  E={counts[0]} S={counts[1]} T={counts[2]} J={counts[3]}")
    return lines


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--roster", type=Path, required=True, help="students.csv: student_id,mbti,consent")
    p.add_argument("--seats", type=Path, required=True, help="seat map JSON (seatmap.py)")
    p.add_argument("--section", required=True, help="tables in this section, e.g. A,B")
    p.add_argument("--mode", choices=MODES, default="mbti")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path, required=True, help="seating CSV for the next lesson")
    args = p.parse_args(argv)

    section = {t.strip().upper() for t in args.section.split(",") if t.strip()}
    seat_ids = [s for s in SeatMap.load(args.seats).ids if table_of(s).upper() in section]
    if not seat_ids:
        print(f"No seats in tables {sorted(section)}.")
        return 1
    students = load_roster(args.roster)
    try:
        assignment = assign(students, seat_ids, args.mode, args.seed)
    except ValueError as exc:
        print(exc)
        return 1
    write_seating(assignment, args.out)

    baseline = statistics.mean(
        imbalance(assign(students, seat_ids, "random", s), students) for s in range(100))
    print(f"{len(students)} consenting students -> {len(seat_ids)} seats in {sorted(section)} ({args.mode})")
    print("\n".join(table_summary(assignment, students)))
    print(f"imbalance {imbalance(assignment, students):.2f} (random baseline mean {baseline:.2f})")
    print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
