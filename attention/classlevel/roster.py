"""Pseudonymous student roster for the seating experiment.

`students.csv` comes from the (separate) MBTI web system: `student_id,mbti,consent`.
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


@dataclass(frozen=True)
class Student:
    student_id: str
    mbti: str


def axes(mbti: str) -> tuple[int, int, int, int]:
    """1 for E, S, T, J; 0 for I, N, F, P."""
    mbti = mbti.upper()
    if mbti not in MBTI_TYPES:
        raise ValueError(f"invalid MBTI type {mbti!r}")
    return tuple(int(ch in "ESTJ") for ch in mbti)  # type: ignore[return-value]


def load_roster(path: str | Path) -> list[Student]:
    """Consenting students from a `student_id,mbti,consent` CSV (header required)."""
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
            if row["consent"].lower() in CONSENT_YES:
                students.append(Student(sid, mbti))
    return students
