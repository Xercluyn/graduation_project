from attention.classlevel.seatmap import relabel_nearest
from attention.classlevel.seats import Seat


def test_relabel_nearest_moves_seat_into_group():
    seats = [Seat("A1", 0, 0), Seat("A2", 100, 0), Seat("B1", 200, 0)]
    out = relabel_nearest(seats, 98, 1, "B")
    assert [s.id for s in out] == ["A1", "B2", "B1"]
    assert (out[1].x, out[1].y) == (100, 0)


def test_relabel_nearest_noop_cases():
    seats = [Seat("A1", 0, 0), Seat("B1", 200, 0)]
    assert relabel_nearest(seats, 1, 0, "A") == seats           # already in that group
    assert relabel_nearest(seats, 500, 500, "C", max_dist=10) == seats  # too far
    assert relabel_nearest([], 0, 0, "A") == []
