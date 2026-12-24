import json
import math

import numpy as np
import pytest

from attention.classifier import State
from attention.classlevel.aggregate import (
    aggregate_seat_windows,
    read_seat_csv,
    write_seat_csv,
)
from attention.classlevel.report import load_names, plot_seats, seat_summary
from attention.classlevel.run import seat_observation
from attention.classlevel.seatmap import (
    add_seat,
    next_seat_id,
    remove_nearest,
    seats_from_points,
    table_letter,
)
from attention.classlevel.seats import (
    RADIUS_WIDTHS,
    Seat,
    SeatMap,
    assign_persons,
    assign_seats,
    person_head_point,
)
from attention.sideview.detect import Person

A, H, D, U = State.ATTENTIVE, State.HEAD_DOWN, State.DISTRACTED, State.UNKNOWN


def smap(max_dist=50.0):
    return SeatMap([Seat("A1", 100, 100), Seat("A2", 300, 100), Seat("B1", 100, 400)], (1000, 500), max_dist)


# ---------- seat map ----------

def test_scaled_positions_and_radius():
    m = smap().scaled((2000, 1000))
    assert [(s.x, s.y) for s in m.seats] == [(200, 200), (600, 200), (200, 800)]
    assert m.max_dist == pytest.approx(100)
    assert m.image_size == (2000, 1000)


def test_scaled_same_size_is_identity():
    m = smap()
    assert m.scaled((1000, 500)) is m


def test_duplicate_ids_rejected():
    with pytest.raises(ValueError):
        SeatMap([Seat("A1", 0, 0), Seat("A1", 5, 5)], (10, 10))


def test_json_roundtrip(tmp_path):
    path = tmp_path / "seats.json"
    smap().save(path)
    loaded = SeatMap.load(path)
    assert loaded.seats == smap().seats
    assert loaded.image_size == (1000, 500) and loaded.max_dist == 50.0
    assert loaded.radius_widths == RADIUS_WIDTHS


def test_old_seat_map_without_radius_widths_loads(tmp_path):
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"image_size": [2560, 1440], "max_dist": 80.0,
                                "seats": [{"id": "A1", "x": 1773.0, "y": 844.0}]}), encoding="utf-8")
    m = SeatMap.load(path)
    assert m.max_dist == 80.0 and m.radius_widths == RADIUS_WIDTHS


def test_radius_scales_with_box_width():
    m = SeatMap([Seat("A1", 0, 0)], (100, 100), 80.0, 0.6)
    assert m.radius(None) == 80.0
    assert m.radius(100) == 80.0  # never below max_dist
    assert m.radius(500) == pytest.approx(300)
    off = SeatMap([Seat("A1", 0, 0)], (100, 100), 80.0, 0.0)
    assert off.radius(500) == 80.0


def test_scaled_keeps_radius_widths():
    m = SeatMap([Seat("A1", 10, 10)], (100, 100), 10.0, 0.4).scaled((200, 200))
    assert m.radius_widths == 0.4


def test_names_roundtrip(tmp_path):
    path = tmp_path / "names.csv"
    path.write_text("seat_id,name\nA1,Taro Yamada\n\n# comment\nB1,Hanako\n", encoding="utf-8")
    assert load_names(path) == {"A1": "Taro Yamada", "B1": "Hanako"}
    bad = tmp_path / "bad.csv"
    bad.write_text("A1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_names(bad)


# ---------- assignment ----------

@pytest.fixture(params=[True, False], ids=["auto", "greedy"])
def no_scipy(request, monkeypatch):
    if not request.param:
        import builtins

        real = builtins.__import__

        def fake(name, *a, **k):
            if name.startswith("scipy"):
                raise ImportError
            return real(name, *a, **k)

        monkeypatch.setattr(builtins, "__import__", fake)


def test_assign_one_to_one(no_scipy):
    heads = [(305, 98), (102, 103), (98, 395)]
    assert assign_seats(heads, smap()) == {0: "A2", 1: "A1", 2: "B1"}


def test_assign_max_dist_cutoff(no_scipy):
    heads = [(100, 100), (300, 200)]  # second is 100 px from A2 > 50
    assert assign_seats(heads, smap()) == {0: "A1"}


def test_more_persons_than_seats(no_scipy):
    heads = [(100, 100), (110, 100), (300, 100), (100, 400), (500, 300)]
    out = assign_seats(heads, smap())
    assert sorted(out.values()) == ["A1", "A2", "B1"]
    assert out[0] == "A1" and 1 not in out and 4 not in out


def test_assign_radius_grows_with_box_width(no_scipy):
    heads = [(100, 200)]  # 100 px below A1, beyond max_dist 50
    assert assign_seats(heads, smap()) == {}
    assert assign_seats(heads, smap(), widths=[100]) == {}  # 0.6 * 100 = 60 px
    assert assign_seats(heads, smap(), widths=[200]) == {0: "A1"}  # 120 px


def test_assign_wide_radius_stays_one_to_one(no_scipy):
    heads = [(100, 150), (100, 105)]  # both near A1; the nearer one gets it
    out = assign_seats(heads, smap(), widths=[400, 400])
    assert out[1] == "A1" and out.get(0) != "A1"


def _person(box, kp):
    k = np.zeros((17, 3))
    for i, (x, y) in kp.items():
        k[i] = (x, y, 0.9)
    return Person(box, 0.9, k)


def test_person_head_point_uses_ears_when_nose_hidden():
    # back view: nose hidden, ears visible; the box top-centre (arms spread) is far off
    p = _person((0, 0, 400, 400), {3: (290, 100), 4: (310, 100)})
    assert person_head_point(p) == pytest.approx((300, 100))
    assert _person((0, 0, 100, 200), {0: (40, 20), 3: (60, 30)}).head_point() == (40, 20)
    assert person_head_point(_person((0, 0, 100, 200), {})) == (50, 30)  # box fallback


def test_assign_persons_back_view():
    m = SeatMap([Seat("A1", 300, 100), Seat("A2", 900, 100)], (1200, 600), 50.0)
    leaning = _person((150, 50, 450, 500), {3: (290, 190), 4: (330, 190)})  # head 90 px down
    stranger = _person((1150, 0, 1200, 300), {3: (1170, 40), 4: (1180, 40)})
    assert assign_persons([leaning, stranger], m) == {0: "A1"}
    assert assign_persons([], m) == {}


def test_assign_empty():
    assert assign_seats([], smap()) == {}


def test_seat_observation():
    obs = seat_observation([(100, 100), (900, 400)], [A, D], smap())
    assert obs == {"A1": A}
    assert seat_observation([(100, 100)], [A], None) == {}


# ---------- per-seat windows ----------

def test_seat_window_math():
    obs = [
        (0.0, {"A1": A, "A2": U}),
        (2.0, {"A1": A}),
        (4.0, {"A1": H}),
        (6.0, {"A1": A, "A2": A}),
        (12.0, {}),
    ]
    rows = aggregate_seat_windows(obs, ["A1", "A2", "B1"], 10)
    by = {(r.start, r.seat): r for r in rows}
    a1, a2, b1 = by[(0, "A1")], by[(0, "A2")], by[(0, "B1")]
    assert (a1.frames, a1.present) == (4, 4)
    assert a1.shares[A] == pytest.approx(0.75) and a1.shares[H] == pytest.approx(0.25)
    assert a2.present == 2 and a2.shares[U] == 0.5 and a2.absent_share == 0.5
    assert b1.present == 0 and b1.absent_share == 1.0 and all(v == 0 for v in b1.shares.values())
    late = by[(10, "A1")]
    assert late.frames == 1 and late.present == 0
    assert len(rows) == 6


def test_seat_window_rejects_bad_window():
    with pytest.raises(ValueError):
        aggregate_seat_windows([], ["A1"], 0)


def test_seat_csv_roundtrip(tmp_path):
    rows = aggregate_seat_windows([(0.0, {"A1": A}), (1.0, {"A1": U})], ["A1", "B1"], 10)
    path = tmp_path / "x.seats.csv"
    write_seat_csv(rows, path)
    back = read_seat_csv(path)
    assert [(r.seat, r.frames, r.present) for r in back] == [("A1", 2, 2), ("B1", 2, 0)]
    assert back[0].shares[A] == pytest.approx(0.5)


def test_seat_summary_excludes_unknown_from_judged():
    obs = [(0.0, {"A1": A}), (1.0, {"A1": U}), (2.0, {"A1": U}), (3.0, {"A1": H}), (4.0, {})]
    summary = seat_summary(aggregate_seat_windows(obs, ["A1", "B1"], 10))
    a1 = summary["A1"]
    assert a1["attentive"] == pytest.approx(0.25)
    assert a1["attentive_of_judged"] == pytest.approx(0.5)
    assert a1["present"] == pytest.approx(0.8)
    assert math.isnan(summary["B1"]["attentive_of_judged"]) and summary["B1"]["present"] == 0


def test_plot_seats_writes_png(tmp_path):
    obs = [(t, {"A1": A if t < 15 else H, "A2": U}) for t in range(0, 30, 2)]
    rows = aggregate_seat_windows(obs, ["A1", "A2", "B1"], 10)
    out = tmp_path / "x.seats.png"
    plot_seats(rows, out, "test", {"A1": "Taro"}, [(10.0, "exercise")])
    assert out.exists() and out.stat().st_size > 1000


# ---------- seatmap pure logic ----------

def test_table_letters():
    assert [table_letter(i) for i in (0, 1, 25, 26, 27)] == ["A", "B", "Z", "AA", "AB"]


def test_next_seat_id_fills_gaps():
    assert next_seat_id([], "A") == "A1"
    assert next_seat_id(["A1", "A2", "B1"], "A") == "A3"
    assert next_seat_id(["A1", "A3"], "A") == "A2"
    assert next_seat_id(["A1", "AB1"], "B") == "B1"


def test_add_and_remove():
    s = add_seat([], 10, 10, "A")
    s = add_seat(s, 50, 10, "A")
    s = add_seat(s, 10, 90, "B")
    assert [x.id for x in s] == ["A1", "A2", "B1"]
    assert [x.id for x in remove_nearest(s, 48, 12)] == ["A1", "B1"]
    assert remove_nearest(s, 500, 500, max_dist=20) == s
    assert remove_nearest([], 0, 0) == []


def test_seats_from_points_reading_order():
    pts = [(300, 105), (100, 400), (100, 100)]
    out = seats_from_points(pts)
    assert [(x.id, x.x, x.y) for x in out] == [("A1", 100, 100), ("A2", 300, 105), ("A3", 100, 400)]


@pytest.fixture
def fake_scipy(monkeypatch):
    """scipy is optional (not installed here): a brute-force linear_sum_assignment so the
    optimal-matching branch of assign_seats runs too."""
    import itertools
    import sys
    import types

    def linear_sum_assignment(cost):
        cost = np.asarray(cost)
        n, m = cost.shape
        best = None
        if n <= m:
            for cols in itertools.permutations(range(m), n):
                c = sum(cost[i, j] for i, j in enumerate(cols))
                if best is None or c < best[0]:
                    best = (c, list(range(n)), list(cols))
        else:
            for rows in itertools.permutations(range(n), m):
                c = sum(cost[i, j] for j, i in enumerate(rows))
                if best is None or c < best[0]:
                    best = (c, list(rows), list(range(m)))
        return np.array(best[1]), np.array(best[2])

    optimize = types.ModuleType("scipy.optimize")
    optimize.linear_sum_assignment = linear_sum_assignment
    scipy = types.ModuleType("scipy")
    scipy.optimize = optimize
    monkeypatch.setitem(sys.modules, "scipy", scipy)
    monkeypatch.setitem(sys.modules, "scipy.optimize", optimize)


def test_assign_optimal_branch_radius(fake_scipy):
    heads = [(100, 200)]
    assert assign_seats(heads, smap(), widths=[100]) == {}
    assert assign_seats(heads, smap(), widths=[200]) == {0: "A1"}
    out = assign_seats([(100, 150), (100, 105)], smap(), widths=[400, 400])
    assert out[1] == "A1" and out.get(0) != "A1"
    assert assign_seats([(305, 98), (102, 103), (98, 395)], smap()) == {0: "A2", 1: "A1", 2: "B1"}
