"""Pseudonymous student roster for the seating experiment.

`students.csv` comes from the (separate) MBTI web system: `student_id,mbti,consent`, optionally with
`e_pct,s_pct,t_pct,j_pct` = the % preference for E, S, T and J (0-100) the MBTI system reports. When given,
these are used as the probability of each letter, so borderline students (e.g. 52% E) count as uncertain
(an approximation; see docs/mbti-grouping-evidence.md).
MBTI is always self-reported by the student -- it is never inferred from video.
Only students with consent are kept, and ids are pseudonyms (no real names in analysis files).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

MBTI_TYPES = tuple(
    a + b + c + d for a in "EI" for b in "SN" for c in "TF" for d in "JP"
)
CONSENT_YES = {"yes", "y", "true", "1"}


PCT_COLUMNS = ("e_pct", "s_pct", "t_pct", "j_pct")

Probs = tuple[float, float, float, float]


@dataclass(frozen=True)
class Student:
    student_id: str
    mbti: str
    probs: Probs | None = None  # (P(E), P(S), P(T), P(J)); None = letters taken as certain


def axes(mbti: str) -> tuple[int, int, int, int]:
    """1 for E, S, T, J; 0 for I, N, F, P."""
    mbti = mbti.upper()
    if mbti not in MBTI_TYPES:
        raise ValueError(f"invalid MBTI type {mbti!r}")
    return tuple(int(ch in "ESTJ") for ch in mbti)  # type: ignore[return-value]


def student_probs(s: Student) -> Probs:
    """(P(E), P(S), P(T), P(J)): the strength-based probabilities, or 0/1 from the letters."""
    if s.probs is not None:
        return s.probs
    return tuple(float(x) for x in axes(s.mbti))  # type: ignore[return-value]


def _parse_probs(row: dict[str, str], mbti: str, where: str) -> Probs | None:
    vals = [row.get(c, "") for c in PCT_COLUMNS]
    if not any(vals):
        return None
    if not all(vals):
        raise ValueError(f"{where}: give all of {','.join(PCT_COLUMNS)} or none")
    probs = []
    for col, raw, bit in zip(PCT_COLUMNS, vals, axes(mbti)):
        try:
            pct = float(raw)
        except ValueError:
            raise ValueError(f"{where}: {col} {raw!r} is not a number") from None
        if not 0 <= pct <= 100:
            raise ValueError(f"{where}: {col} {pct:g} outside 0..100")
        if (bit and pct < 50) or (not bit and pct > 50):
            raise ValueError(f"{where}: {col} {pct:g} contradicts type {mbti}")
        probs.append(pct / 100)
    return tuple(probs)  # type: ignore[return-value]


def load_roster(path: str | Path) -> list[Student]:
    """Consenting students from a `student_id,mbti,consent[,e_pct,s_pct,t_pct,j_pct]` CSV (header required)."""
    students: list[Student] = []
    seen: set[str] = set()
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        fields = {f.strip().lower() for f in (reader.fieldnames or [])}
        missing = {"student_id", "mbti", "consent"} - fields
        if missing:
            raise ValueError(f"{path}: header must contain student_id,mbti,consent (missing {sorted(missing)})")
        for n, raw in enumerate(reader, start=2):
            row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
            if not any(row.values()):
                continue
            sid, mbti = row["student_id"], row["mbti"].upper()
            if not sid:
                raise ValueError(f"{path}:{n}: empty student_id")
            if mbti not in MBTI_TYPES:
                raise ValueError(f"{path}:{n}: invalid MBTI type {row['mbti']!r} for {sid}")
            if sid in seen:
                raise ValueError(f"{path}:{n}: duplicate student_id {sid}")
            seen.add(sid)
            probs = _parse_probs(row, mbti, f"{path}:{n}")
            if row["consent"].lower() in CONSENT_YES:
                students.append(Student(sid, mbti, probs))
    return students
