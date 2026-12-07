import random

import pytest

from attention.classlevel.roster import MBTI_TYPES, Student, axes, load_roster
from attention.classlevel.seating import (
    assign,
    _table_cost,
    imbalance,
    main,
    table_of,
    table_rules,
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
    # table B: two ESTJ -> E excess 2 - 4/3 (x2.0) + S/N |2 - 1| (x1.0); F/J rules skip tables < 3
    assert imbalance({"B1": "c", "B2": "d"}, students) == pytest.approx(2 * (2 / 3) + 1)


def _ax(*types):
    return [axes(x) for x in types]


def test_all_extravert_table_costs_more():
    assert _table_cost(_ax("ESTJ", "ENFP", "ESFJ", "ENTP")) > _table_cost(_ax("ESTJ", "INFP", "ESFJ", "INTP"))
    assert _table_cost(_ax("ISTJ", "INFP", "ISFJ", "INTP")) > _table_cost(_ax("ESTJ", "INFP", "ESFJ", "INTP"))


def test_missing_feeling_or_judging_penalised():
    with_both = _ax("ESTJ", "INFP", "ISFP", "ENTP")
    no_f = _ax("ESTJ", "INTP", "ISTP", "ENTP")
    no_j = _ax("ESTP", "INFP", "ISFP", "ENTP")
    assert _table_cost(no_f) > _table_cost(with_both)
    assert _table_cost(no_j) > _table_cost(with_both)
    assert not table_rules(no_f)["has_F"] and not table_rules(no_j)["has_J"]
    assert all(table_rules(with_both).values())


def test_mbti_mode_meets_rules_on_every_table():
    students = synthetic_roster(40)
    by_id = {s.student_id: s for s in students}
    for seed in range(3):
        a = assign(students, seats("ABCD", 10), "mbti", seed)
        tables = {}
        for seat, sid in a.items():
            tables.setdefault(table_of(seat), []).append(axes(by_id[sid].mbti))
        for members in tables.values():
            r = table_rules(members)
            assert r["ei_mix"] and r["has_F"] and r["has_J"], (seed, r)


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


@pytest.mark.parametrize("types, tier", [
    (["ENFJ", "ESTP", "ISTJ", "INFP", "INTP"], 1),
    (["ESTJ", "ENTP", "INTJ", "INTP", "ENTJ"], 3),  # no F
    (["ENFP", "ESTP", "ISFP", "INFP", "ESFP"], 3),  # no J
    (["ENFJ", "ENTP", "INFJ", "INTP", "INFP"], 2),  # all N
    (["ENFJ", "ESTJ", "ESFP", "ENTP", "INFJ"], 3),  # 4/5 extraverts
])
def test_table_tier_examples(types, tier):
    from attention.classlevel.seating import table_tier
    assert table_tier([axes(t) for t in types]) == tier


@pytest.mark.parametrize("types, score", [
    (["ENFJ", "ESTP", "ISTJ", "INFP", "INTP"], 8.8 / 9 * 100),  # tier 1
    (["ESTJ", "ENTP", "INTJ", "INTP", "ENTJ"], 5.4 / 9 * 100),  # no F
    (["ENFP", "ESTP", "ISFP", "INFP", "ESFP"], 5.8 / 9 * 100),  # no J
    (["ENFJ", "ENTP", "INFJ", "INTP", "INFP"], 8.0 / 9 * 100),  # all N
    (["ENFJ", "ESTJ", "ESFP", "ENTP", "INFJ"], 6.8 / 9 * 100),  # 4/5 extraverts
])
def test_table_score_examples(types, score):
    from attention.classlevel.seating import table_score
    assert table_score([axes(t) for t in types]) == pytest.approx(score)


def test_score_agrees_with_tiers():
    from attention.classlevel.seating import table_score, table_tier
    rng = random.Random(0)
    for _ in range(2000):
        m = [axes(rng.choice(MBTI_TYPES)) for _ in range(rng.randint(1, 10))]
        tier, score = table_tier(m), table_score(m)
        assert 0 <= score <= 100
        if tier == 1:
            assert score > 800 / 9
        elif tier == 2:
            assert score == pytest.approx(800 / 9)
        else:
            assert score <= 700 / 9 + 1e-9


def test_layout_score_mbti_beats_random():
    from attention.classlevel.seating import layout_score
    students = synthetic_roster(40)
    m = layout_score(assign(students, seats("ABCD", 10), "mbti", 0), students)
    r = layout_score(assign(students, seats("ABCD", 10), "random", 0), students)
    assert m >= r and m > 800 / 9


# ---------- preference strengths (probabilistic standard) ----------

import itertools

from attention.classlevel.roster import student_probs
from attention.classlevel.seating import (
    layout_score_expected,
    table_score,
    table_score_expected,
    table_tier,
    table_tier3_risk,
)


def random_probs(rng, n):
    return [tuple(rng.random() for _ in range(4)) for _ in range(n)]


def brute_force(probs):
    """Exact expected score and tier-3 risk by enumerating every letter outcome."""
    exp_score = risk = 0.0
    for bits in itertools.product((0, 1), repeat=4 * len(probs)):
        weight = 1.0
        members = []
        for i, p in enumerate(probs):
            b = bits[4 * i: 4 * i + 4]
            for k in range(4):
                weight *= p[k] if b[k] else 1 - p[k]
            members.append(b)
        exp_score += weight * table_score(members)
        risk += weight * (table_tier(members) == 3)
    return exp_score, risk


def test_letters_only_expected_equals_score():
    rng = random.Random(0)
    for _ in range(300):
        m = [axes(rng.choice(MBTI_TYPES)) for _ in range(rng.randint(0, 10))]
        probs = [tuple(float(x) for x in a) for a in m]
        assert table_score_expected(probs) == pytest.approx(table_score(m))
        assert table_tier3_risk(probs) == (1.0 if m and table_tier(m) == 3 else 0.0)


@pytest.mark.parametrize("n", [1, 2, 3, 4])  # 2^(4n) outcomes: n=5 alone takes ~40 s
def test_dp_matches_brute_force(n):
    rng = random.Random(n)
    for _ in range(3):
        probs = random_probs(rng, n)
        score, risk = brute_force(probs)
        assert table_score_expected(probs) == pytest.approx(score)
        assert table_tier3_risk(probs) == pytest.approx(risk)


def test_borderline_only_f_is_risky():
    # four clear T students plus one 52% F student (P(T)=0.48); E/I, J, S/N all clearly fine
    probs = [(1.0, 1.0, 1.0, 1.0), (1.0, 0.0, 1.0, 0.0), (0.0, 1.0, 1.0, 1.0),
             (0.0, 0.0, 1.0, 0.0), (0.0, 1.0, 0.48, 1.0)]
    assert table_tier3_risk(probs) > 0.4
    sure = probs[:4] + [(0.0, 1.0, 0.0, 1.0)]
    assert table_tier3_risk(sure) == 0.0
    assert table_score_expected(probs) < table_score_expected(sure)


def roster_with_strengths(n=40, seed=5):
    rng = random.Random(seed)
    out = []
    for i in range(n):
        t = rng.choice(MBTI_TYPES)
        probs = tuple((50 + rng.random() * 50 if bit else rng.random() * 50) / 100 for bit in axes(t))
        out.append(Student(f"S{i:02d}", t, probs))
    return out


def test_mbti_lowers_risk_with_strengths():
    students = roster_with_strengths()
    seat_ids = seats("ABCDEFGH", 5)  # small groups of 5: rules actually bind
    from attention.classlevel.seating import _tables_probs

    def total_risk(a):
        return sum(table_tier3_risk(m) for m in _tables_probs(a, students).values())

    for seed in range(3):
        m = assign(students, seat_ids, "mbti", seed)
        r = assign(students, seat_ids, "random", seed)
        assert total_risk(m) < total_risk(r)
        assert layout_score_expected(m, students) > layout_score_expected(r, students)


def test_student_probs_default_from_letters():
    assert student_probs(Student("a", "ESTJ")) == (1.0, 1.0, 1.0, 1.0)
    assert student_probs(Student("b", "INFP")) == (0.0, 0.0, 0.0, 0.0)
    assert student_probs(Student("c", "INFP", (0.4, 0.3, 0.2, 0.1))) == (0.4, 0.3, 0.2, 0.1)


def test_load_roster_strength_columns(tmp_path):
    p = write(tmp_path / "s.csv",
              "student_id,mbti,consent,e_pct,s_pct,t_pct,j_pct\n"
              "S1,ESTJ,yes,52,80,60,100\n"
              "S2,INFP,yes,,,,\n"
              "S3,INTJ,yes,50,10,70,55\n")
    a, b, c = load_roster(p)
    assert a.probs == pytest.approx((0.52, 0.80, 0.60, 1.0))
    assert b.probs is None and b == Student("S2", "INFP")
    assert c.probs == pytest.approx((0.50, 0.10, 0.70, 0.55))


@pytest.mark.parametrize("cols, match", [
    ("52,80,60,", "all of"),
    ("52,80,abc,60", "not a number"),
    ("152,80,60,60", "outside"),
    ("40,80,60,60", "contradicts"),  # E letter with < 50% E
])
def test_load_roster_strength_validation(tmp_path, cols, match):
    p = write(tmp_path / "s.csv", f"student_id,mbti,consent,e_pct,s_pct,t_pct,j_pct\nS1,ESTJ,yes,{cols}\n")
    with pytest.raises(ValueError, match=match):
        load_roster(p)


def test_group_size_warnings():
    from attention.classlevel.seating import group_size_warnings
    assert group_size_warnings(seats("AB", 5)) == []
    w = group_size_warnings(seats("A", 10) + seats("B", 3))
    assert len(w) == 2 and "group A has 10 seats" in w[0] and "group B has 3 seats" in w[1]
    # 5 seats but only 3 students seated
    w = group_size_warnings(seats("A", 5), {"A1": "x", "A2": "y", "A3": "z"})
    assert w == ["group A has only 3 seated students (fewer than 4)"]


def test_groups_of_five_meet_standard():
    from attention.classlevel.seating import table_tier
    students = synthetic_roster(40)
    by_id = {s.student_id: s for s in students}
    seat_ids = seats("ABCDEFGH", 5)
    for seed in range(3):
        a = assign(students, seat_ids, "mbti", seed)
        groups = {}
        for seat, sid in a.items():
            groups.setdefault(table_of(seat), []).append(axes(by_id[sid].mbti))
        assert len(groups) == 8
        assert all(table_tier(m) <= 2 for m in groups.values())
