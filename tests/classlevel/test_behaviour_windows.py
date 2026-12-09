import math
from types import SimpleNamespace

import numpy as np
import pytest

from attention.classifier import State
from attention.classlevel.aggregate import (
    BehaviourWindowRow,
    SeatBehaviourObs,
    SeatWindowRow,
    WindowRow,
    aggregate_behaviour_windows,
    participates,
    read_behaviour_csv,
    write_behaviour_csv,
    write_csv,
    write_seat_csv,
)
from attention.classlevel.behaviour import Facing
from attention.classlevel.report import behaviour_summary, class_behaviour, main as report_main
from attention.classlevel.run import (
    behaviour_marks,
    labels_by_seat,
    resolve_thresholds,
    seat_behaviour,
)
from attention.classlevel.seats import Seat, SeatMap

F, L, O, U = Facing.FRONT, Facing.LAPTOP, Facing.OTHER, Facing.UNKNOWN


def ob(facing=L, standing=False, turned=False, hh=None, act=0.1):
    return SeatBehaviourObs(facing, standing, turned, hh, act)


def timeline(*frames, dt=1.0, seat="A1"):
    """frames: SeatBehaviourObs or None (seat empty), one per processed frame."""
    return [(i * dt, {} if f is None else {seat: f}) for i, f in enumerate(frames)]


# ---------- participation ----------

def test_participates_rule():
    assert participates(ob(F, act=0.1), 0.3)
    assert participates(ob(L, act=0.3), 0.3)  # threshold inclusive
    assert not participates(ob(L, act=0.31), 0.3)  # moving too much
    assert not participates(ob(O, act=0.0), 0.3)  # facing elsewhere
    assert not participates(ob(U, act=0.0), 0.3)  # not judged
    assert not participates(ob(F, act=None), 0.3)  # not judged


def test_participation_over_judged_frames_only():
    obs = timeline(ob(F, act=0.1), ob(L, act=0.5), ob(O, act=0.1), ob(U, act=0.1),
                   ob(F, act=None), None)
    (r,) = aggregate_behaviour_windows(obs, ["A1"], 10, max_activity=0.3)
    assert r.frames == 6 and r.present == 5 and r.judged == 3
    assert r.participation == pytest.approx(1 / 3)
    assert r.facing_front_share == pytest.approx(2 / 5)
    assert r.facing_laptop_share == pytest.approx(1 / 5)


def test_max_activity_changes_participation():
    obs = timeline(ob(F, act=0.1), ob(L, act=0.5))
    assert aggregate_behaviour_windows(obs, ["A1"], 10, max_activity=0.3)[0].participation == 0.5
    assert aggregate_behaviour_windows(obs, ["A1"], 10, max_activity=0.6)[0].participation == 1.0


def test_participation_none_without_judged_frames():
    obs = [(0.0, {"A1": ob(U, act=0.1)}), (1.0, {})]
    a1, a2 = aggregate_behaviour_windows(obs, ["A1", "A2"], 10)
    assert a1.judged == 0 and a1.participation is None
    assert a2.present == 0 and a2.participation is None
    assert a2.facing_front_share == a2.standing_share == a2.turned_share == 0.0


def test_shares_and_none_handling():
    obs = timeline(ob(standing=True, turned=True, hh=1.0, act=0.2),
                   ob(standing=None, hh=None, act=None), ob(standing=False, hh=2.0, act=0.4))
    (r,) = aggregate_behaviour_windows(obs, ["A1"], 10)
    assert r.standing_share == pytest.approx(0.5)  # among known values
    assert r.turned_share == pytest.approx(1 / 3)
    assert r.mean_head_height == pytest.approx(1.5)
    assert r.activity == pytest.approx(0.3)


def test_empty_windows_skipped_and_bad_window():
    obs = [(0.0, {"A1": ob()}), (25.0, {"A1": ob()})]
    assert [r.start for r in aggregate_behaviour_windows(obs, ["A1"], 10)] == [0, 20]
    with pytest.raises(ValueError):
        aggregate_behaviour_windows(obs, ["A1"], 0)


def test_csv_roundtrip_with_none(tmp_path):
    rows = [
        BehaviourWindowRow(0, 10, "A1", 20, 18, 16, 0.75, 0.25, 0.5, 0.05, 0.1, 1.25, 0.031),
        BehaviourWindowRow(0, 10, "A2", 20, 0, 0, None, 0.0, 0.0, 0.0, 0.0, None, None),
    ]
    path = tmp_path / "b.csv"
    write_behaviour_csv(rows, path)
    back = read_behaviour_csv(path)
    assert back[0].seat == "A1" and back[0].judged == 16
    assert back[0].participation == pytest.approx(0.75)
    assert back[0].facing_laptop_share == pytest.approx(0.5)
    assert back[0].activity == pytest.approx(0.031)
    assert back[1].participation is None and back[1].activity is None
    header = path.read_text(encoding="utf-8").splitlines()[0]
    assert "raise" not in header  # hand raising was dropped
    assert back[0].body_activity == pytest.approx(0.031)  # body activity defaults to activity


# ---------- runner helpers ----------

def test_labels_by_seat():
    assert labels_by_seat({0: "A1", 2: "B1"}, [State.ATTENTIVE, State.UNKNOWN, State.HEAD_DOWN]) == {
        "A1": State.ATTENTIVE, "B1": State.HEAD_DOWN}


def test_seat_behaviour_facing_and_activity_reset():
    smap = SeatMap([Seat("A1", 100, 100), Seat("A2", 300, 100)], (640, 480), 50)
    seen = []

    def flags(kp, seat_xy, view):
        seen.append((seat_xy, view))
        return SimpleNamespace(standing=False, turned_back=False, head_height=1.0)

    def act(prev, kp):
        return float(abs(kp[0, 0] - prev[0, 0]))

    k1, k2 = np.zeros((17, 3)), np.ones((17, 3))
    kw = dict(flags_fn=flags, activity_fn=act, head_fn=lambda kp: (0, 0))
    obs, prev = seat_behaviour({0: "A1"}, [k1], smap, "back", {},
                               labels=[State.ATTENTIVE], object_labels=[[]], **kw)
    assert obs["A1"].activity is None and obs["A1"].facing == Facing.FRONT
    assert seen[0] == ((100, 100), "back")
    obs, prev = seat_behaviour({0: "A1"}, [k2], smap, "back", prev,
                               labels=[State.UNKNOWN], object_labels=[["laptop"]], **kw)
    assert obs["A1"].activity == pytest.approx(1.0) and obs["A1"].facing == Facing.LAPTOP
    obs, prev = seat_behaviour({}, [], smap, "back", prev, **kw)  # seat empty
    assert obs == {} and prev == {}
    obs, _ = seat_behaviour({0: "A1"}, [k1], smap, "back", prev,
                            labels=[State.UNKNOWN], object_labels=[[]],
                            flags_fn=flags, activity_fn=act, head_fn=lambda kp: None)
    assert obs["A1"].activity is None and obs["A1"].facing == Facing.UNKNOWN


def test_behaviour_marks():
    assert behaviour_marks(ob(F, standing=True, turned=True)) == "FST"
    assert behaviour_marks(ob(L)) == "L"
    assert behaviour_marks(ob(O, standing=None)) == ""


def test_resolve_thresholds_view_override(tmp_path):
    assert resolve_thresholds(None, None).view == "front"
    assert resolve_thresholds(None, "back").view == "back"
    th = tmp_path / "th.json"
    th.write_text('{"facing_yaw": 0.5}', encoding="utf-8")
    r = resolve_thresholds(th, "back")
    assert r.view == "back" and r.facing_yaw == pytest.approx(0.5)


# ---------- report ----------

def behaviour_rows():
    return [
        BehaviourWindowRow(0, 10, "A1", 20, 20, 20, 0.8, 0.3, 0.5, 0.0, 0.0, 1.0, 0.02),
        BehaviourWindowRow(0, 10, "A2", 20, 10, 5, 0.2, 0.1, 0.2, 0.2, 0.5, 1.5, 0.06),
        BehaviourWindowRow(10, 20, "A1", 20, 20, 10, 0.4, 0.1, 0.4, 0.1, 0.0, 1.1, None),
        BehaviourWindowRow(10, 20, "A2", 20, 0, 0, None, 0.0, 0.0, 0.0, 0.0, None, None),
    ]


def test_behaviour_summary():
    s = behaviour_summary(behaviour_rows())
    assert s["A1"]["participation"] == pytest.approx((0.8 * 20 + 0.4 * 10) / 30)
    assert s["A1"]["facing_front"] == pytest.approx(0.2)
    assert s["A1"]["standing"] == pytest.approx(0.05)
    assert s["A1"]["activity"] == pytest.approx(0.02)  # None window ignored
    assert s["A2"]["turned"] == pytest.approx(0.5)
    assert s["A2"]["participation"] == pytest.approx(0.2)


def test_class_behaviour_per_window():
    starts, part, activity, width = class_behaviour(behaviour_rows())
    assert list(starts) == [0, 10] and width == 10
    assert part[0] == pytest.approx(100 * (0.8 * 20 + 0.2 * 5) / 25)
    assert part[1] == pytest.approx(40)
    assert activity[0] == pytest.approx((0.02 * 20 + 0.06 * 10) / 30)
    assert math.isnan(activity[1])


def test_report_writes_behaviour_png(tmp_path, capsys):
    cls = tmp_path / "lesson.class.csv"
    quarter = {s: 0.25 for s in (State.ATTENTIVE, State.HEAD_DOWN, State.DISTRACTED, State.UNKNOWN)}
    write_csv([WindowRow(0, 10, 20, 2.0, quarter), WindowRow(10, 20, 20, 2.0, quarter)], cls)
    seats = tmp_path / "lesson.class.seats.csv"
    shares = {State.ATTENTIVE: 0.5, State.HEAD_DOWN: 0.1, State.DISTRACTED: 0.0, State.UNKNOWN: 0.4}
    write_seat_csv([SeatWindowRow(t, t + 10, s, 20, 20, shares)
                    for t in (0, 10) for s in ("A1", "A2")], seats)
    beh = tmp_path / "lesson.class.behaviour.csv"
    write_behaviour_csv(behaviour_rows(), beh)
    assert report_main([str(cls), "--seats-csv", str(seats), "--behaviour-csv", str(beh),
                        "--max-activity", "0.25"]) == 0
    assert (tmp_path / "lesson.class.behaviour.png").stat().st_size > 0
    assert (tmp_path / "lesson.class.seats.png").stat().st_size > 0
    out = capsys.readouterr().out
    assert "participation" in out and "facing_laptop" in out and "hand" not in out
