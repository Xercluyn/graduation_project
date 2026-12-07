import itertools
import random

import pytest

from attention.classlevel.roster import (
    NORMS,
    SEM,
    Student,
    class_probs,
    flags,
    load_roster,
    student_probs,
    tipi_scores,
)
from attention.classlevel.seating import (
    _table_cost,
    _tables_probs,
    assign,
    group_size_warnings,
    imbalance,
    layout_score,
    layout_score_expected,
    main,
    table_of,
    table_rules,
    table_score,
    table_score_expected,
    table_tier,
    table_tier3_risk,
    write_seating,
)
from attention.classlevel.seats import Seat, SeatMap, load_names

# Group members are flags in slot order (high E, low O, low A, high C); "1001" = high E, high O, high A, high C.
ALL_FLAGS = ["".join(b) for b in itertools.product("01", repeat=4)]
TRAIT_HEADER = "student_id,consent,extraversion,agreeableness,conscientiousness,neuroticism,openness\n"


def fl(code):
    return tuple(int(c) for c in code)


def pr(code):
    return tuple(float(c) for c in code)


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def synthetic_roster(n=40, seed=1):
    rng = random.Random(seed)
    return [Student(f"S{i:02d}", pr(rng.choice(ALL_FLAGS))) for i in range(n)]


def seats(tables="ABCD", per_table=10):
    return [f"{t}{i}" for t in tables for i in range(1, per_table + 1)]


# ---------- roster: TIPI-J scoring and probabilities ----------

def test_tipi_scores_key():
    # E = 1 + (8-6), A = 7 + (8-2), C = 3 + (8-8), N = 4 + (8-9), O = 5 + (8-10)
    assert tipi_scores([7, 1, 7, 1, 7, 1, 7, 1, 1, 1]) == (14, 14, 14, 8, 14)
    assert tipi_scores([4] * 10) == (8, 8, 8, 8, 8)
    assert tipi_scores([1, 7, 1, 7, 1, 7, 1, 7, 1, 7]) == (2, 2, 2, 14, 2)


@pytest.mark.parametrize("items, match", [([4] * 9, "10 answers"), ([4] * 9 + [8], "outside")])
def test_tipi_scores_validation(items, match):
    with pytest.raises(ValueError, match=match):
        tipi_scores(items)


def test_class_probs_median_and_slots():
    traits = [(8, 8, 8, 8, 8), (2, 14, 2, 8, 14), (14, 2, 14, 8, 2)]  # median 8 on every trait
    mid, a, b = class_probs(traits)
    assert mid == pytest.approx((0.5, 0.5, 0.5, 0.5))
    # a: low E, high A, low C, high O -> P(high E)~0, P(low O)~0, P(low A)~0, P(high C)~0
    assert all(x < 1e-3 for x in a)
    assert all(x > 1 - 1e-3 for x in b)
    # one SEM above the median -> Phi(1) ~ 0.841 (per-trait SEM)
    (_, _, p) = class_probs([(8, 8, 8, 8, 8), (8, 8, 8, 8, 8), (8 + SEM["extraversion"], 8, 8, 8, 8)])
    assert p[0] == pytest.approx(0.8413, abs=1e-3)
    (_, _, p) = class_probs([(8,) * 5, (8,) * 5, (9, 8, 8, 8, 8)], sem=1.0)  # single-number override
    assert p[0] == pytest.approx(0.8413, abs=1e-3)
    assert class_probs([]) == []


def test_sem_from_official_tipi_j_statistics():
    # 小塩ほか (2012): Table 3 SDs and two-week test-retest r; SEM = SD * sqrt(1 - r)
    assert NORMS["extraversion"] == (7.83, 2.97, 0.86)
    assert NORMS["conscientiousness"] == (6.14, 2.41, 0.64)
    assert SEM["extraversion"] == pytest.approx(1.111, abs=1e-3)
    assert SEM["agreeableness"] == pytest.approx(0.990, abs=1e-3)
    assert SEM["conscientiousness"] == pytest.approx(1.446, abs=1e-3)
    assert SEM["neuroticism"] == pytest.approx(1.289, abs=1e-3)
    assert SEM["openness"] == pytest.approx(0.992, abs=1e-3)


def test_flags_and_student_probs():
    assert flags((0.9, 0.5, 0.49, 0.0)) == (1, 1, 0, 0)
    assert student_probs(Student("a", (0.1, 0.2, 0.3, 0.4))) == (0.1, 0.2, 0.3, 0.4)


def test_load_roster_trait_columns(tmp_path):
    p = write(tmp_path / "s.csv", TRAIT_HEADER +
              "S1,yes,14,8,8,8,8\nS2,no,2,2,2,2,2\nS3,Y,8,8,8,8,8\nS4,TRUE,2,8,8,8,8\n\n")
    s1, s3, s4 = load_roster(p)
    assert [s.student_id for s in (s1, s3, s4)] == ["S1", "S3", "S4"]
    assert s1.traits == (14, 8, 8, 8, 8)
    # median over consenting students only (S2 excluded): E median 8
    assert s3.probs[0] == pytest.approx(0.5)
    assert s1.probs[0] > 0.99 and s4.probs[0] < 0.01


def test_load_roster_tipi_columns(tmp_path):
    header = "student_id,consent," + ",".join(f"tipi{i}" for i in range(1, 11)) + "\n"
    p = write(tmp_path / "s.csv", header + "S1,yes,7,1,7,1,7,1,7,1,1,1\nS2,yes,4,4,4,4,4,4,4,4,4,4\n")
    a, b = load_roster(p)
    assert a.traits == (14, 14, 14, 8, 14) and b.traits == (8, 8, 8, 8, 8)


def test_non_consenting_rows_are_not_parsed(tmp_path):
    p = write(tmp_path / "s.csv", TRAIT_HEADER + "S1,yes,8,8,8,8,8\nS2,no,,,,,\n")
    assert [s.student_id for s in load_roster(p)] == ["S1"]


@pytest.mark.parametrize("body, match", [
    ("S1,yes,8,8,8,8,\n", "missing trait"),
    ("S1,yes,8,8,abc,8,8\n", "not a number"),
    ("S1,yes,8,8,15,8,8\n", "outside"),
    ("S1,yes,8,8,8,8,8\nS1,yes,8,8,8,8,8\n", "duplicate"),
    (",yes,8,8,8,8,8\n", "empty student_id"),
])
def test_load_roster_validation(tmp_path, body, match):
    p = write(tmp_path / "s.csv", TRAIT_HEADER + body)
    with pytest.raises(ValueError, match=match):
        load_roster(p)


@pytest.mark.parametrize("text", ["S1,yes,8,8,8,8,8\n", "student_id,consent,extraversion\nS1,yes,8\n",
                                  "student_id,mbti,consent\nS1,INTJ,yes\n"])
def test_load_roster_requires_header(tmp_path, text):
    with pytest.raises(ValueError, match="header"):
        load_roster(write(tmp_path / "s.csv", text))


# ---------- seating ----------

def test_table_of():
    assert table_of("A12") == "A"
    assert table_of("BB3") == "BB"
    with pytest.raises(ValueError):
        table_of("12")


@pytest.mark.parametrize("mode", ["traits", "random"])
def test_every_student_seated_once(mode):
    students = synthetic_roster(35)
    seat_ids = seats()
    a = assign(students, seat_ids, mode, seed=3)
    assert sorted(a.values()) == sorted(s.student_id for s in students)
    assert set(a) <= set(seat_ids)
    assert len(a) == len(set(a))


def test_too_many_students():
    with pytest.raises(ValueError, match="seats"):
        assign(synthetic_roster(11), seats("A", 10), "random")


def test_unknown_mode():
    with pytest.raises(ValueError):
        assign(synthetic_roster(3), seats("A", 5), "mbti")


@pytest.mark.parametrize("mode", ["traits", "random"])
def test_seed_reproducible(mode):
    students = synthetic_roster()
    assert assign(students, seats(), mode, 7) == assign(students, seats(), mode, 7)


def test_random_seeds_differ():
    students = synthetic_roster()
    assert assign(students, seats(), "random", 1) != assign(students, seats(), "random", 2)


def test_traits_balance_better_than_random():
    students = synthetic_roster(40)
    seat_ids = seats("ABCD", 10)
    for seed in range(3):
        m = imbalance(assign(students, seat_ids, "traits", seed), students)
        r = imbalance(assign(students, seat_ids, "random", seed), students)
        assert m < r


def test_imbalance_values():
    students = [Student("a", pr("1111")), Student("b", pr("0000")), Student("c", pr("1111")),
                Student("d", pr("1111"))]
    assert imbalance({"A1": "a", "A2": "b"}, students) == 0
    # two "1111": E excess 2 - 4/3 (x2.0) + openness |2 - 1| (x1.0); A/C rules skip groups < 3
    assert imbalance({"B1": "c", "B2": "d"}, students) == pytest.approx(2 * (2 / 3) + 1)


def _g(*codes):
    return [fl(c) for c in codes]


def test_all_extravert_group_costs_more():
    assert _table_cost(_g("1111", "1000", "1101", "1010")) > _table_cost(_g("1111", "0000", "1101", "0010"))
    assert _table_cost(_g("0111", "0000", "0101", "0010")) > _table_cost(_g("1111", "0000", "1101", "0010"))


def test_missing_agreeable_or_conscientious_penalised():
    with_both = _g("1111", "0000", "0100", "1010")
    no_a = _g("1111", "0010", "0110", "1010")
    no_c = _g("1110", "0000", "0100", "1010")
    assert _table_cost(no_a) > _table_cost(with_both)
    assert _table_cost(no_c) > _table_cost(with_both)
    assert not table_rules(no_a)["has_high_A"] and not table_rules(no_c)["has_high_C"]
    assert all(table_rules(with_both).values())


def test_traits_mode_meets_rules_on_every_group():
    students = synthetic_roster(40)
    by_id = {s.student_id: s for s in students}
    for seed in range(3):
        a = assign(students, seats("ABCD", 10), "traits", seed)
        groups = {}
        for seat, sid in a.items():
            groups.setdefault(table_of(seat), []).append(flags(by_id[sid].probs))
        for members in groups.values():
            r = table_rules(members)
            assert r["e_mix"] and r["has_high_A"] and r["has_high_C"], (seed, r)


def test_write_load_roundtrip(tmp_path):
    a = assign(synthetic_roster(8), seats("AB", 5), "traits")
    out = tmp_path / "seating.csv"
    write_seating(a, out)
    assert out.read_text(encoding="utf-8").splitlines()[0] == "seat_id,student_id"
    assert load_names(out) == a


def test_cli_section_filter(tmp_path, capsys):
    rng = random.Random(0)
    roster = write(tmp_path / "s.csv", TRAIT_HEADER + "".join(
        f"S{i:02d},yes," + ",".join(str(rng.randint(2, 14)) for _ in range(5)) + "\n" for i in range(12)))
    sm = tmp_path / "seats.json"
    SeatMap([Seat(sid, float(i), 0.0) for i, sid in enumerate(seats("ABC", 6))], (100, 100)).save(sm)
    out = tmp_path / "next.csv"
    assert main(["--roster", str(roster), "--seats", str(sm), "--section", "a,B",
                 "--mode", "traits", "--out", str(out)]) == 0
    a = load_names(out)
    assert len(a) == 12 and {table_of(s) for s in a} <= {"A", "B"}
    text = capsys.readouterr().out
    assert "random baseline" in text and "highA=" in text


@pytest.mark.parametrize("codes, tier", [
    (["1001", "1110", "0111", "0000", "0010"], 1),
    (["1111", "1010", "0011", "0010", "1011"], 3),  # no high A
    (["1000", "1110", "0100", "0000", "1100"], 3),  # no high C
    (["1001", "1010", "0001", "0010", "0000"], 2),  # all high O
    (["1001", "1111", "1100", "1010", "0001"], 3),  # 4/5 high E
])
def test_table_tier_examples(codes, tier):
    assert table_tier(_g(*codes)) == tier


@pytest.mark.parametrize("codes, score", [
    (["1001", "1110", "0111", "0000", "0010"], 8.8 / 9 * 100),
    (["1111", "1010", "0011", "0010", "1011"], 5.4 / 9 * 100),
    (["1000", "1110", "0100", "0000", "1100"], 5.8 / 9 * 100),
    (["1001", "1010", "0001", "0010", "0000"], 8.0 / 9 * 100),
    (["1001", "1111", "1100", "1010", "0001"], 6.8 / 9 * 100),
])
def test_table_score_examples(codes, score):
    assert table_score(_g(*codes)) == pytest.approx(score)


def test_score_agrees_with_tiers():
    rng = random.Random(0)
    for _ in range(2000):
        m = [fl(rng.choice(ALL_FLAGS)) for _ in range(rng.randint(1, 10))]
        tier, score = table_tier(m), table_score(m)
        assert 0 <= score <= 100
        if tier == 1:
            assert score > 800 / 9
        elif tier == 2:
            assert score == pytest.approx(800 / 9)
        else:
            assert score <= 700 / 9 + 1e-9


def test_layout_score_traits_beats_random():
    students = synthetic_roster(40)
    m = layout_score(assign(students, seats("ABCD", 10), "traits", 0), students)
    r = layout_score(assign(students, seats("ABCD", 10), "random", 0), students)
    assert m >= r and m > 800 / 9


# ---------- uncertainty (probabilistic standard) ----------

def random_probs(rng, n):
    return [tuple(rng.random() for _ in range(4)) for _ in range(n)]


def brute_force(probs):
    """Exact expected score and tier-3 risk by enumerating every flag outcome."""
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


def test_certain_flags_expected_equals_score():
    rng = random.Random(0)
    for _ in range(300):
        m = [fl(rng.choice(ALL_FLAGS)) for _ in range(rng.randint(0, 10))]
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


def test_borderline_only_agreeable_is_risky():
    # four clearly low-A students plus one just above the A median (P(low A)=0.48)
    probs = [(1.0, 1.0, 1.0, 1.0), (1.0, 0.0, 1.0, 0.0), (0.0, 1.0, 1.0, 1.0),
             (0.0, 0.0, 1.0, 0.0), (0.0, 1.0, 0.48, 1.0)]
    assert table_tier3_risk(probs) > 0.4
    sure = probs[:4] + [(0.0, 1.0, 0.0, 1.0)]
    assert table_tier3_risk(sure) == 0.0
    assert table_score_expected(probs) < table_score_expected(sure)


def roster_from_scores(n=40, seed=5):
    rng = random.Random(seed)
    traits = [tuple(float(rng.randint(2, 14)) for _ in range(5)) for _ in range(n)]
    return [Student(f"S{i:02d}", p, t) for i, (p, t) in enumerate(zip(class_probs(traits), traits))]


def test_traits_lower_risk_with_uncertainty():
    students = roster_from_scores()
    seat_ids = seats("ABCDEFGH", 5)  # small groups of 5: rules actually bind

    def total_risk(a):
        return sum(table_tier3_risk(m) for m in _tables_probs(a, students).values())

    for seed in range(3):
        m = assign(students, seat_ids, "traits", seed)
        r = assign(students, seat_ids, "random", seed)
        assert total_risk(m) < total_risk(r)
        assert layout_score_expected(m, students) > layout_score_expected(r, students)


def test_group_size_warnings():
    assert group_size_warnings(seats("AB", 5)) == []
    w = group_size_warnings(seats("A", 10) + seats("B", 3))
    assert len(w) == 2 and "group A has 10 seats" in w[0] and "group B has 3 seats" in w[1]
    w = group_size_warnings(seats("A", 5), {"A1": "x", "A2": "y", "A3": "z"})
    assert w == ["group A has only 3 seated students (fewer than 4)"]


def test_groups_of_five_meet_standard():
    students = synthetic_roster(40)
    by_id = {s.student_id: s for s in students}
    seat_ids = seats("ABCDEFGH", 5)
    for seed in range(3):
        a = assign(students, seat_ids, "traits", seed)
        groups = {}
        for seat, sid in a.items():
            groups.setdefault(table_of(seat), []).append(flags(by_id[sid].probs))
        assert len(groups) == 8
        assert all(table_tier(m) <= 2 for m in groups.values())
