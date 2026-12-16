"""Scripted test protocol (ground truth without other people) and metrics."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Iterable, Sequence

from .classifier import ATTENTIVE_STATES, State


@dataclass(frozen=True)
class Step:
    instruction: str
    expected: State
    seconds: float
    tag: str = ""  # class-level sub-label / behaviour for back-view recordings (e.g. "writing")


    # Step 2 = where a teacher beside the screen would be; a bigger turn (60+ deg) loses the face.
DEFAULT_PROTOCOL: tuple[Step, ...] = (
    Step("Look at the screen", State.ATTENTIVE, 20),
    Step("Look just beside the screen (20-30 deg)", State.ATTENTIVE, 15),
    Step("Look far to the side, e.g. at a neighbour", State.DISTRACTED, 15),
    Step("Look down at your desk as if writing", State.HEAD_DOWN, 15),
    Step("Face the screen with your EYES CLOSED until the beep", State.EYES_CLOSED, 15),
    Step("Leave the camera view", State.ABSENT, 10),
    Step("Look at the screen again", State.ATTENTIVE, 15),
)


# Stage 2 self-test from the back cabinet (C220, --view back), one seat per recording.
# `expected` follows the back-view rules in attention/classlevel/label.py (profile or face toward
# the camera -> UNKNOWN; DISTRACTED is never produced); `tag` is the finer ground truth for the
# sub-labels (writing / resting / laptop_active / laptop_passive) and behaviour flags.
BACK_VIEW_PROTOCOL: tuple[Step, ...] = (
    Step("Look at the board / teacher", State.ATTENTIVE, 20, "attentive"),
    Step("Look at your laptop screen", State.UNKNOWN, 20, "laptop"),
    Step("Type on your laptop", State.UNKNOWN, 20, "laptop_active"),
    Step("Write on paper (notebook on the desk)", State.HEAD_DOWN, 20, "writing"),
    Step("Use your phone", State.UNKNOWN, 15, "phone"),
    Step("Turn around toward the back of the room", State.UNKNOWN, 15, "turned"),
    Step("Stand up, face the front", State.ATTENTIVE, 10, "standing"),
    Step("Sit still, look at the board", State.ATTENTIVE, 20, "still"),
    Step("Fidget (shift, move), keep looking at the board", State.ATTENTIVE, 20, "fidget"),
    Step("Head on your arms on the desk (sleep pose)", State.HEAD_DOWN, 60, "resting"),
    Step("Hands off the keyboard, lean back, watch the screen", State.UNKNOWN, 130, "laptop_passive"),
    Step("Leave the camera view", State.ABSENT, 10, "absent"),
    Step("Look at the board again", State.ATTENTIVE, 15, "attentive"),
)

PROTOCOLS: dict[str, tuple[Step, ...]] = {"webcam": DEFAULT_PROTOCOL, "back": BACK_VIEW_PROTOCOL}


class Protocol:
    """Maps elapsed time to the step the user should be doing.

    The first `grace` seconds of each step are unscored (the person is still moving).
    """

    def __init__(self, steps: Sequence[Step] = DEFAULT_PROTOCOL, grace: float = 3.0):
        self.steps = tuple(steps)
        self.grace = grace
        self.duration = sum(s.seconds for s in self.steps)

    def step_at(self, elapsed: float) -> tuple[int, Step, float] | None:
        """Return (index, step, seconds remaining in step), or None when finished."""
        start = 0.0
        for i, step in enumerate(self.steps):
            if elapsed < start + step.seconds:
                return i, step, start + step.seconds - elapsed
            start += step.seconds
        return None

    def expected_at(self, elapsed: float) -> State | None:
        found = self.step_at(elapsed)
        if found is None:
            return None
        _, step, remaining = found
        in_step = step.seconds - remaining
        return step.expected if in_step >= self.grace else None


def _durations(times: Sequence[float]) -> list[float]:
    """Time each sample represents (gap to the next sample; last gets the median gap)."""
    if not times:
        return []
    gaps = [b - a for a, b in zip(times, times[1:])]
    last = sorted(gaps)[len(gaps) // 2] if gaps else 1.0
    return gaps + [last]


def state_shares(times: Sequence[float], states: Sequence[State]) -> dict[State, float]:
    """Fraction of total time spent in each state (time-weighted, robust to fps drops)."""
    totals: dict[State, float] = defaultdict(float)
    for d, s in zip(_durations(times), states):
        totals[s] += d
    total = sum(totals.values()) or 1.0
    return {s: totals[s] / total for s in State if totals[s] > 0}


def attention_share(times: Sequence[float], states: Sequence[State]) -> float:
    shares = state_shares(times, states)
    return sum(v for s, v in shares.items() if s in ATTENTIVE_STATES)


@dataclass(frozen=True)
class Evaluation:
    accuracy: float
    n: int
    confusion: dict[State, Counter]  # expected -> Counter(predicted)

    def format(self) -> str:
        lines = [f"Accuracy: {self.accuracy:.1%} over {self.n} scored frames", ""]
        cols = list(State)
        lines.append("expected \\ predicted".ljust(22) + "".join(f"{c.value:>12}" for c in cols))
        for exp in cols:
            row = self.confusion.get(exp)
            if row:
                lines.append(f"{exp.value:<22}" + "".join(f"{row[c]:>12}" for c in cols))
        return "\n".join(lines)


def evaluate(pairs: Iterable[tuple[State | None, State]]) -> Evaluation:
    """Compare (expected, predicted) pairs; pairs with expected=None are skipped."""
    confusion: dict[State, Counter] = defaultdict(Counter)
    correct = n = 0
    for expected, predicted in pairs:
        if expected is None:
            continue
        confusion[expected][predicted] += 1
        n += 1
        correct += expected == predicted
    return Evaluation(correct / n if n else 0.0, n, dict(confusion))
