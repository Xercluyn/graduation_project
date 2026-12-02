import pytest

from attention.classifier import State
from attention.classlevel.aggregate import (
    CSV_FIELDS,
    LABELS,
    aggregate_windows,
    frame_counts,
    read_csv,
    write_csv,
)

A, H, D, U = State.ATTENTIVE, State.HEAD_DOWN, State.DISTRACTED, State.UNKNOWN


def test_frame_counts():
    f = frame_counts(1.5, [A, A, U, D])
    assert f.t == 1.5 and f.persons == 4
    assert f.counts == {A: 2, H: 0, D: 1, U: 1}


def test_frame_counts_empty():
    f = frame_counts(0, [])
    assert f.persons == 0 and all(v == 0 for v in f.counts.values())


def test_window_shares_pool_persons():
    frames = [frame_counts(0.0, [A, A, U, U]), frame_counts(5.0, [A, H])]
    (row,) = aggregate_windows(frames, 10)
    assert (row.start, row.end, row.frames) == (0, 10, 2)
    assert row.mean_persons == 3
    assert row.shares[A] == pytest.approx(3 / 6)
    assert row.shares[U] == pytest.approx(2 / 6)
    assert row.shares[H] == pytest.approx(1 / 6)
    assert row.shares[D] == 0
    assert sum(row.shares.values()) == pytest.approx(1)


def test_windows_split_and_skip_empty():
    frames = [frame_counts(1, [A]), frame_counts(9.99, [U]), frame_counts(10, [D]),
              frame_counts(35, [H])]
    rows = aggregate_windows(frames, 10)
    assert [(r.start, r.end) for r in rows] == [(0, 10), (10, 20), (30, 40)]
    assert rows[0].shares[A] == 0.5
    assert rows[1].shares[D] == 1.0
    assert rows[2].shares[H] == 1.0


def test_window_with_no_persons():
    (row,) = aggregate_windows([frame_counts(2, []), frame_counts(3, [])], 10)
    assert row.frames == 2 and row.mean_persons == 0
    assert row.shares == {s: 0.0 for s in LABELS}


def test_unsorted_frames():
    rows = aggregate_windows([frame_counts(15, [A]), frame_counts(1, [U])], 10)
    assert [r.start for r in rows] == [0, 10]


def test_invalid_window():
    with pytest.raises(ValueError):
        aggregate_windows([], 0)


def test_csv_roundtrip(tmp_path):
    rows = aggregate_windows(
        [frame_counts(0, [A, U, U]), frame_counts(12, [H, D]), frame_counts(13, [])], 10)
    path = tmp_path / "x.class.csv"
    write_csv(rows, path)
    assert path.read_text().splitlines()[0] == ",".join(CSV_FIELDS)
    back = read_csv(path)
    assert len(back) == len(rows)
    for a, b in zip(rows, back):
        assert (a.start, a.end, a.frames) == (b.start, b.end, b.frames)
        assert b.mean_persons == pytest.approx(a.mean_persons, abs=1e-3)
        for s in LABELS:
            assert b.shares[s] == pytest.approx(a.shares[s], abs=1e-4)
