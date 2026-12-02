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

Behaviour / participation per seat (from `run --seats`):

    python -m attention.classlevel.report runs/lesson.class.csv \\
        --seats-csv runs/lesson.class.seats.csv --behaviour-csv runs/lesson.class.behaviour.csv

adds participation %, facing front %, facing laptop %, standing %, turned-around % and mean
activity to the per-student table, and writes `<out>.behaviour.png` (class participation % per
window, mean activity on a second axis with the `--max-activity` threshold drawn).

Participation = low movement (activity <= max_activity) AND head facing either the own laptop or
the front/teacher, as a share of the frames where both could be judged.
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
from .aggregate import (  # noqa: E402
    LABELS, BehaviourWindowRow, SeatWindowRow, WindowRow, read_behaviour_csv, read_csv,
    read_seat_csv,
)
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


def behaviour_summary(rows: list[BehaviourWindowRow]) -> dict[str, dict[str, float]]:
    """Per seat: participation weighted by judged frames, facing / standing / turned shares and
    activity weighted by present frames (NaN where never measured). Seats keep first-seen order."""
    acc: dict[str, dict[str, float]] = {}
    for r in rows:
        a = acc.setdefault(r.seat, {k: 0.0 for k in (
            "present", "part_sum", "judged", "front", "laptop", "standing", "turned",
            "act_sum", "act_w")})
        a["present"] += r.present
        if r.participation is not None and r.judged:
            a["part_sum"] += r.participation * r.judged
            a["judged"] += r.judged
        a["front"] += r.facing_front_share * r.present
        a["laptop"] += r.facing_laptop_share * r.present
        a["standing"] += r.standing_share * r.present
        a["turned"] += r.turned_share * r.present
        if r.activity is not None and r.present:
            a["act_sum"] += r.activity * r.present
            a["act_w"] += r.present
    nan = float("nan")
    out = {}
    for seat, a in acc.items():
        n = a["present"]
        out[seat] = {
            "participation": a["part_sum"] / a["judged"] if a["judged"] else nan,
            "facing_front": a["front"] / n if n else nan,
            "facing_laptop": a["laptop"] / n if n else nan,
            "standing": a["standing"] / n if n else nan,
            "turned": a["turned"] / n if n else nan,
            "activity": a["act_sum"] / a["act_w"] if a["act_w"] else nan,
        }
    return out


def class_behaviour(rows: list[BehaviourWindowRow]) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Per window (sorted by start): window starts, class participation in % (mean over seats
    weighted by judged frames; NaN if none judged), present-weighted mean activity (NaN if none),
    and the window width."""
    starts = sorted({r.start for r in rows})
    col = {t: i for i, t in enumerate(starts)}
    part_sum, part_w = np.zeros(len(starts)), np.zeros(len(starts))
    act_sum, act_w = np.zeros(len(starts)), np.zeros(len(starts))
    for r in rows:
        i = col[r.start]
        if r.participation is not None and r.judged:
            part_sum[i] += r.participation * r.judged
            part_w[i] += r.judged
        if r.activity is not None and r.present:
            act_sum[i] += r.activity * r.present
            act_w[i] += r.present
    with np.errstate(invalid="ignore", divide="ignore"):
        participation = np.where(part_w > 0, 100 * part_sum / np.where(part_w > 0, part_w, 1), np.nan)
        activity = np.where(act_w > 0, act_sum / np.where(act_w > 0, act_w, 1), np.nan)
    width = max((r.end - r.start for r in rows), default=1.0)
    return np.array(starts), participation, activity, width


def plot_behaviour(rows: list[BehaviourWindowRow], out: Path, title: str,
                   events: list[tuple[float, str]] = (), max_activity: float | None = None) -> None:
    starts, participation, activity, width = class_behaviour(rows)
    mid = starts + width / 2
    fig, ax = plt.subplots(figsize=(12, 4))
    ax.plot(mid, participation, color="#2e7d32", linewidth=2.5, marker="o", markersize=3,
            label="participation %")
    ax.set_ylim(0, 105)
    ax.set_ylabel("participation % (still + facing laptop/front)")
    ax.set_xlabel("Time (s)")
    ax2 = ax.twinx()
    ax2.plot(mid, activity, color="#e65100", linewidth=1.5, alpha=0.8, label="mean activity")
    if max_activity is not None:
        ax2.axhline(max_activity, color="#e65100", linestyle=":", linewidth=1,
                    label=f"max activity ({max_activity:g})")
    ax2.set_ylabel("mean activity (movement / shoulder width)")
    for t, label in events:
        ax.axvline(t, color="#333333", linestyle="--", linewidth=1)
        ax.text(t, ax.get_ylim()[1], label, rotation=90, va="bottom", ha="right", fontsize=8)
    ax.set_title(title, pad=40 if events else 6)
    ax.grid(alpha=0.3)
    handles = ax.get_legend_handles_labels()[0] + ax2.get_legend_handles_labels()[0]
    ax.legend(handles, [h.get_label() for h in handles], loc="upper left", frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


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


def print_seat_table(summary: dict[str, dict[str, float]], names: dict[str, str],
                     behaviour: dict[str, dict[str, float]] | None = None) -> None:
    cols = ("attentive", "attentive_of_judged", "head_down", "distracted", "unknown", "present")
    bcols = (("participation", "facing_front", "facing_laptop", "standing", "turned", "activity")
             if behaviour else ())
    print(f"  {'student':<28}" + "".join(f"{c:>21}" for c in cols)
          + "".join(f"{c:>15}" for c in bcols))
    for seat, v in summary.items():
        cells = "".join(f"{'n/a':>21}" if v[c] != v[c] else f"{v[c]:>21.0%}" for c in cols)
        b = (behaviour or {}).get(seat)
        if bcols:
            if b is None:
                cells += "".join(f"{'n/a':>15}" for _ in bcols)
            else:
                for c in bcols:
                    if b[c] != b[c]:
                        cells += f"{'n/a':>15}"
                    elif c == "activity":
                        cells += f"{b[c]:>15.3f}"
                    else:
                        cells += f"{b[c]:>15.0%}"
        print(f"  {seat_label(seat, names):<28}{cells}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv", type=Path)
    p.add_argument("--events", type=Path, help="lesson events CSV (t_seconds,label)")
    p.add_argument("--out", type=Path, help="output PNG (default: next to the CSV)")
    p.add_argument("--seats-csv", type=Path, help="per-seat CSV from run --seats (consent required)")
    p.add_argument("--names", type=Path, help="seat_id,name CSV of consenting students")
    p.add_argument("--behaviour-csv", type=Path, help="per-seat behaviour CSV from run --seats")
    p.add_argument("--max-activity", type=float, default=None,
                   help="activity threshold drawn on the behaviour plot (default: BehaviourThresholds)")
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

    behaviour_rows = read_behaviour_csv(args.behaviour_csv) if args.behaviour_csv else []
    if args.behaviour_csv:
        if behaviour_rows:
            behaviour_png = out.with_suffix(".behaviour.png")
            if args.max_activity is None:
                from .behaviour import BehaviourThresholds

                args.max_activity = BehaviourThresholds().max_activity
            plot_behaviour(behaviour_rows, behaviour_png,
                           f"{args.behaviour_csv.name} - class participation", events,
                           args.max_activity)
            print(f"Saved behaviour plot to {behaviour_png}")
        else:
            print("Behaviour CSV has no rows.")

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
        print_seat_table(seat_summary(seat_rows), names,
                         behaviour_summary(behaviour_rows) if behaviour_rows else None)
        print(f"Saved per-student plot to {seats_png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
