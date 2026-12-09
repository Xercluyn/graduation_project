"""Local history of the class atmosphere: one row per lesson, plus a trend plot.

    python -m attention.classlevel.history add runs/lesson.class.csv [--date 2026-12-14]
        [--events events.csv] [--groups groups.json] [--thresholds thr.json] [--history FILE]
    python -m attention.classlevel.history trend [--history FILE] [--out trend.png]

`add` upserts the lesson (lesson_id = class CSV name without `.class.csv`; adding the same lesson
again replaces its row) into `runs/history/history.csv`. Sibling files are picked up when present:
`<lesson>.class.behaviour.csv` (participation), `<lesson>.class.events.csv` (per-phase attentive
share) and `<lesson>.class.summary.md`. `run.py` calls `add` at the end of every run unless
`--no-history`.

`trend` plots the overall shares per lesson and per ISO week, with a vertical marker where the
seating layout (`layout_id` from groups.json) or the thresholds file changed: retuned thresholds
shift the numbers, so a jump at such a marker is not a change in the class.

Everything stays on this laptop; nothing is uploaded.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

from ..classifier import State
from .aggregate import read_behaviour_csv, read_csv
from .episodes import SUBS

DEFAULT_HISTORY = Path("runs/history/history.csv")
SHARES = ("attentive", "head_down", "writing", "resting", "unknown", "laptop_active", "laptop_passive")
HISTORY_FIELDS = ("lesson_id", "date", "week", "duration_s", "coverage", *SHARES, "attentive_of_judged",
                  "participation", "phases", "layout_id", "thresholds_hash", "class_csv", "summary_path")


def lesson_id(class_csv: str | Path) -> str:
    name = Path(class_csv).name
    return name[: -len(".class.csv")] if name.endswith(".class.csv") else Path(name).stem


def iso_week(date: str) -> str:
    y, w, _ = dt.date.fromisoformat(date).isocalendar()
    return f"{y}-W{w:02d}"


def thresholds_hash(path: str | Path | None) -> str:
    """Short hash of the thresholds file, or 'default' when the built-in defaults were used."""
    if not path:
        return "default"
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def layout_id_of(groups_json: str | Path | None) -> str:
    if not groups_json:
        return ""
    data = json.loads(Path(groups_json).read_text(encoding="utf-8"))
    return str(data.get("layout_id") or "")


def _fmt(v: float | None) -> str:
    return "" if v is None else f"{v:.4f}"


def _num(s: str | None) -> float | None:
    return float(s) if s not in (None, "") else None


def lesson_row(class_csv: str | Path, date: str | None = None, events_csv: str | Path | None = None,
               groups_json: str | Path | None = None, thresholds: str | Path | None = None) -> dict:
    """Summarise one lesson's CSVs into a history row (strings, ready to write)."""
    from .report import load_events, overall_share, overall_sub, phase_summary

    class_csv = Path(class_csv)
    rows = read_csv(class_csv)
    if not rows:
        raise ValueError(f"{class_csv} has no rows")
    if date is None:
        date = dt.date.fromtimestamp(class_csv.stat().st_mtime).isoformat()
    dt.date.fromisoformat(date)  # validate
    att = overall_share(rows, State.ATTENTIVE)
    unk = overall_share(rows, State.UNKNOWN)
    shares = {"attentive": att, "head_down": overall_share(rows, State.HEAD_DOWN), "unknown": unk}
    shares.update({x: overall_sub(rows, x) for x in SUBS})
    judged = 1 - unk

    beh_csv = class_csv.with_suffix(".behaviour.csv")
    beh = read_behaviour_csv(beh_csv) if beh_csv.exists() else []
    psum = pw = 0.0
    for r in beh:
        if r.participation is not None and r.judged:
            psum += r.participation * r.judged
            pw += r.judged
    participation = psum / pw if pw else None

    if events_csv is None and class_csv.with_suffix(".events.csv").exists():
        events_csv = class_csv.with_suffix(".events.csv")
    phases = {}
    if events_csv:
        for p in phase_summary(rows, load_events(events_csv)):
            phases[p["phase"]] = round(p["attentive"], 4)

    summary = class_csv.with_suffix(".summary.md")
    return {
        "lesson_id": lesson_id(class_csv),
        "date": date,
        "week": iso_week(date),
        "duration_s": f"{max(r.end for r in rows) - min(r.start for r in rows):g}",
        "coverage": _fmt(judged),
        **{k: _fmt(shares.get(k)) for k in SHARES},
        "attentive_of_judged": _fmt(att / judged if judged > 0 else None),
        "participation": _fmt(participation),
        "phases": json.dumps(phases, ensure_ascii=False) if phases else "",
        "layout_id": layout_id_of(groups_json),
        "thresholds_hash": thresholds_hash(thresholds),
        "class_csv": str(class_csv),
        "summary_path": str(summary) if summary.exists() else "",
    }


def read_history(path: str | Path = DEFAULT_HISTORY) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        return [dict(r) for r in csv.DictReader(fh)]


def write_history(rows: list[dict], path: str | Path = DEFAULT_HISTORY) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(rows, key=lambda r: (r["date"], r["lesson_id"]))
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=HISTORY_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in HISTORY_FIELDS})


def upsert(row: dict, path: str | Path = DEFAULT_HISTORY) -> list[dict]:
    """Insert or replace the row with the same lesson_id; returns the new history."""
    rows = [r for r in read_history(path) if r["lesson_id"] != row["lesson_id"]]
    rows.append(row)
    write_history(rows, path)
    return read_history(path)


def add_lesson(class_csv, history: str | Path = DEFAULT_HISTORY, **kwargs) -> dict:
    row = lesson_row(class_csv, **kwargs)
    upsert(row, history)
    return row


def set_summary_path(lesson: str, summary_path: str | Path, history: str | Path = DEFAULT_HISTORY) -> bool:
    rows = read_history(history)
    hit = False
    for r in rows:
        if r["lesson_id"] == lesson:
            r["summary_path"] = str(summary_path)
            hit = True
    if hit:
        write_history(rows, history)
    return hit


def change_points(rows: list[dict]) -> list[tuple[int, str]]:
    """(index, what) where the layout or the thresholds differ from the previous lesson."""
    out = []
    for i in range(1, len(rows)):
        what = []
        if rows[i].get("layout_id", "") != rows[i - 1].get("layout_id", ""):
            what.append("layout changed")
        if rows[i].get("thresholds_hash", "") != rows[i - 1].get("thresholds_hash", ""):
            what.append("thresholds changed")
        if what:
            out.append((i, ", ".join(what)))
    return out


def weekly_means(rows: list[dict], key: str) -> list[tuple[str, float]]:
    """Mean of `key` per ISO week (lessons without the value are skipped), in week order."""
    acc: dict[str, list[float]] = {}
    for r in rows:
        v = _num(r.get(key))
        if v is not None:
            acc.setdefault(r["week"], []).append(v)
    return [(w, sum(v) / len(v)) for w, v in sorted(acc.items())]


TREND_SERIES = (("attentive", "#1b5e20"), ("writing", "#0d47a1"), ("resting", "#7e57c2"),
                ("laptop_active", "#8d6e00"), ("laptop_passive", "#e0a96d"), ("participation", "#2e7d32"))


def plot_trend(rows: list[dict], out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(12, 7))
    x = list(range(len(rows)))
    for key, color in TREND_SERIES:
        ys = [_num(r.get(key)) for r in rows]
        if any(v is not None for v in ys):
            ax.plot(x, [100 * v if v is not None else float("nan") for v in ys], marker="o",
                    color=color, linestyle="--" if key == "participation" else "-", label=key)
    for i, what in change_points(rows):
        ax.axvline(i - 0.5, color="#c62828", linestyle=":", linewidth=1.5)
        ax.text(i - 0.5, 101, what, rotation=90, va="bottom", ha="right", fontsize=8, color="#c62828")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{r['date']}\n{r['lesson_id']}" for r in rows], fontsize=7)
    ax.set_ylim(0, 100)
    ax.set_ylabel("% of detected students")
    ax.set_title("Per lesson", pad=50 if change_points(rows) else 6)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left", fontsize=8, frameon=False, ncol=3)
    weeks = [w for w, _ in weekly_means(rows, "attentive")]
    for key, color in TREND_SERIES:
        wm = dict(weekly_means(rows, key))
        if wm:
            ax2.plot(range(len(weeks)), [100 * wm[w] if w in wm else float("nan") for w in weeks],
                     marker="o", color=color, label=key)
    ax2.set_xticks(range(len(weeks)))
    ax2.set_xticklabels(weeks, fontsize=8)
    ax2.set_ylim(0, 100)
    ax2.set_ylabel("weekly mean %")
    ax2.set_title("Per ISO week")
    ax2.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def main(argv=None) -> int:
    from .summary import utf8_console

    utf8_console()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="add or update one lesson")
    a.add_argument("class_csv", type=Path)
    a.add_argument("--date", help="lesson date YYYY-MM-DD (default: the CSV's modification date)")
    a.add_argument("--events", type=Path)
    a.add_argument("--groups", type=Path, help="groups.json (for layout_id)")
    a.add_argument("--thresholds", type=Path, help="thresholds JSON used for the run")
    a.add_argument("--history", type=Path, default=DEFAULT_HISTORY)
    t = sub.add_parser("trend", help="plot the history")
    t.add_argument("--history", type=Path, default=DEFAULT_HISTORY)
    t.add_argument("--out", type=Path, help="output PNG (default: next to the history CSV)")
    args = p.parse_args(argv)

    if args.cmd == "add":
        row = add_lesson(args.class_csv, args.history, date=args.date, events_csv=args.events,
                         groups_json=args.groups, thresholds=args.thresholds)
        print(f"lesson {row['lesson_id']} ({row['date']}) saved to {args.history}")
        return 0
    rows = read_history(args.history)
    if not rows:
        print(f"No lessons in {args.history}.")
        return 1
    out = args.out or Path(args.history).with_suffix(".trend.png")
    plot_trend(rows, out)
    for i, what in change_points(rows):
        print(f"  before {rows[i]['lesson_id']}: {what}")
    print(f"{len(rows)} lessons; saved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
