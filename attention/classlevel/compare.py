"""Before/after comparison for the seating experiment (treatment vs control tables).

    python -m attention.classlevel.compare experiment.json [--out-dir DIR] [--boot 2000] [--seed 0]

experiment.json (paths relative to the JSON file):

    {"treatment": ["A", "B"], "control": ["C", "D"],
     "sessions": [{"seats_csv": "l1.seats.csv", "seating_csv": "l1.seating.csv", "phase": "before"},
                  {"seats_csv": "l4.seats.csv", "seating_csv": "l4.seating.csv", "phase": "after"}]}

`seats_csv` is a per-seat window CSV from `run.py --seats`; `seating_csv` is that lesson's
`seat_id,student_id` file (pseudonymous ids, consenting students only). A seat's table is the
leading letters of its id (A12 -> A).

With the one-time layout from the web back end (docs/architecture.md), give the layout file instead:

    {"groups": "groups.json",
     "sessions": [{"seats_csv": "l1.seats.csv", "phase": "before"}, ...]}

Treatment/control then come from each group's `section`, and every session's seating from the groups'
`members` (a session's own `seating_csv` still wins). Before the seat change the students sat elsewhere,
so give `seating_csv` for "before" sessions if per-student results are wanted. Without any seating the
per-student output is skipped; the group comparison (the main result) does not need it.

Metrics (weighted by the frames in which the seat was occupied):
  attentive, head_down, distracted  share of occupied time
  attentive_of_judged               attentive / (1 - unknown): attention among the moments the
                                    system could judge (looking at the own laptop is UNKNOWN)

Main result: difference-in-differences on attentive_of_judged,
  (treatment_after - treatment_before) - (control_after - control_before),
using the mean over sessions in each cell, with a bootstrap 95% CI that resamples sessions within
each phase/group cell. Few sessions => very wide CI; this is a small pilot, not a proof.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

from ..classifier import State
from .aggregate import SeatWindowRow, read_seat_csv
from .seating import groups_seating, groups_sections, load_groups_json
from .seats import load_names

PHASES = ("before", "after")
GROUPS = ("treatment", "control")
METRICS = ("attentive", "attentive_of_judged", "head_down", "distracted")
MAIN_METRIC = "attentive_of_judged"


def table_of(seat_id: str) -> str:
    """Leading letters of a seat id: 'A12' -> 'A', 'BB3' -> 'BB'."""
    m = re.match(r"[A-Za-z]+", seat_id.strip())
    return m.group(0).upper() if m else ""


# ---------- weighted sums ----------

@dataclass
class Sums:
    """Occupancy-weighted accumulator over seat-window rows."""
    present: float = 0.0
    attentive: float = 0.0
    head_down: float = 0.0
    distracted: float = 0.0
    judged: float = 0.0  # present * (1 - unknown)

    def add(self, row: SeatWindowRow) -> None:
        w = row.present
        if w <= 0:
            return
        self.present += w
        self.attentive += w * row.shares[State.ATTENTIVE]
        self.head_down += w * row.shares[State.HEAD_DOWN]
        self.distracted += w * row.shares[State.DISTRACTED]
        self.judged += w * (1.0 - row.shares[State.UNKNOWN])

    def metrics(self) -> dict[str, float | None]:
        if self.present <= 0:
            return {m: None for m in METRICS}
        return {
            "attentive": self.attentive / self.present,
            "attentive_of_judged": self.attentive / self.judged if self.judged > 1e-9 else None,
            "head_down": self.head_down / self.present,
            "distracted": self.distracted / self.present,
        }


def group_metrics(rows: Iterable[SeatWindowRow], tables: Iterable[str]) -> dict[str, float | None]:
    """Occupancy-weighted metrics over the seats whose table is in `tables`."""
    wanted = {t.upper() for t in tables}
    s = Sums()
    for r in rows:
        if table_of(r.seat) in wanted:
            s.add(r)
    return s.metrics()


# ---------- experiment ----------

@dataclass
class Session:
    name: str
    phase: str
    rows: list[SeatWindowRow]
    seating: dict[str, str] = field(default_factory=dict)  # seat_id -> student_id


@dataclass
class Experiment:
    treatment: list[str]
    control: list[str]
    sessions: list[Session]

    def tables(self, group: str) -> list[str]:
        return self.treatment if group == "treatment" else self.control

    def group_of_seat(self, seat: str) -> str | None:
        t = table_of(seat)
        if t in {x.upper() for x in self.treatment}:
            return "treatment"
        if t in {x.upper() for x in self.control}:
            return "control"
        return None


def load_experiment(path: str | Path) -> Experiment:
    path = Path(path)
    cfg = json.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    treatment = [str(t).upper() for t in cfg.get("treatment", [])]
    control = [str(t).upper() for t in cfg.get("control", [])]
    default_seating: dict[str, str] = {}
    if cfg.get("groups"):
        layout = load_groups_json(base / cfg["groups"])
        secs = groups_sections(layout)
        if (treatment or control) and (sorted(treatment) != sorted(secs["treatment"])
                                       or sorted(control) != sorted(secs["control"])):
            raise ValueError("experiment.json: 'treatment'/'control' lists disagree with the groups file")
        treatment, control = secs["treatment"], secs["control"]
        default_seating = groups_seating(layout)
    if not treatment or not control:
        raise ValueError("experiment.json needs non-empty 'treatment' and 'control' table lists")
    if set(treatment) & set(control):
        raise ValueError("a table cannot be in both treatment and control")
    sessions = []
    for i, s in enumerate(cfg.get("sessions", [])):
        phase = s.get("phase")
        if phase not in PHASES:
            raise ValueError(f"session {i}: phase must be 'before' or 'after', got {phase!r}")
        seats_csv = base / s["seats_csv"]
        seating = load_names(base / s["seating_csv"]) if s.get("seating_csv") else dict(default_seating)
        sessions.append(Session(seats_csv.stem, phase, read_seat_csv(seats_csv), seating))
    if not sessions:
        raise ValueError("experiment.json has no sessions")
    return Experiment(treatment, control, sessions)


def session_values(exp: Experiment, metric: str = MAIN_METRIC) -> dict[tuple[str, str], list[float]]:
    """{(group, phase): [metric per session]} (sessions where the metric is undefined are skipped)."""
    out: dict[tuple[str, str], list[float]] = {(g, p): [] for g in GROUPS for p in PHASES}
    for s in exp.sessions:
        for g in GROUPS:
            v = group_metrics(s.rows, exp.tables(g))[metric]
            if v is not None:
                out[(g, s.phase)].append(v)
    return out


def _mean(xs: Sequence[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def did(cells: dict[tuple[str, str], Sequence[float]]) -> float | None:
    """(T_after - T_before) - (C_after - C_before) on cell means; None if any cell is empty."""
    m = {k: _mean(v) for k, v in cells.items()}
    if any(m.get((g, p)) is None for g in GROUPS for p in PHASES):
        return None
    return (m[("treatment", "after")] - m[("treatment", "before")]) - (
        m[("control", "after")] - m[("control", "before")])


def bootstrap_did(cells: dict[tuple[str, str], Sequence[float]], n_boot: int = 2000,
                  seed: int = 0, alpha: float = 0.05) -> tuple[float, float] | None:
    """Percentile CI for `did`, resampling sessions with replacement within each cell."""
    if did(cells) is None:
        return None
    rng = random.Random(seed)
    keys = [(g, p) for g in GROUPS for p in PHASES]
    stats = []
    for _ in range(n_boot):
        resampled = {k: [rng.choice(cells[k]) for _ in cells[k]] for k in keys}
        stats.append(did(resampled))
    stats.sort()
    lo = stats[int((alpha / 2) * (n_boot - 1))]
    hi = stats[int((1 - alpha / 2) * (n_boot - 1))]
    return lo, hi


def bootstrap_mean_ci(xs: Sequence[float], n_boot: int = 2000, seed: int = 0,
                      alpha: float = 0.05) -> tuple[float, float] | None:
    if not xs:
        return None
    rng = random.Random(seed)
    stats = sorted(sum(rng.choice(xs) for _ in xs) / len(xs) for _ in range(n_boot))
    return stats[int((alpha / 2) * (n_boot - 1))], stats[int((1 - alpha / 2) * (n_boot - 1))]


# ---------- per student ----------

@dataclass(frozen=True)
class StudentResult:
    student_id: str
    group: str  # group of the seat(s) in the AFTER phase ("mixed" if more than one)
    before: float | None
    after: float | None

    @property
    def diff(self) -> float | None:
        if self.before is None or self.after is None:
            return None
        return self.after - self.before


def student_results(exp: Experiment, metric: str = MAIN_METRIC) -> list[StudentResult]:
    """Per student and phase: occupancy-weighted metric over all their seats/sessions."""
    sums: dict[tuple[str, str], Sums] = {}
    groups: dict[str, set[str]] = {}
    for s in exp.sessions:
        for r in s.rows:
            sid = s.seating.get(r.seat)
            if sid is None:
                continue
            sums.setdefault((sid, s.phase), Sums()).add(r)
            g = exp.group_of_seat(r.seat)
            if s.phase == "after" and g:
                groups.setdefault(sid, set()).add(g)
    ids = sorted({sid for sid, _ in sums})
    out = []
    for sid in ids:
        vals = {p: (sums[(sid, p)].metrics()[metric] if (sid, p) in sums else None) for p in PHASES}
        g = groups.get(sid, set())
        out.append(StudentResult(sid, g.pop() if len(g) == 1 else ("mixed" if g else "-"),
                                 vals["before"], vals["after"]))
    return out


# ---------- outputs ----------

def write_groups_csv(exp: Experiment, path: Path, n_boot: int, seed: int) -> list[dict]:
    rows = []
    for g in GROUPS:
        for p in PHASES:
            sess = [s for s in exp.sessions if s.phase == p]
            per_metric = {m: [v for v in (group_metrics(s.rows, exp.tables(g))[m] for s in sess)
                              if v is not None] for m in METRICS}
            main = per_metric[MAIN_METRIC]
            ci = bootstrap_mean_ci(main, n_boot, seed)
            rows.append({
                "group": g, "phase": p, "sessions": len(main),
                **{m: _mean(v) for m, v in per_metric.items()},
                "ci_low": ci[0] if ci else None, "ci_high": ci[1] if ci else None,
            })
    fields = ["group", "phase", "sessions", *METRICS, "ci_low", "ci_high"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.4f}" if isinstance(v, float) else ("" if v is None else v))
                        for k, v in r.items()})
    return rows


def write_students_csv(results: Sequence[StudentResult], path: Path) -> None:
    def fmt(v):
        return "" if v is None else f"{v:.4f}"
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["student_id", "group", "before", "after", "diff"])
        for r in results:
            w.writerow([r.student_id, r.group, fmt(r.before), fmt(r.after), fmt(r.diff)])


def plot(group_rows: Sequence[dict], out: Path, title: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 4))
    width = 0.35
    colors = {"before": "#9aa5b1", "after": "#2a6fdb"}
    for j, p in enumerate(PHASES):
        xs, ys, errs = [], [], [[], []]
        for i, g in enumerate(GROUPS):
            r = next(r for r in group_rows if r["group"] == g and r["phase"] == p)
            y = r[MAIN_METRIC]
            if y is None:
                continue
            xs.append(i + (j - 0.5) * width)
            ys.append(100 * y)
            lo = r["ci_low"] if r["ci_low"] is not None else y
            hi = r["ci_high"] if r["ci_high"] is not None else y
            errs[0].append(100 * (y - lo))
            errs[1].append(100 * (hi - y))
        ax.bar(xs, ys, width, yerr=errs, capsize=4, color=colors[p], label=p)
    ax.set_xticks(range(len(GROUPS)), [g.capitalize() for g in GROUPS])
    ax.set_ylabel("Attentive among judged moments (%)")
    ax.set_ylim(0, 105)
    ax.set_title(title, fontsize=9)
    ax.legend(frameon=False)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("experiment", type=Path)
    p.add_argument("--out-dir", type=Path, help="default: the experiment JSON's folder")
    p.add_argument("--boot", type=int, default=2000, help="bootstrap resamples")
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args(argv)

    exp = load_experiment(args.experiment)
    out_dir = args.out_dir or args.experiment.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    group_rows = write_groups_csv(exp, out_dir / "compare_groups.csv", args.boot, args.seed)
    has_seating = any(s.seating for s in exp.sessions)
    students = student_results(exp) if has_seating else []
    if has_seating:
        write_students_csv(students, out_dir / "compare_students.csv")

    cells = session_values(exp)
    effect = did(cells)
    ci = bootstrap_did(cells, args.boot, args.seed)
    title = "Attention among judged moments, before vs after seat change"
    if effect is not None:
        title += f"\nDiD {100 * effect:+.1f} pts" + (f" (95% CI {100 * ci[0]:+.1f} to {100 * ci[1]:+.1f})" if ci else "")
    plot(group_rows, out_dir / "compare.png", title)

    print(f"Treatment tables {','.join(exp.treatment)} | control tables {','.join(exp.control)}")
    for r in group_rows:
        v = r[MAIN_METRIC]
        print(f"  {r['group']:<9} {r['phase']:<6} sessions={r['sessions']}  "
              f"attentive_of_judged={'n/a' if v is None else f'{v:.1%}'}")
    if effect is None:
        print("Difference-in-differences: n/a (a group/phase has no usable session)")
    else:
        print(f"Difference-in-differences (attentive_of_judged): {effect:+.1%}"
              + (f"  95% CI [{ci[0]:+.1%}, {ci[1]:+.1%}]" if ci else ""))
    if has_seating:
        paired = [s for s in students if s.diff is not None]
        print(f"Students: {len(students)} total, {len(paired)} present in both phases, "
              f"{len(students) - len(paired)} dropped from the paired comparison")
    else:
        print("Students: no seating given; per-student comparison skipped (group results only)")
    if any(len(v) < 2 for v in cells.values()):
        print("CAUTION: fewer than 2 sessions in some group/phase cell; the CI is not meaningful. "
              "Record at least 2-3 lessons before and after the seat change.")
    saved = [out_dir / "compare_groups.csv"] + ([out_dir / "compare_students.csv"] if has_seating else [])
    print(f"Saved {', '.join(str(x) for x in saved + [out_dir / 'compare.png'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
