"""Tune classifier thresholds by replaying recorded protocol sessions.

    python -m attention.tune runs/session_A.csv runs/session_B.csv [--calibration path] [--save]

Each CSV is replayed with its own calibration (runs/<session>.calibration.json sidecar if
present, else --calibration, else runs/calibration.json). With several sessions it also
reports leave-one-session-out accuracy: thresholds chosen on the other sessions, scored on
the held-out one. A big gap between that and the in-sample accuracy means overfitting.
"""

from __future__ import annotations

import argparse
import csv
import itertools
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Sequence

from .classifier import Calibration, RuleClassifier, State, Thresholds, sidecar_calibration_path
from .evaluation import Evaluation, evaluate
from .features import FaceFeatures

DEFAULT_CALIBRATION = Path("runs/calibration.json")
DEFAULT_SAVE = Path("runs/thresholds.json")

GRID: dict[str, Sequence[float]] = {
    "yaw_tolerance": (15, 20, 25, 30, 35),
    "pitch_up_tolerance": (5, 10, 15, 20),
    "head_down_fraction": (0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
    "eyes_closed_score": (0.3, 0.4, 0.5),
    "eyes_closed_seconds": (1.0, 1.5, 2.0),
}

Frame = tuple[float, "State | None", "FaceFeatures | None"]


@dataclass
class Session:
    path: Path
    calibration: Calibration
    frames: list[Frame]


def _opt_float(value: str | None) -> float | None:
    return float(value) if value not in (None, "") else None


def load_session(path: Path, calibration_override: Path | None = None) -> Session:
    sidecar = sidecar_calibration_path(path)
    calib_path = sidecar if sidecar.exists() else (calibration_override or DEFAULT_CALIBRATION)
    frames: list[Frame] = []
    with path.open(newline="") as fh:
        for row in csv.DictReader(fh):
            expected = State(row["expected"]) if row.get("expected") else None
            features = None
            if row.get("yaw"):
                features = FaceFeatures(
                    yaw=float(row["yaw"]), pitch=float(row["pitch"]), roll=float(row["roll"]),
                    ear=float(row["ear"]), bbox=(0, 0, 0, 0),
                    eye_closed=_opt_float(row.get("eye_closed")),
                )
            frames.append((float(row["t"]), expected, features))
    return Session(path, Calibration.load(calib_path), frames)


def replay(sessions: Sequence[Session], thresholds: Thresholds) -> Evaluation:
    pairs = []
    for s in sessions:
        clf = RuleClassifier(s.calibration, thresholds)
        pairs.extend((exp, clf.update(t, f)) for t, exp, f in s.frames)
    return evaluate(pairs)


def grid_search(sessions: Sequence[Session], base: Thresholds = Thresholds()):
    """Return [(accuracy, thresholds)] sorted best first."""
    keys = list(GRID)
    results = []
    for values in itertools.product(*(GRID[k] for k in keys)):
        th = replace(base, **dict(zip(keys, values)))
        results.append((replay(sessions, th).accuracy, th))
    results.sort(key=lambda r: r[0], reverse=True)
    return results


def _describe(th: Thresholds) -> str:
    return ", ".join(f"{k}={getattr(th, k):g}" for k in GRID)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv", nargs="+", type=Path)
    p.add_argument("--calibration", type=Path, help="calibration for CSVs without a sidecar")
    p.add_argument("--save", nargs="?", const=DEFAULT_SAVE, type=Path,
                   help=f"write best thresholds JSON (default {DEFAULT_SAVE})")
    args = p.parse_args(argv)

    sessions = [load_session(path, args.calibration) for path in args.csv]
    for s in sessions:
        print(f"{s.path}: {len(s.frames)} frames, calibration {s.calibration}")

    baseline = replay(sessions, Thresholds())
    print(f"\nDefault thresholds: accuracy {baseline.accuracy:.1%}")

    results = grid_search(sessions)
    print(f"\nTop 5 of {len(results)} settings:")
    for acc, th in results[:5]:
        print(f"  {acc:6.1%}  {_describe(th)}")

    best_acc, best = results[0]
    print("\nBest setting:\n" + replay(sessions, best).format())

    if len(sessions) > 1:
        print("\nLeave-one-session-out:")
        held_pairs_acc = []
        for i, held in enumerate(sessions):
            others = [s for j, s in enumerate(sessions) if j != i]
            _, th = grid_search(others)[0]
            ev = replay([held], th)
            held_pairs_acc.append((ev.accuracy, ev.n))
            print(f"  held out {held.path.name}: {ev.accuracy:.1%} ({_describe(th)})")
        total = sum(n for _, n in held_pairs_acc) or 1
        print(f"  mean (frame-weighted): {sum(a * n for a, n in held_pairs_acc) / total:.1%}"
              f"  vs in-sample best {best_acc:.1%}")

    if args.save:
        best.save(args.save)
        print(f"\nSaved best thresholds to {args.save}: {asdict(best)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
