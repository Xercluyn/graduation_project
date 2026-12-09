"""Seating layouts for the Big Five grouping experiment.

    python -m attention.classlevel.seating --roster students.csv --seats runs/seats.json \
        --section A,B --mode traits --seed 0 --out runs/seating_next.csv

`traits` mode applies an evidence-graded grouping rubric to each group (see docs/grouping-evidence.md).
"High" / "low" are relative to the class median of the TIPI-J trait scores (roster.py):
  1. e_mix: high-extraversion members make up 1/3..2/3 of the group (Barry & Stewart 1997)
  2. has_high_A: at least one high-agreeableness member (team minimum agreeableness, Bell 2007)
  3. has_high_C: at least one high-conscientiousness member (team conscientiousness, Bell 2007)
  4. o_mix: openness mixed (openness diversity; weak evidence, soft term only)
Rules 2-3 apply to groups of 3 or more. Each student's "high" is a probability (scores near the median are
uncertain): the search minimises the expected cost, and the summary prints the expected score and the risk
that a group really fails rule 1, 2 or 3. There are no "compatible personality pairs": no evidence supports them.
`random` mode is the control condition. Scores come from the students' own questionnaire answers, never from video.
The output `seat_id,student_id` CSV is the per-lesson "names" file used by the report
(`seats.load_names`), with pseudonymous ids instead of names.

`--groups-out groups.json` also writes (or extends) the layout file handed to the classroom laptop
(docs/architecture.md): per group its section, size, standard score/tier, expected score, tier-3 risk and
members (seat + pseudonymous student_id). No trait scores or probabilities are written. Run once for the
treatment section (`--mode traits`) and once for the control section (`--mode random`) with the same file.

This module and roster.py / seats.py use only the standard library, so the web back end can import them
(`pip install` the repo without the `cv` extra).
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from .roster import Probs, Student, flags, load_roster, student_probs
from .seats import SeatMap

MODES = ("traits", "random")
SECTIONS = ("treatment", "control")
STANDARD_VERSION = "v1.0"
MODE_SECTION = {"traits": "treatment", "random": "control"}


def table_of(seat_id: str) -> str:
    """Table = leading letters of the seat id (A12 -> A)."""
    m = re.match(r"[A-Za-z]+", seat_id)
    if not m:
        raise ValueError(f"seat id {seat_id!r} has no table letter")
    return m.group(0)


# Rubric weights. Evidence and grades for each term: docs/grouping-evidence.md.
# The hard-ish rules (high A / high C present) weigh more than the soft openness term.
RUBRIC_WEIGHTS = {
    "extraversion_band": 2.0,    # per person outside 1/3..2/3 high-extraversion members
    "needs_agreeable": 3.0,      # group of >=3 with no high-agreeableness member
    "needs_conscientious": 3.0,  # group of >=3 with no high-conscientiousness member
    "openness_mix": 1.0,         # |count_lowO - n/2|
}
MIN_RULE_SIZE = 3  # presence rules only make sense for groups of 3+

# Members are 4-tuples in roster.Probs slot order: (high E, low O, low A, high C), as 0/1 flags
# (roster.flags) or as probabilities.


def _counts(members: Sequence[tuple[int, int, int, int]]) -> tuple[int, int, int, int, int]:
    """(n, high E, low O, low A, high C) counts from 0/1 flags."""
    n = len(members)
    return (n, *(sum(m[a] for m in members) for a in range(4)))  # type: ignore[return-value]


def _e_excess(n: int, e: int) -> float:
    """People outside the extraversion band [n/3, 2n/3]."""
    return max(0.0, n / 3 - e, e - 2 * n / 3)


def table_rules(members: Sequence[tuple[int, int, int, int]]) -> dict[str, bool]:
    """Pass/fail per rubric rule for one group (member flags from roster.flags)."""
    n, e, s, t, j = _counts(members)
    small = n < MIN_RULE_SIZE
    return {
        "e_mix": _e_excess(n, e) < 1e-9,
        "has_high_A": small or t < n,
        "has_high_C": small or j > 0,
        "o_mix": n < 2 or 0 < s < n,
    }


def table_tier(members: Sequence[tuple[int, int, int, int]]) -> int:
    """Standard tier: 1 = all rules pass, 2 = rules 1-3 pass (openness not mixed), 3 = rule 1, 2 or 3 fails."""
    r = table_rules(members)
    if not (r["e_mix"] and r["has_high_A"] and r["has_high_C"]):
        return 3
    return 1 if r["o_mix"] else 2


def table_score(members: Sequence[tuple[int, int, int, int]]) -> float:
    """Standard score in percent (0-100): how fully a group meets the rubric.

    Each rule is weighted by RUBRIC_WEIGHTS (stronger evidence -> larger weight) and earns credit 0..1:
      rule 1 extraversion: 1 inside the 1/3..2/3 band, else 0
      rule 2 high A / rule 3 high C: 1 if present (always 1 for groups under MIN_RULE_SIZE), else 0
      rule 4 openness: 1 - |lowO - n/2| / (n/2)  (1 = half low, 0 = all low or all high)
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
        "needs_agreeable": 1.0 if small or t < n else 0.0,
        "needs_conscientious": 1.0 if small or j > 0 else 0.0,
        "openness_mix": 1.0 if n < 2 else 1 - abs(s - n / 2) / (n / 2),
    }
    return 100.0 * sum(w[k] * credit[k] for k in w) / sum(w.values())


def layout_score(assignment: dict[str, str], students: Sequence[Student]) -> float:
    """Whole-layout score in percent: table scores weighted by table size."""
    by_id = {s.student_id: s for s in students}
    tables: dict[str, list] = defaultdict(list)
    for seat, sid in assignment.items():
        tables[table_of(seat)].append(flags(student_probs(by_id[sid])))
    total = sum(len(m) for m in tables.values())
    if total == 0:
        return 100.0
    return sum(table_score(m) * len(m) for m in tables.values()) / total


# ---------- strength-aware (probabilistic) versions ----------
# Each member is (P(high E), P(low O), P(low A), P(high C)) from roster.student_probs; assumed independent
# across students and across the four traits. With 0/1 probabilities every function equals its flag version.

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
        p_f = 1 - _prod(p[2] for p in probs)      # not everyone is low A
        p_j = 1 - _prod(1 - p[3] for p in probs)  # someone is high C
    return p_band, p_f, p_j, _count_dist([p[1] for p in probs])


def table_score_expected(probs: Sequence[Probs]) -> float:
    """Expected standard score in percent, taking each student's uncertainty (score near median) into account."""
    n = len(probs)
    if n == 0:
        return 100.0
    p_band, p_f, p_j, s_dist = _rule_probs(probs)
    sn = 1.0 if n < 2 else sum(q * (1 - abs(k - n / 2) / (n / 2)) for k, q in enumerate(s_dist))
    w = RUBRIC_WEIGHTS
    credit = {"extraversion_band": p_band, "needs_agreeable": p_f, "needs_conscientious": p_j, "openness_mix": sn}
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

    Members are (P(high E), P(low O), P(low A), P(high C)); with 0/1 values this is the plain flag cost.
    """
    n = len(probs)
    if n == 0:
        return 0.0
    w = RUBRIC_WEIGHTS
    e_dist = _count_dist([p[0] for p in probs])
    s_dist = _count_dist([p[1] for p in probs])
    cost = (w["extraversion_band"] * sum(q * _e_excess(n, k) for k, q in enumerate(e_dist))
            + w["openness_mix"] * sum(q * abs(k - n / 2) for k, q in enumerate(s_dist)))
    if n >= MIN_RULE_SIZE:
        cost += w["needs_agreeable"] * _prod(p[2] for p in probs)
        cost += w["needs_conscientious"] * _prod(1 - p[3] for p in probs)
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


def assign(students: Sequence[Student], seat_ids: Sequence[str], mode: str = "traits",
           seed: int = 0) -> dict[str, str]:
    """seat_id -> student_id. Every student seated once; extra seats stay empty."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    slots = _random_slots(students, seat_ids, seed)
    if mode == "traits":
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
        tables[table_of(seat)].append(flags(student_probs(by_id[sid])))
    probs = _tables_probs(assignment, students)
    lines = []
    for t in sorted(tables):
        m = tables[t]
        n, e, lo_o, lo_a, c = _counts(m)
        rules = "  ".join(f"{k}={'ok' if v else 'FAIL'}" for k, v in table_rules(m).items())
        lines.append(f"  group {t}: n={n:2d}  highE={e} highA={n - lo_a} highC={c} highO={n - lo_o}"
                     f"  {rules}  tier={table_tier(m)}"
                     f"  score={table_score(m):.0f}%  expected~{table_score_expected(probs[t]):.0f}%"
                     f"  risk(tier3)={table_tier3_risk(probs[t]):.0%}")
    return lines


# ---------- groups.json (web back end -> classroom laptop) ----------

GROUP_KEYS = ("section", "size", "score", "tier", "expected", "risk_tier3", "members")
MEMBER_KEYS = ("seat", "student_id")


def export_groups(assignment: dict[str, str], students: Sequence[Student], sections: dict[str, str],
                  layout_id: str | None = None, created: str | None = None) -> dict:
    """groups.json content for a seating layout (docs/architecture.md).

    assignment: seat_id -> pseudonymous student_id; sections: group letter -> "treatment" | "control".
    score / expected are fractions 0..1 (the CLI prints them in %), risk_tier3 is a probability.
    Only pseudonymous ids and group-level numbers are written: no trait scores or probabilities.
    """
    by_id = {s.student_id: s for s in students}
    missing = sorted({sid for sid in assignment.values() if sid not in by_id})
    if missing:
        raise ValueError(f"students not in the roster: {missing}")
    sec = {k.upper(): v for k, v in sections.items()}
    members: dict[str, list[str]] = defaultdict(list)
    for seat in assignment:
        members[table_of(seat).upper()].append(seat)
    groups = {}
    for g in sorted(members):
        if g not in sec:
            raise ValueError(f"group {g} has no section (give treatment or control)")
        if sec[g] not in SECTIONS:
            raise ValueError(f"group {g}: section must be one of {SECTIONS}, got {sec[g]!r}")
        seats = sorted(members[g], key=lambda s: (len(s), s))
        probs = [student_probs(by_id[assignment[s]]) for s in seats]
        fl = [flags(p) for p in probs]
        groups[g] = {
            "section": sec[g],
            "size": len(seats),
            "score": round(table_score(fl) / 100, 4),
            "tier": table_tier(fl),
            "expected": round(table_score_expected(probs) / 100, 4),
            "risk_tier3": round(table_tier3_risk(probs), 4),
            "members": [{"seat": s, "student_id": assignment[s]} for s in seats],
        }
    now = datetime.now(timezone.utc)
    return {
        "standard": STANDARD_VERSION,
        "layout_id": layout_id or now.strftime("layout-%Y%m%d-%H%M%S"),
        "created": created or now.isoformat(timespec="seconds"),
        "groups": groups,
    }


def validate_groups(data: dict) -> dict:
    """Check a groups.json structure; returns it unchanged or raises ValueError."""
    if not isinstance(data, dict):
        raise ValueError("groups.json must be a JSON object")
    for k in ("standard", "layout_id", "created", "groups"):
        if k not in data:
            raise ValueError(f"groups.json: missing {k!r}")
    groups = data["groups"]
    if not isinstance(groups, dict) or not groups:
        raise ValueError("groups.json: 'groups' must be a non-empty object")
    seen_seats: set[str] = set()
    seen_ids: set[str] = set()
    for g, info in groups.items():
        where = f"groups.json group {g}"
        if not re.fullmatch(r"[A-Za-z]+", g):
            raise ValueError(f"{where}: group key must be letters (the seat-map letter)")
        if not isinstance(info, dict):
            raise ValueError(f"{where}: must be an object")
        extra = set(info) - set(GROUP_KEYS)
        if extra:
            raise ValueError(f"{where}: unexpected keys {sorted(extra)} (no trait data allowed)")
        for k in GROUP_KEYS:
            if k not in info:
                raise ValueError(f"{where}: missing {k!r}")
        if info["section"] not in SECTIONS:
            raise ValueError(f"{where}: section must be one of {SECTIONS}")
        if info["tier"] not in (1, 2, 3):
            raise ValueError(f"{where}: tier must be 1, 2 or 3")
        for k in ("score", "expected", "risk_tier3"):
            v = info[k]
            if not isinstance(v, (int, float)) or not 0 <= v <= 1:
                raise ValueError(f"{where}: {k} must be a number in 0..1")
        mem = info["members"]
        if not isinstance(mem, list):
            raise ValueError(f"{where}: members must be a list")
        if info["size"] != len(mem):
            raise ValueError(f"{where}: size {info['size']} != {len(mem)} members")
        for m in mem:
            if not isinstance(m, dict) or set(m) != set(MEMBER_KEYS):
                raise ValueError(f"{where}: each member must be exactly {{seat, student_id}}")
            seat, sid = str(m["seat"]), str(m["student_id"])
            if table_of(seat).upper() != g.upper():
                raise ValueError(f"{where}: seat {seat} does not belong to group {g}")
            if seat in seen_seats:
                raise ValueError(f"groups.json: seat {seat} listed twice")
            if sid in seen_ids:
                raise ValueError(f"groups.json: student_id {sid} listed twice")
            seen_seats.add(seat)
            seen_ids.add(sid)
    return data


def write_groups_json(data: dict, path: str | Path) -> None:
    validate_groups(data)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def load_groups_json(path: str | Path) -> dict:
    return validate_groups(json.loads(Path(path).read_text(encoding="utf-8")))


def merge_groups(old: dict, new: dict) -> dict:
    """Add/replace `new`'s groups in `old` (same layout); keeps old's layout_id."""
    groups = dict(old["groups"])
    groups.update(new["groups"])
    return validate_groups({**old, "created": new["created"], "groups": groups})


def groups_sections(data: dict) -> dict[str, list[str]]:
    """{"treatment": [letters], "control": [letters]} from a groups.json structure."""
    out: dict[str, list[str]] = {s: [] for s in SECTIONS}
    for g, info in sorted(data["groups"].items()):
        out[info["section"]].append(g.upper())
    return out


def groups_seating(data: dict) -> dict[str, str]:
    """seat_id -> student_id from a groups.json structure."""
    return {m["seat"]: m["student_id"] for info in data["groups"].values() for m in info["members"]}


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
    p.add_argument("--roster", type=Path, required=True,
                   help="students.csv: student_id,consent + TIPI-J trait scores or tipi1..tipi10")
    p.add_argument("--seats", type=Path, required=True, help="seat map JSON (seatmap.py)")
    p.add_argument("--section", required=True, help="tables in this section, e.g. A,B")
    p.add_argument("--mode", choices=MODES, default="traits")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path, required=True, help="seating CSV for the next lesson")
    p.add_argument("--groups-out", type=Path,
                   help="write/extend groups.json for the laptop (section: traits -> treatment, random -> control)")
    p.add_argument("--layout-id", help="layout id for a new groups.json (default: layout-<UTC time>)")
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
    if args.groups_out:
        sec = {table_of(s).upper(): MODE_SECTION[args.mode] for s in seat_ids}
        try:
            data = export_groups(assignment, students, sec, args.layout_id)
            if args.groups_out.exists():
                data = merge_groups(load_groups_json(args.groups_out), data)
            write_groups_json(data, args.groups_out)
        except ValueError as exc:
            print(f"groups.json: {exc}")
            return 1

    baseline = statistics.mean(
        imbalance(assign(students, seat_ids, "random", s), students) for s in range(100))
    print(f"{len(students)} consenting students -> {len(seat_ids)} seats in {sorted(section)} ({args.mode})")
    print("\n".join(table_summary(assignment, students)))
    base_score = statistics.mean(
        layout_score(assign(students, seat_ids, "random", s), students) for s in range(100))
    base_exp = statistics.mean(
        layout_score_expected(assign(students, seat_ids, "random", s), students) for s in range(100))
    print(f"standard score {layout_score(assignment, students):.0f}% (random seating mean {base_score:.0f}%)")
    print(f"expected score with score uncertainty {layout_score_expected(assignment, students):.0f}%"
          f" (random seating mean {base_exp:.0f}%)")
    print(f"imbalance {imbalance(assignment, students):.2f} (random baseline mean {baseline:.2f})")
    for w in group_size_warnings(seat_ids, assignment):
        print(f"warning: {w}")
    print(f"saved {args.out}" + (f" and {args.groups_out}" if args.groups_out else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
