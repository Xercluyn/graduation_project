"""Plot a class-level CSV: stacked shares of the class over the lesson + facing-front line.

    python -m attention.classlevel.report runs/lesson.class.csv [--events events.csv] [--out plot.png]

Events CSV: one `t_seconds,label` per line (optional header), e.g. `600,exercise start`.

Per student (by seat; requires the students' consent):

    python -m attention.classlevel.report runs/lesson.class.csv \\
        --seats-csv runs/lesson.class.seats.csv --names runs/names.csv

writes a second figure `<out>.seats.png` (heatmap: seat x time, colour = attentive share among the
frames the seat was occupied, grey = absent) and prints a per-student table. `attentive` counts
UNKNOWN (e.g. looking at own laptop) in the denominator; `attentive_of_judged` excludes it
(attentive / (attentive + head_down + distracted)).
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from ..classifier import State  # noqa: E402
from ..report import COLORS  # noqa: E402
from .aggregate import LABELS, SeatWindowRow, WindowRow, read_csv, read_seat_csv  # noqa: E402
from .seats import load_names  # noqa: E402


def load_events(path: str | Path) -> list[tuple[float, str]]:
    """Read `t_seconds,label` rows, sorted by time. A non-numeric first row is a header."""
    events: list[tuple[float, str]] = []
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        for n, row in enumerate(csv.reader(fh), start=1):
            if not row or not "".join(row).strip() or row[0].lstrip().startswith("#"):
                continue
            try:
                t = float(row[0])
            except ValueError:
                if n == 1:
                    continue  # header
                raise ValueError(f"{path}:{n}: time must be a number of seconds, got {row[0]!r}")
            if t < 0:
                raise ValueError(f"{path}:{n}: negative time {t}")
            label = ",".join(row[1:]).strip()
            events.append((t, label))
    return sorted(events, key=lambda e: e[0])


def overall_share(rows: list[WindowRow], state: State = State.ATTENTIVE) -> float:
    """Duration-weighted mean share of `state` over all windows."""
    weights = np.array([max(r.end - r.start, 0.0) for r in rows])
    shares = np.array([r.shares.get(state, 0.0) for r in rows])
    if weights.sum() <= 0:
        return float(shares.mean()) if len(shares) else 0.0
    return float((weights * shares).sum() / weights.sum())


def plot(rows: list[WindowRow], out: Path, title: str,
         events: list[tuple[float, str]] = ()) -> None:
    mids = np.array([(r.start + r.end) / 2 for r in rows])
    stacks = [100 * np.array([r.shares.get(s, 0.0) for r in rows]) for s in LABELS]
    fig, ax = plt.subplots(figsize=(12, 4.5))
    ax.stackplot(mids, stacks, colors=[COLORS[s] for s in LABELS],
                 labels=[s.value for s in LABELS], alpha=0.55)
    ax.plot(mids, stacks[LABELS.index(State.ATTENTIVE)], color="#1b5e20", linewidth=2.5,
            label="facing front")
    for t, label in events:
        ax.axvline(t, color="#333333", linestyle="--", linewidth=1)
        ax.text(t, 102, label, rotation=90, va="bottom", ha="right", fontsize=8)
    ax.set_ylim(0, 100)
    ax.set_ylabel("% of detected students")
    ax.set_xlabel("Time (s)")
    ax.set_title(title, pad=40 if events else 6)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=len(LABELS) + 1,
              frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def seat_summary(rows: list[SeatWindowRow]) -> dict[str, dict[str, float]]:
    """Per seat, weighted by present frames: share of each label, attentive_of_judged
    (UNKNOWN excluded from the denominator) and present share. Seats keep first-seen order."""
    acc: dict[str, dict[str, float]] = {}
    for r in rows:
        a = acc.setdefault(r.seat, {"frames": 0.0, "present": 0.0, **{s.value: 0.0 for s in LABELS}})
        a["frames"] += r.frames
        a["present"] += r.present
        for s in LABELS:
            a[s.value] += r.shares[s] * r.present
    out = {}
    for seat, a in acc.items():
        pres = a["present"]
        judged = sum(a[s.value] for s in LABELS if s is not State.UNKNOWN)
        out[seat] = {
            **{s.value: (a[s.value] / pres if pres else 0.0) for s in LABELS},
            "attentive_of_judged": a[State.ATTENTIVE.value] / judged if judged else float("nan"),
            "present": pres / a["frames"] if a["frames"] else 0.0,
        }
    return out


def seat_label(seat: str, names: dict[str, str]) -> str:
    return f"{names[seat]} ({seat})" if seat in names else seat


def plot_seats(rows: list[SeatWindowRow], out: Path, title: str, names: dict[str, str] = {},
               events: list[tuple[float, str]] = ()) -> None:
    seats = list(dict.fromkeys(r.seat for r in rows))
    starts = sorted({r.start for r in rows})
    col = {t: i for i, t in enumerate(starts)}
    grid = np.full((len(seats), len(starts)), np.nan)
    for r in rows:
        if r.present:
            grid[seats.index(r.seat), col[r.start]] = 100 * r.shares[State.ATTENTIVE]
    width = max(r.end - r.start for r in rows)
    extent = (starts[0], starts[-1] + width, len(seats), 0)
    cmap = plt.get_cmap("RdYlGn").with_extremes(bad="#bdbdbd")
    fig, ax = plt.subplots(figsize=(12, max(3.0, 0.28 * len(seats) + 1.5)))
    im = ax.imshow(np.ma.masked_invalid(grid), aspect="auto", cmap=cmap, vmin=0, vmax=100,
                   extent=extent, interpolation="nearest")
    ax.set_yticks(np.arange(len(seats)) + 0.5)
    ax.set_yticklabels([seat_label(s, names) for s in seats], fontsize=7)
    for t, label in events:
        ax.axvline(t, color="#333333", linestyle="--", linewidth=1)
        ax.text(t, -0.2, label, rotation=90, va="bottom", ha="right", fontsize=8)
    ax.set_xlabel("Time (s)")
    ax.set_title(title, pad=40 if events else 6)
    fig.colorbar(im, ax=ax, label="attentive % of present frames (grey = absent)")
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def print_seat_table(summary: dict[str, dict[str, float]], names: dict[str, str]) -> None:
    cols = ("attentive", "attentive_of_judged", "head_down", "distracted", "unknown", "present")
    print(f"  {'student':<28}" + "".join(f"{c:>21}" for c in cols))
    for seat, v in summary.items():
        cells = "".join(f"{'n/a':>21}" if v[c] != v[c] else f"{v[c]:>21.0%}" for c in cols)
        print(f"  {seat_label(seat, names):<28}{cells}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv", type=Path)
    p.add_argument("--events", type=Path, help="lesson events CSV (t_seconds,label)")
    p.add_argument("--out", type=Path, help="output PNG (default: next to the CSV)")
    p.add_argument("--seats-csv", type=Path, help="per-seat CSV from run --seats (consent required)")
    p.add_argument("--names", type=Path, help="seat_id,name CSV of consenting students")
    args = p.parse_args(argv)

    rows = read_csv(args.csv)
    if not rows:
        print("CSV has no rows.")
        return 1
    events = load_events(args.events) if args.events else []
    out = args.out or args.csv.with_suffix(".png")
    front = overall_share(rows)
    plot(rows, out, f"{args.csv.name} - facing front {front:.0%} (duration-weighted)", events)
    for s in LABELS:
        print(f"  {s.value:<12} {overall_share(rows, s):6.1%}")
    print(f"Saved plot to {out}")

    if args.seats_csv:
        seat_rows = read_seat_csv(args.seats_csv)
        if not seat_rows:
            print("Seat CSV has no rows.")
            return 1
        names = load_names(args.names) if args.names else {}
        seats_png = out.with_suffix(".seats.png")
        plot_seats(seat_rows, seats_png, f"{args.seats_csv.name} - attentive share per student",
                   names, events)
        print("Per student (attentive_of_judged excludes UNKNOWN from the denominator):")
        print_seat_table(seat_summary(seat_rows), names)
        print(f"Saved per-student plot to {seats_png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
