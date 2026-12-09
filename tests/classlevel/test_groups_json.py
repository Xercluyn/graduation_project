"""groups.json: the one-time layout file from the web back end to the classroom laptop."""

import json
import random
import subprocess
import sys

import pytest

from attention.classlevel import seating
from attention.classlevel.roster import TRAITS, load_roster
from attention.classlevel.seats import Seat, SeatMap

SECTIONS = {"A": "treatment", "B": "treatment", "C": "control", "D": "control"}


def roster(tmp_path, n=20, seed=0):
    rng = random.Random(seed)
    path = tmp_path / "students.csv"
    lines = "".join(f"s{i:03d},yes," + ",".join(str(rng.randint(2, 14)) for _ in TRAITS) + "\n"
                    for i in range(n))
    path.write_text("student_id,consent," + ",".join(TRAITS) + "\n" + lines, encoding="utf-8")
    return path, load_roster(path)


def seat_ids(tables="ABCD", per=5):
    return [f"{t}{i}" for t in tables for i in range(1, per + 1)]


def layout(tmp_path):
    _, students = roster(tmp_path)
    assignment = seating.assign(students, seat_ids(), "traits", seed=0)
    return seating.export_groups(assignment, students, SECTIONS, layout_id="L1",
                                 created="2026-12-09T00:00:00+00:00"), assignment, students


# ---------- export ----------

def test_export_contents_match_seating_functions(tmp_path):
    data, assignment, students = layout(tmp_path)
    assert data["standard"] == "v1.0" and data["layout_id"] == "L1"
    assert sorted(data["groups"]) == ["A", "B", "C", "D"]
    probs = seating._tables_probs(assignment, students)
    for g, info in data["groups"].items():
        assert info["section"] == SECTIONS[g]
        assert info["size"] == 5 == len(info["members"])
        fl = [seating.flags(p) for p in probs[g]]
        assert info["score"] == pytest.approx(seating.table_score(fl) / 100, abs=1e-4)
        assert info["tier"] == seating.table_tier(fl)
        assert info["expected"] == pytest.approx(seating.table_score_expected(probs[g]) / 100, abs=1e-4)
        assert info["risk_tier3"] == pytest.approx(seating.table_tier3_risk(probs[g]), abs=1e-4)
        for m in info["members"]:
            assert set(m) == {"seat", "student_id"}
            assert assignment[m["seat"]] == m["student_id"]


def test_export_has_no_trait_data(tmp_path):
    data, _, _ = layout(tmp_path)
    text = json.dumps(data).lower()
    for t in TRAITS:
        assert t not in text
    assert "prob" not in text


def test_export_errors(tmp_path):
    _, students = roster(tmp_path)
    assignment = seating.assign(students, seat_ids(), "random", seed=0)
    with pytest.raises(ValueError, match="no section"):
        seating.export_groups(assignment, students, {"A": "treatment"})
    with pytest.raises(ValueError, match="section must be"):
        seating.export_groups(assignment, students, {**SECTIONS, "A": "other"})
    with pytest.raises(ValueError, match="not in the roster"):
        seating.export_groups({"A1": "nobody"}, students, SECTIONS)


def test_default_layout_id_and_created(tmp_path):
    _, students = roster(tmp_path)
    data = seating.export_groups(seating.assign(students, seat_ids(), "random"), students, SECTIONS)
    assert data["layout_id"].startswith("layout-")
    assert data["created"]


# ---------- round trip and validation ----------

def test_round_trip(tmp_path):
    data, assignment, _ = layout(tmp_path)
    path = tmp_path / "out" / "groups.json"
    seating.write_groups_json(data, path)
    loaded = seating.load_groups_json(path)
    assert loaded == data
    assert seating.groups_seating(loaded) == assignment
    assert seating.groups_sections(loaded) == {"treatment": ["A", "B"], "control": ["C", "D"]}


def _bad(data, mutate):
    d = json.loads(json.dumps(data))
    mutate(d)
    return d


@pytest.mark.parametrize("mutate, msg", [
    (lambda d: d.pop("layout_id"), "missing 'layout_id'"),
    (lambda d: d.update(groups={}), "non-empty"),
    (lambda d: d["groups"]["A"].update(section="x"), "section"),
    (lambda d: d["groups"]["A"].update(tier=4), "tier"),
    (lambda d: d["groups"]["A"].update(score=93), "score"),
    (lambda d: d["groups"]["A"].update(size=9), "size"),
    (lambda d: d["groups"]["A"].update(extraversion=[1]), "unexpected keys"),
    (lambda d: d["groups"]["A"]["members"][0].update(openness=3), "exactly"),
    (lambda d: d["groups"]["A"]["members"][0].update(seat="B9"), "does not belong"),
    (lambda d: d["groups"]["B"]["members"][0].update(
        student_id=d["groups"]["A"]["members"][0]["student_id"]), "listed twice"),
    (lambda d: d["groups"].update({"A1": d["groups"].pop("A")}), "letters"),
])
def test_validation_rejects(tmp_path, mutate, msg):
    data, _, _ = layout(tmp_path)
    with pytest.raises(ValueError, match=msg):
        seating.validate_groups(_bad(data, mutate))


def test_merge_keeps_layout_id(tmp_path):
    data, _, _ = layout(tmp_path)
    first = {**data, "groups": {k: data["groups"][k] for k in "AB"}}
    second = {**data, "layout_id": "other", "groups": {k: data["groups"][k] for k in "CD"}}
    merged = seating.merge_groups(first, second)
    assert merged["layout_id"] == "L1"
    assert sorted(merged["groups"]) == ["A", "B", "C", "D"]


# ---------- CLI ----------

def test_cli_groups_out_two_sections(tmp_path, capsys):
    path, _ = roster(tmp_path)
    sm = tmp_path / "seats.json"
    SeatMap([Seat(s, float(i), 0.0) for i, s in enumerate(seat_ids())], (100, 100)).save(sm)
    gj = tmp_path / "groups.json"
    base = ["--roster", str(path), "--seats", str(sm), "--groups-out", str(gj)]
    # the treatment section seats half the class, the control section the other half
    half = tmp_path / "half.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    half.write_text("\n".join(lines[:11]) + "\n", encoding="utf-8")
    rest = tmp_path / "rest.csv"
    rest.write_text("\n".join([lines[0]] + lines[11:]) + "\n", encoding="utf-8")
    base_t = ["--roster", str(half)] + base[2:]
    base_c = ["--roster", str(rest)] + base[2:]
    assert seating.main(base_t + ["--section", "A,B", "--mode", "traits", "--out", str(tmp_path / "t.csv"),
                                  "--layout-id", "L7"]) == 0
    assert seating.main(base_c + ["--section", "C,D", "--mode", "random", "--out", str(tmp_path / "c.csv")]) == 0
    data = seating.load_groups_json(gj)
    assert data["layout_id"] == "L7"
    assert seating.groups_sections(data) == {"treatment": ["A", "B"], "control": ["C", "D"]}
    assert len(seating.groups_seating(data)) == 20
    assert "groups.json" in capsys.readouterr().out


# ---------- library import without the CV stack ----------

def test_library_modules_use_only_stdlib():
    code = (
        "import sys\n"
        "import attention.classlevel.seating, attention.classlevel.roster, attention.classlevel.seats\n"
        "bad = [m for m in ('numpy', 'cv2', 'ultralytics', 'mediapipe', 'matplotlib') if m in sys.modules]\n"
        "print(','.join(bad))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""


# ---------- validate --groups / compare with groups ----------

def _experiment(tmp_path, data, n_lessons=4, with_lists=False):
    lines_hdr = "start,end,seat,frames,present,attentive,head_down,distracted,unknown"
    sessions = []
    for les in range(n_lessons):
        lines = [lines_hdr]
        for g, info in data["groups"].items():
            att = info["expected"] - 0.3 + 0.01 * les
            for m in info["members"]:
                lines.append(f"0,60,{m['seat']},10,10,{att:.4f},{1 - att:.4f},0.0000,0.0000")
        (tmp_path / f"l{les}.seats.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        sessions.append({"seats_csv": f"l{les}.seats.csv", "phase": "before" if les < n_lessons // 2 else "after"})
    seating.write_groups_json(data, tmp_path / "groups.json")
    cfg = {"groups": "groups.json", "sessions": sessions}
    if with_lists:
        cfg.update(treatment=["A", "B"], control=["C", "D"])
    exp = tmp_path / "experiment.json"
    exp.write_text(json.dumps(cfg), encoding="utf-8")
    return exp


def test_validate_with_groups(tmp_path, capsys):
    from attention.classlevel import validate
    data, _, _ = layout(tmp_path)
    exp = _experiment(tmp_path, data)
    assert validate.main([str(exp), "--groups", str(tmp_path / "groups.json"), "--perm", "199"]) == 0
    out = capsys.readouterr().out
    assert "table-lessons: 16" in out
    rows = (tmp_path / "validate.csv").read_text(encoding="utf-8").splitlines()
    a_row = next(r for r in rows[1:] if r.split(",")[2] == "A")
    assert float(a_row.split(",")[4]) == pytest.approx(100 * data["groups"]["A"]["expected"], abs=0.01)


def test_validate_groups_refuses_fit_and_needs_one_source(tmp_path, capsys):
    from attention.classlevel import validate
    data, _, _ = layout(tmp_path)
    exp = _experiment(tmp_path, data)
    assert validate.main([str(exp), "--groups", str(tmp_path / "groups.json"), "--fit", "--perm", "99"]) == 0
    assert "fit: refused" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        validate.main([str(exp)])
    with pytest.raises(SystemExit):
        validate.main([str(exp), "--groups", "g.json", "--roster", "r.csv"])


def test_validate_roster_with_groups_file_seating(tmp_path, capsys):
    from attention.classlevel import validate
    data, _, _ = layout(tmp_path)
    exp = _experiment(tmp_path, data)
    assert validate.main([str(exp), "--roster", str(tmp_path / "students.csv"), "--perm", "99"]) == 0
    assert "table-lessons: 16" in capsys.readouterr().out


def test_compare_with_groups_file(tmp_path, capsys):
    from attention.classlevel import compare
    data, _, _ = layout(tmp_path)
    exp_path = _experiment(tmp_path, data)
    exp = compare.load_experiment(exp_path)
    assert exp.treatment == ["A", "B"] and exp.control == ["C", "D"]
    assert all(len(s.seating) == 20 for s in exp.sessions)
    assert compare.main([str(exp_path), "--boot", "50"]) == 0
    assert (tmp_path / "compare_students.csv").exists()


def test_compare_groups_lists_must_agree(tmp_path):
    from attention.classlevel import compare
    data, _, _ = layout(tmp_path)
    exp_path = _experiment(tmp_path, data, with_lists=True)
    compare.load_experiment(exp_path)  # agreeing lists are fine
    cfg = json.loads(exp_path.read_text(encoding="utf-8"))
    cfg["treatment"] = ["A", "C"]
    cfg["control"] = ["B", "D"]
    exp_path.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(ValueError, match="disagree"):
        compare.load_experiment(exp_path)


def test_compare_without_seating_skips_students(tmp_path, capsys):
    from attention.classlevel import compare
    data, _, _ = layout(tmp_path)
    exp_path = _experiment(tmp_path, data)
    cfg = json.loads(exp_path.read_text(encoding="utf-8"))
    del cfg["groups"]
    cfg.update(treatment=["A", "B"], control=["C", "D"])
    exp_path.write_text(json.dumps(cfg), encoding="utf-8")
    assert compare.main([str(exp_path), "--boot", "50"]) == 0
    out = capsys.readouterr().out
    assert "per-student comparison skipped" in out
    assert not (tmp_path / "compare_students.csv").exists()
    assert (tmp_path / "compare_groups.csv").exists()
