"""Plot a session CSV: state timeline band + rolling attention %.

    python -m attention.report runs/session_xxx.csv [--window 10] [--out plot.png]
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
from matplotlib.patches import Patch  # noqa: E402

from .classifier import ATTENTIVE_STATES, State  # noqa: E402
from .evaluation import attention_share, state_shares  # noqa: E402

COLORS = {
    State.ATTENTIVE: "#3cc83c",
    State.DISTRACTED: "#ff8c00",
    State.HEAD_DOWN: "#00a0ff",
    State.EYES_CLOSED: "#c800c8",
    State.ABSENT: "#999999",
    State.UNKNOWN: "#d4c34a",
}


def load(path: Path) -> tuple[np.ndarray, list[State]]:
    with path.open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    return np.array([float(r["t"]) for r in rows]), [State(r["state"]) for r in rows]


def rolling_attention(times: np.ndarray, states: list[State], window: float) -> np.ndarray:
    """Share of frames in the trailing `window` seconds that are attentive (in %)."""
    att = np.array([s in ATTENTIVE_STATES for s in states], dtype=float)
    cum = np.concatenate([[0.0], np.cumsum(att)])
    start = np.searchsorted(times, times - window, side="left")
    idx = np.arange(len(times)) + 1
    return 100 * (cum[idx] - cum[start]) / (idx - start)


def plot(times, states, window: float, out: Path, title: str) -> None:
    fig, (ax_band, ax_curve) = plt.subplots(
        2, 1, figsize=(12, 4.5), sharex=True, gridspec_kw={"height_ratios": [1, 3]})
    ends = np.append(times[1:], times[-1] + (np.median(np.diff(times)) if len(times) > 1 else 1))
    for t0, t1, s in zip(times, ends, states):
        ax_band.axvspan(t0, t1, color=COLORS[s], linewidth=0)
    ax_band.set_yticks([])
    ax_band.set_title(title)
    present = [s for s in State if s in set(states)]
    ax_band.legend(handles=[Patch(color=COLORS[s], label=s.value) for s in present],
                   loc="upper center", bbox_to_anchor=(0.5, -0.05), ncol=len(present),
                   frameon=False, fontsize=8)

    ax_curve.plot(times, rolling_attention(times, states, window), color="#2a6fdb")
    ax_curve.set_ylim(0, 105)
    ax_curve.set_ylabel(f"Attention % (last {window:g}s)")
    ax_curve.set_xlabel("Time (s)")
    ax_curve.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv", type=Path)
    p.add_argument("--window", type=float, default=10.0, help="rolling window in seconds")
    p.add_argument("--out", type=Path, help="output PNG (default: next to the CSV)")
    args = p.parse_args(argv)

    times, states = load(args.csv)
    if not states:
        print("CSV has no rows.")
        return 1
    out = args.out or args.csv.with_suffix(".png")
    shares = state_shares(list(times), states)
    plot(times, states, args.window, out,
         f"{args.csv.name} - attention {attention_share(list(times), states):.0%}")
    for s, v in shares.items():
        print(f"  {s.value:<12} {v:6.1%}")
    print(f"Saved plot to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
