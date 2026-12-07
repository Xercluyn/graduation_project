"""Seating layouts for the MBTI seating experiment.

    python -m attention.classlevel.seating --roster students.csv --seats runs/seats.json \
        --section A,B --mode mbti --seed 0 --out runs/seating_next.csv

`mbti` mode applies an evidence-graded grouping rubric to each table (see docs/mbti-grouping-evidence.md):
  1. E/I mix: extraverts make up 1/3..2/3 of the table (too many extraverts -> conflict, Barry & Stewart 1997)
  2. at least one F per table (proxy for team minimum agreeableness, Bell 2007)
  3. at least one J per table (proxy for team conscientiousness, Bell 2007)
  4. S/N mixed (openness diversity; weak evidence, soft term only)
Rules 2-3 apply to tables of 3 or more. When the roster has preference strengths (e_pct..j_pct), each
letter is treated as a probability: the search minimises the expected cost, and the summary prints the
expected score and the risk that a table really fails rule 1, 2 or 3 (borderline students may flip). There are no "compatible type pairs": no evidence supports them.
`random` mode is the control condition. MBTI comes from the students' own questionnaire answers (roster.py), never from video.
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

from .roster import Probs, Student, axes, load_roster, student_probs
from .seats import SeatMap

MODES = ("mbti", "random")


def table_of(seat_id: str) -> str:
    """Table = leading letters of the seat id (A12 -> A)."""
    m = re.match(r"[A-Za-z]+", seat_id)
    if not m:
        raise ValueError(f"seat id {seat_id!r} has no table letter")
    return m.group(0)


# Rubric weights. Evidence and grades for each term: docs/mbti-grouping-evidence.md.
# The hard-ish rules (F, J present) weigh more than the soft S/N balance term.
RUBRIC_WEIGHTS = {
    "extraversion_band": 2.0,  # per person outside 1/3..2/3 extraverts
    "needs_feeling": 3.0,      # table of >=3 with no F
    "needs_judging": 3.0,      # table of >=3 with no J
    "sn_balance": 1.0,         # |count_S - n/2|
}
MIN_RULE_SIZE = 3  # F/J presence rules only make sense for tables of 3+


def _counts(members: Sequence[tuple[int, int, int, int]]) -> tuple[int, int, int, int, int]:
    """(n, E, S, T, J) counts; axes are 1 for E, S, T, J."""
    n = len(members)
    return (n, *(sum(m[a] for m in members) for a in range(4)))  # type: ignore[return-value]


def _e_excess(n: int, e: int) -> float:
    """People outside the extraversion band [n/3, 2n/3]."""
    return max(0.0, n / 3 - e, e - 2 * n / 3)


def table_rules(members: Sequence[tuple[int, int, int, int]]) -> dict[str, bool]:
    """Pass/fail per rubric rule for one table (member axes from roster.axes)."""
    n, e, s, t, j = _counts(members)
    small = n < MIN_RULE_SIZE
    return {
        "ei_mix": _e_excess(n, e) < 1e-9,
        "has_F": small or t < n,
        "has_J": small or j > 0,
        "sn_mix": n < 2 or 0 < s < n,
    }


def table_tier(members: Sequence[tuple[int, int, int, int]]) -> int:
    """Standard v1.0 tier: 1 = all rules pass, 2 = rules 1-3 pass (S/N not mixed), 3 = rule 1, 2 or 3 fails."""
    r = table_rules(members)
    if not (r["ei_mix"] and r["has_F"] and r["has_J"]):
        return 3
    return 1 if r["sn_mix"] else 2


def table_score(members: Sequence[tuple[int, int, int, int]]) -> float:
    """Standard v1.0 score in percent (0-100): how fully a table meets the rubric.

    Each rule is weighted by RUBRIC_WEIGHTS (stronger evidence -> larger weight) and earns credit 0..1:
      rule 1 E/I: 1 inside the 1/3..2/3 band, else 0
      rule 2 F / rule 3 J: 1 if present (always 1 for tables under MIN_RULE_SIZE), else 0
      rule 4 S/N: 1 - |S - n/2| / (n/2)  (1 = half S, 0 = all S or all N)
    With weights 2/3/3/1 the score agrees with the tiers: tier 1 > 88.9%, tier 2 = 88.9%, tier 3 <= 77.8%.
    It measures agreement with the standard, not a predicted probability of a "good" group.
    """
    n, e, s, t, j = _counts(members)
    if n == 0:
        return 100.0
    small = n < MIN_RULE_SIZE
    w = RUBRIC_WEIGHTS
    credit = {
        "extraversion_band": 1.0 if _e_excess(n, e) < 1e-9 else 0.0,
        "needs_feeling": 1.0 if small or t < n else 0.0,
        "needs_judging": 1.0 if small or j > 0 else 0.0,
        "sn_balance": 1.0 if n < 2 else 1 - abs(s - n / 2) / (n / 2),
    }
    return 100.0 * sum(w[k] * credit[k] for k in w) / sum(w.values())


def layout_score(assignment: dict[str, str], students: Sequence[Student]) -> float:
    """Whole-layout score in percent: table scores weighted by table size."""
    by_id = {s.student_id: s for s in students}
    tables: dict[str, list] = defaultdict(list)
    for seat, sid in assignment.items():
        tables[table_of(seat)].append(axes(by_id[sid].mbti))
    total = sum(len(m) for m in tables.values())
    if total == 0:
        return 100.0
    return sum(table_score(m) * len(m) for m in tables.values()) / total


# ---------- strength-aware (probabilistic) versions ----------
# Each member is (P(E), P(S), P(T), P(J)) from roster.student_probs; axes are assumed independent across
# students and across the four scales. With 0/1 probabilities every function equals its letter version.

def _count_dist(ps: Sequence[float]) -> list[float]:
    """Poisson-binomial: P(count == k) for k = 0..n, given each member's probability."""
    dist = [1.0]
    for p in ps:
        nxt = [0.0] * (len(dist) + 1)
        for k, q in enumerate(dist):
            nxt[k] += q * (1 - p)
            nxt[k + 1] += q * p
        dist = nxt
    return dist


def _prod(xs) -> float:
    out = 1.0
    for x in xs:
        out *= x
    return out


def _rule_probs(probs: Sequence[Probs]) -> tuple[float, float, float, list[float]]:
    """(P(rule 1 ok), P(rule 2 ok), P(rule 3 ok), S count distribution) for one table."""
    n = len(probs)
    e_dist = _count_dist([p[0] for p in probs])
    p_band = sum(q for k, q in enumerate(e_dist) if _e_excess(n, k) < 1e-9)
    if n < MIN_RULE_SIZE:
        p_f = p_j = 1.0
    else:
        p_f = 1 - _prod(p[2] for p in probs)      # not everyone is T
        p_j = 1 - _prod(1 - p[3] for p in probs)  # someone is J
    return p_band, p_f, p_j, _count_dist([p[1] for p in probs])


def table_score_expected(probs: Sequence[Probs]) -> float:
    """Expected standard score in percent, taking each student's preference strength into account."""
    n = len(probs)
    if n == 0:
        return 100.0
    p_band, p_f, p_j, s_dist = _rule_probs(probs)
    sn = 1.0 if n < 2 else sum(q * (1 - abs(k - n / 2) / (n / 2)) for k, q in enumerate(s_dist))
    w = RUBRIC_WEIGHTS
    credit = {"extraversion_band": p_band, "needs_feeling": p_f, "needs_judging": p_j, "sn_balance": sn}
    return 100.0 * sum(w[k] * credit[k] for k in w) / sum(w.values())


def table_tier3_risk(probs: Sequence[Probs]) -> float:
    """Probability (0..1) that the table actually fails rule 1, 2 or 3 (tier 3)."""
    if not probs:
        return 0.0
    p_band, p_f, p_j, _ = _rule_probs(probs)
    return min(1.0, max(0.0, 1 - p_band * p_f * p_j))


def _tables_probs(assignment: dict[str, str], students: Sequence[Student]) -> dict[str, list[Probs]]:
    by_id = {s.student_id: s for s in students}
    tables: dict[str, list[Probs]] = defaultdict(list)
    for seat, sid in assignment.items():
        tables[table_of(seat)].append(student_probs(by_id[sid]))
    return tables


def layout_score_expected(assignment: dict[str, str], students: Sequence[Student]) -> float:
    """Whole-layout expected score in percent: expected table scores weighted by table size."""
    tables = _tables_probs(assignment, students)
    total = sum(len(m) for m in tables.values())
    if total == 0:
        return 100.0
    return sum(table_score_expected(m) * len(m) for m in tables.values()) / total


def _table_cost(probs: Sequence[Probs]) -> float:
    """Expected rubric cost of one table (0 = all rules surely met, S/N balanced). Lower is better.

    Members are (P(E), P(S), P(T), P(J)); with 0/1 values this is the plain letter-based cost.
    """
    n = len(probs)
    if n == 0:
        return 0.0
    w = RUBRIC_WEIGHTS
    e_dist = _count_dist([p[0] for p in probs])
    s_dist = _count_dist([p[1] for p in probs])
    cost = (w["extraversion_band"] * sum(q * _e_excess(n, k) for k, q in enumerate(e_dist))
            + w["sn_balance"] * sum(q * abs(k - n / 2) for k, q in enumerate(s_dist)))
    if n >= MIN_RULE_SIZE:
        cost += w["needs_feeling"] * _prod(p[2] for p in probs)
        cost += w["needs_judging"] * _prod(1 - p[3] for p in probs)
    return cost


def imbalance(assignment: dict[str, str], students: Sequence[Student]) -> float:
    """Sum of the (expected) rubric cost over tables (see _table_cost). Lower is better."""
    return sum(_table_cost(m) for m in _tables_probs(assignment, students).values())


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
    ax = {s.student_id: student_probs(s) for s in students}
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
    probs = _tables_probs(assignment, students)
    lines = []
    for t in sorted(tables):
        m = tables[t]
        n, e, s_, th, j = _counts(m)
        rules = "  ".join(f"{k}={'ok' if v else 'FAIL'}" for k, v in table_rules(m).items())
        lines.append(f"  table {t}: n={n:2d}  E={e} S={s_} T={th} J={j}  {rules}  tier={table_tier(m)}"
                     f"  score={table_score(m):.0f}%  expected~{table_score_expected(probs[t]):.0f}%"
                     f"  risk(tier3)={table_tier3_risk(probs[t]):.0%}")
    return lines


GROUP_SIZE = (4, 6)  # the rubric is meant for small work groups; at 10 almost any mix passes


def group_size_warnings(seat_ids: Sequence[str], assignment: dict[str, str] | None = None,
                        size: tuple[int, int] = GROUP_SIZE) -> list[str]:
    """Warnings for groups (seat-id letters) whose seat count, or seated-student count, is outside `size`."""
    lo, hi = size
    seats_per: dict[str, int] = defaultdict(int)
    for s in seat_ids:
        seats_per[table_of(s)] += 1
    warnings = []
    for t in sorted(seats_per):
        n = seats_per[t]
        if not lo <= n <= hi:
            warnings.append(f"group {t} has {n} seats; groups of {lo}-{hi} work best "
                            f"(split or merge them with seatmap.py)")
        elif assignment is not None:
            k = sum(1 for seat in assignment if table_of(seat) == t)
            if k < lo:
                warnings.append(f"group {t} has only {k} seated students (fewer than {lo})")
    return warnings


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
    base_score = statistics.mean(
        layout_score(assign(students, seat_ids, "random", s), students) for s in range(100))
    base_exp = statistics.mean(
        layout_score_expected(assign(students, seat_ids, "random", s), students) for s in range(100))
    print(f"standard score {layout_score(assignment, students):.0f}% (random seating mean {base_score:.0f}%)")
    print(f"expected score with preference strengths {layout_score_expected(assignment, students):.0f}%"
          f" (random seating mean {base_exp:.0f}%)")
    print(f"imbalance {imbalance(assignment, students):.2f} (random baseline mean {baseline:.2f})")
    for w in group_size_warnings(seat_ids, assignment):
        print(f"warning: {w}")
    print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
