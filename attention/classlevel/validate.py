"""Check the Big Five grouping standard against this class's own camera data.

    python -m attention.classlevel.validate experiment.json --roster students.csv \
        [--out-dir DIR] [--perm 5000] [--seed 0] [--fit]

Uses the same experiment.json as `compare.py` (paths relative to it). For every lesson x table it computes
the table's expected standard score (from that lesson's seating CSV and the roster's TIPI-J trait scores;
see seating.py and docs/grouping-evidence.md) and the table's `attentive_of_judged` from the per-seat
CSV, then asks: do tables that score higher on the standard actually show more attention?

  - Spearman rank correlation between score and attention over all table-lessons
  - permutation p-value that shuffles scores between tables WITHIN each lesson (so differences between
    lessons, e.g. lesson content, cannot create a correlation), two-sided
  - fewer than 15 table-lessons -> warning: too few to confirm or reject the standard

`--fit` (only with >= 30 table-lessons): leave-one-lesson-out search over a small grid of rule weights,
comparing held-out correlation against the research-based default weights. It only prints a suggestion;
it never changes the weights.

Note: this module deliberately does not import compare.py / aggregate.py. Those pull in numpy
(via classifier/features and behaviour), and numpy's DLLs are blocked by Windows Application Control
on the development laptop. The small amount of CSV reading needed here is reimplemented in pure Python.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .roster import Probs, Student, load_roster, student_probs
from .seating import MIN_RULE_SIZE, RUBRIC_WEIGHTS, groups_seating, groups_sections, load_groups_json, table_of
from .seats import load_names

MIN_ROWS_WARN = 15
MIN_ROWS_FIT = 30
RULE_KEYS = ("extraversion_band", "needs_agreeable", "needs_conscientious", "openness_mix")
WEIGHT_GRID = (0, 1, 2, 3)


# ---------- expected rule credits (pure Python, exact) ----------

def _count_dist(ps: Sequence[float]) -> list[float]:
    """Poisson-binomial: dist[k] = P(exactly k successes)."""
    dist = [1.0]
    for p in ps:
        nxt = [0.0] * (len(dist) + 1)
        for k, q in enumerate(dist):
            nxt[k] += q * (1 - p)
            nxt[k + 1] += q * p
        dist = nxt
    return dist


def expected_credits(members: Sequence[Probs]) -> dict[str, float]:
    """Expected credit (0..1) per rubric rule for one table, given each member's
    (P(high E), P(low O), P(low A), P(high C)).

    Same rules as seating.table_score: high-E share in [n/3, 2n/3]; >=1 high A and >=1 high C for tables of
    MIN_RULE_SIZE+; openness credit 1 - |lowO - n/2| / (n/2). With 0/1 probabilities this equals the flag score.
    """
    n = len(members)
    if n == 0:
        return {k: 1.0 for k in RULE_KEYS}
    e_dist = _count_dist([m[0] for m in members])
    band = sum(q for k, q in enumerate(e_dist) if n / 3 - 1e-9 <= k <= 2 * n / 3 + 1e-9)
    small = n < MIN_RULE_SIZE
    p_all_t = 1.0
    p_no_j = 1.0
    for m in members:
        p_all_t *= m[2]
        p_no_j *= 1 - m[3]
    if n < 2:
        sn = 1.0
    else:
        s_dist = _count_dist([m[1] for m in members])
        sn = sum(q * (1 - abs(k - n / 2) / (n / 2)) for k, q in enumerate(s_dist))
    return {
        "extraversion_band": band,
        "needs_agreeable": 1.0 if small else 1 - p_all_t,
        "needs_conscientious": 1.0 if small else 1 - p_no_j,
        "openness_mix": sn,
    }


def score_from_credits(credits: dict[str, float], weights: dict[str, float] | None = None) -> float:
    w = RUBRIC_WEIGHTS if weights is None else weights
    total = sum(w[k] for k in RULE_KEYS)
    if total <= 0:
        raise ValueError("weights must not all be zero")
    return 100.0 * sum(w[k] * credits[k] for k in RULE_KEYS) / total


# ---------- experiment reading (no numpy) ----------

@dataclass
class SeatRow:
    seat: str
    present: float
    attentive: float
    unknown: float


@dataclass
class Lesson:
    index: int
    name: str
    phase: str
    rows: list[SeatRow]
    seating: dict[str, str]  # seat_id -> student_id


def read_seat_rows(path: Path) -> list[SeatRow]:
    """Minimal reader for the per-seat window CSV written by run.py --seats."""
    with path.open(newline="", encoding="utf-8") as fh:
        return [SeatRow(r["seat"], float(r["present"]), float(r["attentive"]), float(r["unknown"]))
                for r in csv.DictReader(fh)]


def load_lessons(path: str | Path, require_seating: bool = True) -> tuple[list[Lesson], list[str]]:
    """Lessons and the tables to analyse (treatment + control, or all tables seen)."""
    path = Path(path)
    cfg = json.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    layout = load_groups_json(base / cfg["groups"]) if cfg.get("groups") else None
    default_seating = groups_seating(layout) if layout else {}
    lessons = []
    for i, s in enumerate(cfg.get("sessions", [])):
        if require_seating and not s.get("seating_csv") and not default_seating:
            raise ValueError(f"session {i}: 'seating_csv' (or a top-level 'groups' file) is required "
                             "for validation")
        seats_csv = base / s["seats_csv"]
        seating = load_names(base / s["seating_csv"]) if s.get("seating_csv") else dict(default_seating)
        lessons.append(Lesson(i, seats_csv.stem, str(s.get("phase", "")),
                              read_seat_rows(seats_csv), seating))
    if not lessons:
        raise ValueError("experiment.json has no sessions")
    tables = [str(t).upper() for t in cfg.get("treatment", []) + cfg.get("control", [])]
    if not tables and layout:
        secs = groups_sections(layout)
        tables = secs["treatment"] + secs["control"]
    if not tables:
        tables = sorted({table_of(r.seat).upper() for le in lessons for r in le.rows})
    return lessons, tables


def table_attention(rows: Sequence[SeatRow], table: str) -> float | None:
    """Occupancy-weighted attentive / judged over the table's seats (same as compare.py)."""
    att = judged = 0.0
    for r in rows:
        if r.present > 0 and table_of(r.seat).upper() == table:
            att += r.present * r.attentive
            judged += r.present * (1 - r.unknown)
    return att / judged if judged > 1e-9 else None


@dataclass
class TableLesson:
    lesson: int
    name: str
    phase: str
    table: str
    n_students: int
    credits: dict[str, float]
    score: float
    attention: float


def build_rows(lessons: Sequence[Lesson], tables: Sequence[str], students: Sequence[Student]) -> list[TableLesson]:
    probs = {s.student_id: student_probs(s) for s in students}
    out = []
    for le in lessons:
        for t in tables:
            members = [probs[sid] for seat, sid in le.seating.items()
                       if table_of(seat).upper() == t and sid in probs]
            att = table_attention(le.rows, t)
            if not members or att is None:
                continue
            cr = expected_credits(members)
            out.append(TableLesson(le.index, le.name, le.phase, t, len(members), cr,
                                   score_from_credits(cr), att))
    return out


def build_rows_from_groups(lessons: Sequence[Lesson], tables: Sequence[str], groups: dict) -> list[TableLesson]:
    """Like build_rows, but each group's score is its `expected` score from groups.json (in %).

    The layout is fixed (one-time grouping), so a group's score is the same in every lesson. Per-rule
    credits are unknown without the roster (empty dict), so `fit_weights` cannot use these rows.
    """
    info = {g.upper(): v for g, v in groups["groups"].items()}
    out = []
    for le in lessons:
        for t in tables:
            g = info.get(t.upper())
            att = table_attention(le.rows, t)
            if g is None or att is None or not g["size"]:
                continue
            out.append(TableLesson(le.index, le.name, le.phase, t, int(g["size"]), {},
                                   100.0 * float(g["expected"]), att))
    return out


# ---------- statistics (pure Python) ----------

def _ranks(xs: Sequence[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """Spearman rho with average ranks for ties; None if undefined (n < 3 or a constant variable)."""
    if len(xs) != len(ys) or len(xs) < 3:
        return None
    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx <= 1e-12 or syy <= 1e-12:
        return None
    return sxy / (sxx * syy) ** 0.5


def permutation_p(rows: Sequence[TableLesson], n_perm: int = 5000, seed: int = 0) -> float | None:
    """Two-sided p for Spearman rho, shuffling scores between tables within each lesson."""
    scores = [r.score for r in rows]
    att = [r.attention for r in rows]
    obs = spearman(scores, att)
    if obs is None:
        return None
    groups: dict[int, list[int]] = {}
    for i, r in enumerate(rows):
        groups.setdefault(r.lesson, []).append(i)
    rng = random.Random(seed)
    hits = 0
    perm = list(scores)
    for _ in range(n_perm):
        for idx in groups.values():
            vals = [scores[i] for i in idx]
            rng.shuffle(vals)
            for i, v in zip(idx, vals):
                perm[i] = v
        rho = spearman(perm, att)
        if rho is not None and abs(rho) >= abs(obs) - 1e-12:
            hits += 1
    return (hits + 1) / (n_perm + 1)


# ---------- weight fitting (gated) ----------

def weight_grid() -> list[dict[str, float]]:
    return [dict(zip(RULE_KEYS, map(float, combo)))
            for combo in itertools.product(WEIGHT_GRID, repeat=len(RULE_KEYS)) if any(combo)]


def _rho_for(rows: Sequence[TableLesson], weights: dict[str, float]) -> float | None:
    return spearman([score_from_credits(r.credits, weights) for r in rows], [r.attention for r in rows])


@dataclass
class FitResult:
    held_out_fitted: float | None
    held_out_default: float | None
    folds: int
    chosen: list[dict[str, float]]

    def most_common(self) -> dict[str, float] | None:
        if not self.chosen:
            return None
        keys = [tuple(w[k] for k in RULE_KEYS) for w in self.chosen]
        best = max(set(keys), key=keys.count)
        return dict(zip(RULE_KEYS, best))


def fit_weights(rows: Sequence[TableLesson]) -> FitResult:
    """Leave-one-lesson-out: pick the grid weights with the best training rho, score the held-out lesson."""
    grid = weight_grid()
    lessons = sorted({r.lesson for r in rows})
    fitted, default, chosen = [], [], []
    for held in lessons:
        train = [r for r in rows if r.lesson != held]
        test = [r for r in rows if r.lesson == held]
        best_w, best_rho = None, None
        for w in grid:
            rho = _rho_for(train, w)
            if rho is not None and (best_rho is None or rho > best_rho + 1e-12):
                best_w, best_rho = w, rho
        if best_w is None:
            continue
        chosen.append(best_w)
        f, d = _rho_for(test, best_w), _rho_for(test, dict(RUBRIC_WEIGHTS))
        if f is not None and d is not None:
            fitted.append(f)
            default.append(d)
    mean = (lambda xs: sum(xs) / len(xs) if xs else None)
    return FitResult(mean(fitted), mean(default), len(fitted), chosen)


# ---------- output ----------

def write_csv(rows: Sequence[TableLesson], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["session", "phase", "table", "n_students", "score", "attentive_of_judged"])
        for r in rows:
            w.writerow([r.name, r.phase, r.table, r.n_students, f"{r.score:.2f}", f"{r.attention:.4f}"])


def _fmt(x: float | None, spec: str) -> str:
    return "n/a" if x is None else format(x, spec)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("experiment", type=Path, help="experiment.json (same as compare.py)")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--roster", type=Path, help="students.csv (consenting students)")
    src.add_argument("--groups", type=Path, help="groups.json from the web back end (no roster needed)")
    p.add_argument("--out-dir", type=Path, default=None, help="default: the experiment.json folder")
    p.add_argument("--perm", type=int, default=5000, help="permutations for the p-value")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--fit", action="store_true", help="leave-one-lesson-out weight search (>= 30 table-lessons)")
    args = p.parse_args(argv)

    try:
        lessons, tables = load_lessons(args.experiment, require_seating=args.roster is not None)
        if args.roster is not None:
            rows = build_rows(lessons, tables, load_roster(args.roster))
        else:
            groups = load_groups_json(args.groups)
            known = {g.upper() for g in groups["groups"]}
            if not any(t in known for t in tables):
                raise ValueError("none of the experiment's tables appear in groups.json")
            rows = build_rows_from_groups(lessons, tables, groups)
    except (ValueError, KeyError, FileNotFoundError) as exc:
        print(f"error: {exc}")
        return 1
    out_dir = args.out_dir or args.experiment.parent
    out_csv = out_dir / "validate.csv"
    write_csv(rows, out_csv)

    n = len(rows)
    rho = spearman([r.score for r in rows], [r.attention for r in rows])
    pval = permutation_p(rows, args.perm, args.seed) if rho is not None else None
    print(f"table-lessons: {n} (lessons: {len({r.lesson for r in rows})}, tables: {', '.join(tables)})")
    print(f"Spearman rho (standard score vs attentive_of_judged): {_fmt(rho, '+.3f')}")
    print(f"permutation p (scores shuffled within each lesson, {args.perm}x, two-sided): {_fmt(pval, '.4f')}")
    if n < MIN_ROWS_WARN:
        print(f"WARNING: only {n} table-lessons (< {MIN_ROWS_WARN}): too few table-lessons to confirm or "
              "reject the standard.")
    elif rho is None:
        print("WARNING: correlation undefined (scores or attention do not vary).")

    if args.fit and args.groups is not None:
        print("fit: refused - weight fitting needs per-rule credits from the roster (--roster); "
              "groups.json only carries each group's expected score.")
    elif args.fit:
        if n < MIN_ROWS_FIT:
            print(f"fit: refused - needs >= {MIN_ROWS_FIT} table-lessons, have {n}. With few data points a "
                  "weight search mostly fits noise; keep the research-based weights. Rotating small groups "
                  "over several lessons gives more table-lessons.")
        else:
            res = fit_weights(rows)
            print(f"fit: leave-one-lesson-out over {len(weight_grid())} weight sets, {res.folds} usable folds")
            print(f"  held-out rho, fitted weights:  {_fmt(res.held_out_fitted, '+.3f')}")
            print(f"  held-out rho, default weights: {_fmt(res.held_out_default, '+.3f')}")
            best = res.most_common()
            if (res.held_out_fitted is not None and res.held_out_default is not None and best is not None
                    and res.held_out_fitted > res.held_out_default + 0.05):
                ws = ", ".join(f"{k}={best[k]:g}" for k in RULE_KEYS)
                print(f"  suggestion: weights {{{ws}}} predicted held-out attention better. Review before "
                      "changing RUBRIC_WEIGHTS (not changed automatically).")
            else:
                print("  suggestion: keep the research-based weights (fitted weights did not do clearly better "
                      "on held-out lessons).")
    print(f"saved {out_csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
