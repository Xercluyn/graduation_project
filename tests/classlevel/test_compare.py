import json

import pytest

from attention.classifier import State
from attention.classlevel.aggregate import SeatWindowRow, write_seat_csv
from attention.classlevel.compare import (
    Experiment,
    Session,
    bootstrap_did,
    did,
    group_metrics,
    load_experiment,
    main,
    session_values,
    student_results,
    table_of,
)


def row(seat, present, att=0.0, down=0.0, dis=0.0, unk=0.0, frames=10, start=0.0):
    return SeatWindowRow(start, start + 10, seat, frames, present, {
        State.ATTENTIVE: att, State.HEAD_DOWN: down, State.DISTRACTED: dis, State.UNKNOWN: unk})


def test_table_of():
    assert table_of("A1") == "A"
    assert table_of("bb12") == "BB"
    assert table_of("7") == ""


def test_group_metrics_occupancy_weighted():
    rows = [row("A1", 10, att=1.0), row("A2", 30, att=0.0, unk=0.5), row("C1", 10, att=0.3)]
    m = group_metrics(rows, ["A"])
    assert m["attentive"] == pytest.approx(10 / 40)
    # judged = 10*1 + 30*0.5 = 25
    assert m["attentive_of_judged"] == pytest.approx(10 / 25)


def test_group_metrics_all_unknown_and_empty():
    m = group_metrics([row("A1", 10, unk=1.0)], ["A"])
    assert m["attentive"] == 0.0
    assert m["attentive_of_judged"] is None
    assert all(v is None for v in group_metrics([row("A1", 0, att=1.0)], ["A"]).values())


def _session(phase, t_att, c_att, name="s", seating=None):
    return Session(name, phase, [row("A1", 10, att=t_att), row("C1", 10, att=c_att)], seating or {})


def test_did_known_effect():
    exp = Experiment(["A"], ["C"], [
        _session("before", 0.40, 0.50), _session("before", 0.44, 0.52),
        _session("after", 0.60, 0.55), _session("after", 0.64, 0.57),
    ])
    cells = session_values(exp)
    # T: 0.42 -> 0.62 (+0.20); C: 0.51 -> 0.56 (+0.05)
    assert did(cells) == pytest.approx(0.15)


def test_did_none_when_cell_empty():
    exp = Experiment(["A"], ["C"], [_session("before", 0.4, 0.5)])
    assert did(session_values(exp)) is None
    assert bootstrap_did(session_values(exp)) is None


def test_bootstrap_ci_contains_true_value_and_is_reproducible():
    cells = {
        ("treatment", "before"): [0.40, 0.42, 0.44], ("treatment", "after"): [0.60, 0.62, 0.64],
        ("control", "before"): [0.50, 0.51, 0.52], ("control", "after"): [0.55, 0.56, 0.57],
    }
    lo, hi = bootstrap_did(cells, n_boot=500, seed=1)
    assert lo <= 0.15 <= hi
    assert bootstrap_did(cells, n_boot=500, seed=1) == (lo, hi)


def test_student_join_with_dropouts():
    exp = Experiment(["A"], ["C"], [
        Session("b", "before", [row("A1", 10, att=0.2), row("C1", 10, att=0.5)],
                {"A1": "s1", "C1": "s2"}),
        # after: s1 moved to C1, s2 absent, s3 new in A1
        Session("a", "after", [row("A1", 10, att=0.9), row("C1", 10, att=0.6)],
                {"A1": "s3", "C1": "s1"}),
    ])
    res = {r.student_id: r for r in student_results(exp)}
    assert res["s1"].before == pytest.approx(0.2)
    assert res["s1"].after == pytest.approx(0.6)
    assert res["s1"].diff == pytest.approx(0.4)
    assert res["s1"].group == "control"
    assert res["s2"].diff is None and res["s3"].diff is None


def test_load_experiment_validation(tmp_path):
    (tmp_path / "x.seats.csv").write_text("start,end,seat,frames,present,attentive,head_down,distracted,unknown\n")
    bad = {"treatment": ["A"], "control": ["A"], "sessions": []}
    (tmp_path / "e.json").write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        load_experiment(tmp_path / "e.json")
    bad = {"treatment": ["A"], "control": ["C"], "sessions": [{"seats_csv": "x.seats.csv", "phase": "during"}]}
    (tmp_path / "e.json").write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        load_experiment(tmp_path / "e.json")


def test_cli_writes_outputs(tmp_path, capsys):
    sessions = []
    for i, (phase, t, c) in enumerate([("before", 0.4, 0.5), ("before", 0.45, 0.5),
                                        ("after", 0.7, 0.55), ("after", 0.65, 0.5)]):
        write_seat_csv([row("A1", 10, att=t), row("A2", 10, att=t), row("C1", 10, att=c)],
                       tmp_path / f"l{i}.seats.csv")
        (tmp_path / f"l{i}.seating.csv").write_text("seat_id,student_id\nA1,s1\nA2,s2\nC1,s3\n")
        sessions.append({"seats_csv": f"l{i}.seats.csv", "seating_csv": f"l{i}.seating.csv",
                         "phase": phase})
    (tmp_path / "experiment.json").write_text(json.dumps(
        {"treatment": ["A"], "control": ["C"], "sessions": sessions}))
    out = tmp_path / "out"
    assert main([str(tmp_path / "experiment.json"), "--out-dir", str(out), "--boot", "200"]) == 0
    for name in ("compare_groups.csv", "compare_students.csv", "compare.png"):
        assert (out / name).stat().st_size > 0
    text = capsys.readouterr().out
    assert "Difference-in-differences" in text
    assert "3 present in both phases" in text
    assert "CAUTION" not in text
