"""Pseudonymous student roster for the grouping (seating) experiment.

`students.csv` comes from the (separate) questionnaire web system. Personality is measured with the Big Five
short form TIPI-J (Japanese Ten Item Personality Inventory, Oshio, Abe & Cutrone 2012): 10 answers on a 1-7
scale, two per trait. The CSV has `student_id,consent` plus EITHER the five trait scores
`extraversion,agreeableness,conscientiousness,neuroticism,openness` (2-14 each) OR the raw answers
`tipi1..tipi10` (1-7 each), which are scored here (see `tipi_scores`) exactly as in the official paper:
reverse the negatively keyed item (8 - answer), then sum the two items of each trait (range 2-14).

The grouping rules need "high" / "low" per trait. High = above the median of the consenting students in the
roster. Two items per trait are noisy, so a student near the median is uncertain: P(high) =
Phi((score - median) / SEM_trait), with SEM_trait = SD * sqrt(1 - test-retest r) from the paper's own
statistics (NORMS; docs/grouping-evidence.md). These probabilities feed seating.py in the slot order of `Probs`.

Scores are always self-reported by the student -- never inferred from video.
Only students with consent are kept, and ids are pseudonyms (no real names in analysis files).
"""

from __future__ import annotations

import csv
import math
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

TRAITS = ("extraversion", "agreeableness", "conscientiousness", "neuroticism", "openness")
TRAIT_RANGE = (2.0, 14.0)  # TIPI-J: two items of 1..7
ITEM_RANGE = (1.0, 7.0)
ITEM_COLUMNS = tuple(f"tipi{i}" for i in range(1, 11))
# TIPI-J key: trait -> (positive item, reversed item), 1-based. Trait = item_pos + (8 - item_rev).
TIPI_KEY = {
    "extraversion": (1, 6),
    "agreeableness": (7, 2),
    "conscientiousness": (3, 8),
    "neuroticism": (4, 9),
    "openness": (5, 10),
}
# Official TIPI-J statistics, 小塩・阿部・カトローニ (2012) パーソナリティ研究 21, 40-52:
# mean and SD of the 2..14 trait score (Table 3, n = 902 Japanese university students) and the
# two-week test-retest correlation (n = 149).
NORMS = {  # trait: (mean, sd, test-retest r)
    "extraversion": (7.83, 2.97, 0.86),
    "agreeableness": (9.48, 2.16, 0.79),
    "conscientiousness": (6.14, 2.41, 0.64),
    "neuroticism": (9.21, 2.48, 0.73),
    "openness": (8.03, 2.48, 0.84),
}
# Standard error of measurement per trait (classical test theory): SEM = SD * sqrt(1 - r_retest).
SEM = {t: sd * math.sqrt(1 - r) for t, (_, sd, r) in NORMS.items()}
CONSENT_YES = {"yes", "y", "true", "1"}

Traits = tuple[float, float, float, float, float]  # in TRAITS order
# Slots used by the grouping rules: (P(high E), P(low O), P(low A), P(high C)).
# The order matches the rules' internal count order (E band, O mix, A presence, C presence).
Probs = tuple[float, float, float, float]


@dataclass(frozen=True)
class Student:
    student_id: str
    probs: Probs
    traits: Traits | None = None


def tipi_scores(items: Sequence[float]) -> Traits:
    """Ten TIPI-J answers (1..7, questionnaire order) -> five trait scores (2..14) in TRAITS order."""
    if len(items) != 10:
        raise ValueError(f"TIPI-J needs 10 answers, got {len(items)}")
    lo, hi = ITEM_RANGE
    for i, v in enumerate(items, start=1):
        if not lo <= v <= hi:
            raise ValueError(f"tipi{i} = {v:g} outside {lo:g}..{hi:g}")
    return tuple(items[pos - 1] + (8 - items[rev - 1])  # type: ignore[return-value]
                 for pos, rev in (TIPI_KEY[t] for t in TRAITS))


def _phi(z: float) -> float:
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def class_probs(traits: Sequence[Traits], sem: dict[str, float] | float | None = None) -> list[Probs]:
    """Rule probabilities per student, relative to this group of students' medians.

    sem: per-trait measurement error (default: SEM from the official TIPI-J statistics), or one number.
    """
    if not traits:
        return []
    sem = SEM if sem is None else sem
    sems = [sem[t] if isinstance(sem, dict) else float(sem) for t in TRAITS]
    med = [statistics.median(t[k] for t in traits) for k in range(len(TRAITS))]
    ie, ia, ic, io = (TRAITS.index(n) for n in ("extraversion", "agreeableness", "conscientiousness", "openness"))

    def high(t: Traits, k: int) -> float:
        return _phi((t[k] - med[k]) / sems[k])

    return [(high(t, ie), 1 - high(t, io), 1 - high(t, ia), high(t, ic)) for t in traits]


def student_probs(s: Student) -> Probs:
    """(P(high E), P(low O), P(low A), P(high C))."""
    return s.probs


def flags(p: Probs) -> tuple[int, int, int, int]:
    """Rounded 0/1 view of the probabilities (>= 0.5 -> 1), used by the letter-style score and tiers."""
    return tuple(int(x >= 0.5) for x in p)  # type: ignore[return-value]


def _number(raw: str, col: str, where: str, rng: tuple[float, float]) -> float:
    try:
        v = float(raw)
    except ValueError:
        raise ValueError(f"{where}: {col} {raw!r} is not a number") from None
    if not rng[0] <= v <= rng[1]:
        raise ValueError(f"{where}: {col} {v:g} outside {rng[0]:g}..{rng[1]:g}")
    return v


def _row_traits(row: dict[str, str], mode: str, where: str) -> Traits:
    if mode == "traits":
        vals = [row.get(c, "") for c in TRAITS]
        if not all(vals):
            raise ValueError(f"{where}: missing trait score(s); give all of {','.join(TRAITS)}")
        return tuple(_number(v, c, where, TRAIT_RANGE) for c, v in zip(TRAITS, vals))  # type: ignore[return-value]
    vals = [row.get(c, "") for c in ITEM_COLUMNS]
    if not all(vals):
        raise ValueError(f"{where}: missing answer(s); give all of tipi1..tipi10")
    return tipi_scores([_number(v, c, where, ITEM_RANGE) for c, v in zip(ITEM_COLUMNS, vals)])


def load_roster(path: str | Path, sem: dict[str, float] | float | None = None) -> list[Student]:
    """Consenting students from `student_id,consent` + trait scores or tipi1..tipi10 (header required)."""
    rows: list[tuple[str, Traits]] = []
    seen: set[str] = set()
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        fields = {f.strip().lower() for f in (reader.fieldnames or [])}
        missing = {"student_id", "consent"} - fields
        if missing:
            raise ValueError(f"{path}: header must contain student_id,consent (missing {sorted(missing)})")
        if set(TRAITS) <= fields:
            mode = "traits"
        elif set(ITEM_COLUMNS) <= fields:
            mode = "items"
        else:
            raise ValueError(f"{path}: header must contain the trait columns {','.join(TRAITS)} "
                             "or the answers tipi1..tipi10")
        for n, raw in enumerate(reader, start=2):
            row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
            if not any(row.values()):
                continue
            sid = row["student_id"]
            if not sid:
                raise ValueError(f"{path}:{n}: empty student_id")
            if sid in seen:
                raise ValueError(f"{path}:{n}: duplicate student_id {sid}")
            seen.add(sid)
            if row["consent"].lower() not in CONSENT_YES:
                continue  # no consent: do not even parse the answers
            rows.append((sid, _row_traits(row, mode, f"{path}:{n}")))
    probs = class_probs([t for _, t in rows], sem)
    return [Student(sid, p, t) for (sid, t), p in zip(rows, probs)]
