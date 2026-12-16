"""backend.app.grouping: group sizes, letters and the wrapper around attention.classlevel.seating."""

import math
from datetime import datetime, timedelta, timezone

import pytest

from attention.classlevel import roster, seating
from backend.app import grouping

NOW = datetime(2026, 12, 16, 9, 30, 15, tzinfo=timezone(timedelta(hours=9)))


def pool(n):
    out = []
    for i in range(n):
        scores = {k: round(1.0 + ((i * (j + 3) * 0.9) % 6.0), 1) for j, k in enumerate("EACNO")}
        out.append({"id": str(251001 + i), "name": f"生徒{i}", "pseudo_id": f"s{i + 1:03d}", "scores": scores})
    return out


@pytest.mark.parametrize("index,letter", [(0, "A"), (1, "B"), (25, "Z"), (26, "AA"), (27, "AB"),
                                          (51, "AZ"), (52, "BA"), (701, "ZZ"), (702, "AAA")])
def test_group_letter(index, letter):
    assert grouping.group_letter(index) == letter


def test_group_sizes_examples():
    assert grouping.group_sizes(16, 5) == [4, 4, 4, 4]
    assert grouping.group_sizes(7, 3) == [3, 2, 2]
    assert grouping.group_sizes(10, 5) == [5, 5]
    assert grouping.group_sizes(11, 5) == [4, 4, 3]
    assert grouping.group_sizes(2, 10) == [2]
    assert grouping.group_sizes(0, 5) == []


def test_group_sizes_properties():
    for n in range(1, 61):
        for k in range(2, 11):
            sizes = grouping.group_sizes(n, k)
            assert len(sizes) == math.ceil(n / k)
            assert sum(sizes) == n
            assert max(sizes) - min(sizes) <= 1
            assert max(sizes) <= k


def test_seat_plan():
    assert grouping.seat_plan(7, 3) == [("A", ["A1", "A2", "A3"]), ("B", ["B1", "B2"]), ("C", ["C1", "C2"])]


def test_traits_are_doubled_in_roster_order():
    traits = grouping.student_traits({"E": 1.0, "A": 2.5, "C": 3.0, "N": 6.5, "O": 7.0})
    assert roster.TRAITS == ("extraversion", "agreeableness", "conscientiousness", "neuroticism", "openness")
    assert traits == (2.0, 5.0, 6.0, 13.0, 14.0)


def test_build_grouping_record_and_export():
    p = pool(16)
    record, export = grouping.build_grouping(p, 5, now=NOW, seed=1)
    assert record["id"] == f"hist-{int(NOW.timestamp() * 1000)}"
    assert record["createdAt"] == "2026/12/16 09:30"
    assert record["layoutId"] == export["layout_id"] == "layout-20261216-093015"
    assert export["created"] == "2026-12-16T09:30:15+09:00"
    seating.validate_groups(export)
    assert [g["letter"] for g in record["groups"]] == ["A", "B", "C", "D"]
    assert [len(g["members"]) for g in record["groups"]] == [4, 4, 4, 4]
    by_id = {s["id"]: s for s in p}
    for g in record["groups"]:
        info = export["groups"][g["letter"]]
        assert info["section"] == "treatment"
        assert [by_id[m["id"]]["pseudo_id"] for m in g["members"]] == [m["student_id"] for m in info["members"]]
        for m in g["members"]:
            assert m["name"] == by_id[m["id"]]["name"] and m["scores"] == by_id[m["id"]]["scores"]


def test_build_grouping_uses_the_library_on_the_whole_class():
    p = pool(12)
    record, export = grouping.build_grouping(p, 4, now=NOW, seed=3)
    traits = [grouping.student_traits(s["scores"]) for s in p]
    students = [roster.Student(s["pseudo_id"], pr, t) for s, pr, t in zip(p, roster.class_probs(traits), traits)]
    seat_ids = [s for _, seats in grouping.seat_plan(12, 4) for s in seats]
    assignment = seating.assign(students, seat_ids, "traits", 3)
    assert seating.groups_seating(export) == assignment


def test_build_grouping_is_reproducible_with_seed():
    a = grouping.build_grouping(pool(15), 4, now=NOW, seed=7)
    b = grouping.build_grouping(pool(15), 4, now=NOW, seed=7)
    assert a == b


def test_many_groups_keep_letter_order():
    record, export = grouping.build_grouping(pool(60), 2, now=NOW, seed=0)
    letters = [g["letter"] for g in record["groups"]]
    assert letters == [grouping.group_letter(i) for i in range(30)]
    assert letters[-4:] == ["AA", "AB", "AC", "AD"]
    seating.validate_groups(export)


def test_needs_two_students():
    with pytest.raises(ValueError):
        grouping.build_grouping(pool(1), 5, now=NOW)
