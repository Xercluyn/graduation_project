import random

import pytest

from attention.classlevel.roster import MBTI_TYPES, Student, axes, load_roster
from attention.classlevel.seating import (
    assign,
    imbalance,
    main,
    table_of,
    write_seating,
)
from attention.classlevel.seats import Seat, SeatMap, load_names


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def synthetic_roster(n=40, seed=1):
    rng = random.Random(seed)
    return [Student(f"S{i:02d}", rng.choice(MBTI_TYPES)) for i in range(n)]


def seats(tables="ABCD", per_table=10):
    return [f"{t}{i}" for t in tables for i in range(1, per_table + 1)]


# ---------- roster ----------

def test_mbti_types_and_axes():
    assert len(MBTI_TYPES) == 16 and len(set(MBTI_TYPES)) == 16
    assert axes("ESTJ") == (1, 1, 1, 1)
    assert axes("infp") == (0, 0, 0, 0)
    with pytest.raises(ValueError):
        axes("XXXX")


def test_load_roster_keeps_only_consenting(tmp_path):
    p = write(tmp_path / "s.csv",
              "student_id,mbti,consent\nS1,intj,yes\nS2,ENFP,no\nS3,ISTP,Y\nS4,ESFJ,TRUE\n"
              "S5,INFJ,1\nS6,ENTP,\n\n")
    assert load_roster(p) == [Student("S1", "INTJ"), Student("S3", "ISTP"),
                              Student("S4", "ESFJ"), Student("S5", "INFJ")]


@pytest.mark.parametrize("body, match", [
    ("S1,ABCD,yes\n", "invalid MBTI"),
    ("S1,INTJ,yes\nS1,ENFP,yes\n", "duplicate"),
    (",INTJ,yes\n", "empty student_id"),
])
def test_load_roster_validation(tmp_path, body, match):
    p = write(tmp_path / "s.csv", "student_id,mbti,consent\n" + body)
    with pytest.raises(ValueError, match=match):
        load_roster(p)


def test_load_roster_requires_header(tmp_path):
    with pytest.raises(ValueError, match="header"):
        load_roster(write(tmp_path / "s.csv", "S1,INTJ,yes\n"))


# ---------- seating ----------

def test_table_of():
    assert table_of("A12") == "A"
    assert table_of("BB3") == "BB"
    with pytest.raises(ValueError):
        table_of("12")


@pytest.mark.parametrize("mode", ["mbti", "random"])
def test_every_student_seated_once(mode):
    students = synthetic_roster(35)
    seat_ids = seats()
    a = assign(students, seat_ids, mode, seed=3)
    assert sorted(a.values()) == sorted(s.student_id for s in students)
    assert set(a) <= set(seat_ids)
    assert len(a) == len(set(a))  # dict keys: no seat reused


def test_too_many_students():
    with pytest.raises(ValueError, match="seats"):
        assign(synthetic_roster(11), seats("A", 10), "random")


def test_unknown_mode():
    with pytest.raises(ValueError):
        assign(synthetic_roster(3), seats("A", 5), "smart")


@pytest.mark.parametrize("mode", ["mbti", "random"])
def test_seed_reproducible(mode):
    students = synthetic_roster()
    assert assign(students, seats(), mode, 7) == assign(students, seats(), mode, 7)


def test_random_seeds_differ():
    students = synthetic_roster()
    assert assign(students, seats(), "random", 1) != assign(students, seats(), "random", 2)


def test_mbti_balances_better_than_random():
    students = synthetic_roster(40)
    seat_ids = seats("ABCD", 10)
    for seed in range(3):
        m = imbalance(assign(students, seat_ids, "mbti", seed), students)
        r = imbalance(assign(students, seat_ids, "random", seed), students)
        assert m < r


def test_imbalance_values():
    students = [Student("a", "ESTJ"), Student("b", "INFP"), Student("c", "ESTJ"), Student("d", "ESTJ")]
    # table A: one ESTJ + one INFP -> perfectly balanced
    assert imbalance({"A1": "a", "A2": "b"}, students) == 0
    # table B: two ESTJ -> |2 - 1| on each of the 4 axes
    assert imbalance({"B1": "c", "B2": "d"}, students) == 4


def test_write_load_roundtrip(tmp_path):
    a = assign(synthetic_roster(8), seats("AB", 5), "mbti")
    out = tmp_path / "seating.csv"
    write_seating(a, out)
    assert out.read_text(encoding="utf-8").splitlines()[0] == "seat_id,student_id"
    assert load_names(out) == a


def test_cli_section_filter(tmp_path, capsys):
    roster = tmp_path / "s.csv"
    roster.write_text("student_id,mbti,consent\n" + "".join(
        f"{s.student_id},{s.mbti},yes\n" for s in synthetic_roster(12)), encoding="utf-8")
    sm = tmp_path / "seats.json"
    SeatMap([Seat(sid, float(i), 0.0) for i, sid in enumerate(seats("ABC", 6))], (100, 100)).save(sm)
    out = tmp_path / "next.csv"
    assert main(["--roster", str(roster), "--seats", str(sm), "--section", "a,B",
                 "--mode", "mbti", "--out", str(out)]) == 0
    a = load_names(out)
    assert len(a) == 12 and {table_of(s) for s in a} <= {"A", "B"}
    assert "random baseline" in capsys.readouterr().out
