import itertools
import json
import random

import pytest

from attention.classlevel import seating
from attention.classlevel.roster import TRAITS, load_roster
from attention.classlevel.validate import (
    RULE_KEYS,
    expected_credits,
    main,
    score_from_credits,
    spearman,
)

TABLES = "ABCD"
PER_TABLE = 5


def _write_students(path, n=20, seed=0):
    """Random TIPI-J trait scores; returns student_id -> rule probabilities as the roster computes them."""
    rng = random.Random(seed)
    lines = "".join(f"S{i:02d},yes," + ",".join(str(rng.randint(2, 14)) for _ in TRAITS) + "\n"
                    for i in range(n))
    path.write_text("student_id,consent," + ",".join(TRAITS) + "\n" + lines, encoding="utf-8")
    return {s.student_id: s.probs for s in load_roster(path)}


def _flags(code):
    return tuple(int(c) for c in code)


def make_experiment(tmp_path, n_lessons, attention, seed=0):
    """Synthetic lessons: random seating of 20 students on 4 tables of 5; per-seat attention from
    attention(score, rng). Returns the experiment.json path."""
    rng = random.Random(seed)
    types = _write_students(tmp_path / "students.csv", seed=seed)
    seat_ids = [f"{t}{i}" for t in TABLES for i in range(1, PER_TABLE + 1)]
    sessions = []
    for les in range(n_lessons):
        ids = list(types)
        rng.shuffle(ids)
        seating_map = dict(zip(seat_ids, ids))
        with (tmp_path / f"l{les}.seating.csv").open("w", encoding="utf-8") as fh:
            fh.write("seat_id,student_id\n" + "".join(f"{s},{sid}\n" for s, sid in seating_map.items()))
        lines = ["start,end,seat,frames,present,attentive,head_down,distracted,unknown"]
        for t in TABLES:
            members = [types[sid] for s, sid in seating_map.items() if s.startswith(t)]
            score = seating.table_score_expected(members)
            att = min(1.0, max(0.0, attention(score, rng)))
            for i in range(1, PER_TABLE + 1):
                lines.append(f"0,60,{t}{i},10,10,{att:.4f},{1 - att:.4f},0.0000,0.0000")
        (tmp_path / f"l{les}.seats.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        sessions.append({"seats_csv": f"l{les}.seats.csv", "seating_csv": f"l{les}.seating.csv",
                         "phase": "before" if les < n_lessons // 2 else "after"})
    exp = tmp_path / "experiment.json"
    exp.write_text(json.dumps({"treatment": ["A", "B"], "control": ["C", "D"], "sessions": sessions}),
                   encoding="utf-8")
    return exp


def run(exp, *extra, capsys):
    assert main([str(exp), "--roster", str(exp.parent / "students.csv"), "--perm", "999", *extra]) == 0
    return capsys.readouterr().out


def _rho_line(out):
    line = next(x for x in out.splitlines() if x.startswith("Spearman rho"))
    return float(line.rsplit(":", 1)[1])


def _p_line(out):
    line = next(x for x in out.splitlines() if x.startswith("permutation p"))
    return float(line.rsplit(":", 1)[1])


# ---------- scoring ----------

@pytest.mark.parametrize("codes", [
    ["1001", "1110", "0111", "0000", "0010"],
    ["1111", "1010", "0011", "0010", "1011"],
    ["1000", "1110", "0100", "0000", "1100"],
    ["1001", "1010", "0001", "0010", "0000"],
    ["1001", "1111", "1100", "1010", "0001"],
    ["1111", "0111"],
    ["0000"],
])
def test_flags_match_seating_score(codes):
    members = [_flags(c) for c in codes]
    got = score_from_credits(expected_credits([tuple(map(float, m)) for m in members]))
    assert got == pytest.approx(seating.table_score(members))


def test_expected_credits_match_brute_force():
    rng = random.Random(3)
    for _ in range(20):
        n = rng.randint(1, 4)  # 2**(4n) letter combinations; keep it fast
        probs = [tuple(rng.random() for _ in range(4)) for _ in range(n)]
        expect = 0.0
        for letters in itertools.product((0, 1), repeat=4 * n):
            members = [letters[4 * i:4 * i + 4] for i in range(n)]
            p = 1.0
            for m, pr in zip(members, probs):
                for bit, q in zip(m, pr):
                    p *= q if bit else 1 - q
            expect += p * seating.table_score(members)
        assert score_from_credits(expected_credits(probs)) == pytest.approx(expect)


def test_matches_seating_expected_if_available():
    fn = getattr(seating, "table_score_expected", None)
    if fn is None:
        pytest.skip("seating.table_score_expected not available")
    probs = [(0.55, 0.9, 0.52, 0.3), (0.2, 0.1, 0.8, 0.7), (0.9, 0.6, 0.4, 0.5), (0.4, 0.3, 0.9, 0.1)]
    assert fn(probs) == pytest.approx(score_from_credits(expected_credits(probs)))


def test_spearman_ties_and_edge_cases():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert spearman([1, 1, 2, 3], [1, 2, 3, 4]) == pytest.approx(0.9486833)  # scipy value with ties
    assert spearman([1, 1, 1], [1, 2, 3]) is None
    assert spearman([1, 2], [1, 2]) is None
    assert set(RULE_KEYS) == set(seating.RUBRIC_WEIGHTS)


# ---------- CLI ----------

def test_attention_rising_with_score_is_detected(tmp_path, capsys):
    exp = make_experiment(tmp_path, 8, lambda s, rng: s / 100 - 0.3 + rng.gauss(0, 0.02))
    out = run(exp, capsys=capsys)
    assert _rho_line(out) > 0.5
    assert _p_line(out) < 0.05
    assert "WARNING" not in out
    lines = (tmp_path / "validate.csv").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "session,phase,table,n_students,score,attentive_of_judged"
    assert len(lines) == 1 + 8 * 4


def test_small_sample_warns(tmp_path, capsys):
    exp = make_experiment(tmp_path, 2, lambda s, rng: rng.random())
    out = run(exp, capsys=capsys)
    assert "table-lessons: 8" in out
    assert "too few table-lessons to confirm or reject the standard" in out


def test_fit_refuses_below_30(tmp_path, capsys):
    exp = make_experiment(tmp_path, 5, lambda s, rng: rng.random())
    out = run(exp, "--fit", capsys=capsys)
    assert "fit: refused" in out


def test_fit_runs_with_enough_data(tmp_path, capsys):
    exp = make_experiment(tmp_path, 10, lambda s, rng: s / 100 - 0.3 + rng.gauss(0, 0.02), seed=1)
    out = run(exp, "--fit", capsys=capsys)
    assert "held-out rho, fitted weights" in out
    assert "held-out rho, default weights" in out
    assert "suggestion:" in out


def test_out_dir_and_missing_seating(tmp_path, capsys):
    exp = make_experiment(tmp_path, 2, lambda s, rng: 0.5)
    out_dir = tmp_path / "out"
    run(exp, "--out-dir", str(out_dir), capsys=capsys)
    assert (out_dir / "validate.csv").exists()
    cfg = json.loads(exp.read_text(encoding="utf-8"))
    del cfg["sessions"][0]["seating_csv"]
    exp.write_text(json.dumps(cfg), encoding="utf-8")
    assert main([str(exp), "--roster", str(tmp_path / "students.csv")]) == 1
