"""End-to-end run with a fake detector and frame source: sub-labels reach every CSV."""

import numpy as np
import pytest

import attention.sideview.detect as detect_mod
from attention.classlevel import run as run_mod
from attention.classlevel.aggregate import read_behaviour_csv, read_csv, read_group_csv, read_seat_csv
from attention.classlevel.seats import Seat, SeatMap
from attention.sideview.detect import DetectedObject, FrameDetections, Person
from attention.sideview.features import L_EAR, L_SHOULDER, R_EAR, R_SHOULDER

SECONDS = 450  # > 7 min
FPS = 2


def back_person(x, ear_y=130.0):
    k = np.zeros((17, 3))
    k[L_EAR] = (x - 15, ear_y, 0.9)
    k[R_EAR] = (x + 15, ear_y, 0.9)
    k[L_SHOULDER] = (x - 30, 140, 0.9)
    k[R_SHOULDER] = (x + 30, 140, 0.9)
    return Person((x - 40, 80, x + 40, 200), 0.9, k)


class FakeDetector:
    def __init__(self, *a, **kw):
        pass

    def detect(self, frame, track=False):
        persons = [back_person(100), back_person(300)]  # both head down (ear rise 0.17)
        book = DetectedObject("book", (280, 160, 320, 190), 0.8)
        return FrameDetections(persons, [book], {1: [book]})


class FakeSource:
    def __init__(self, source, *a, **kw):
        self.is_file = True
        self.n = 0

    def read(self):
        if self.n >= SECONDS * FPS:
            return None
        t = self.n / FPS
        self.n += 1
        return np.zeros((240, 400, 3), np.uint8), t, t * 1000

    def release(self):
        pass


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(detect_mod, "SideViewDetector", FakeDetector)
    monkeypatch.setattr(run_mod, "FrameSource", FakeSource)


def test_run_with_seats(fake, tmp_path):
    seats = tmp_path / "seats.json"
    SeatMap([Seat("A1", 100, 100), Seat("B1", 300, 100)], (400, 240)).save(seats)
    out = tmp_path / "l.class.csv"
    (tmp_path / "x.mp4").write_bytes(b"")
    rc = run_mod.main(["--source", str(tmp_path / "x.mp4"), "--fps", str(FPS), "--window", "60",
                       "--view", "back", "--seats", str(seats), "--out", str(out),
                       "--history", str(tmp_path / "h.csv")])
    assert rc == 0
    rows = read_csv(out)
    assert rows[0].subs["resting"] == pytest.approx(0.5)  # A1: whole episode relabelled
    assert rows[0].subs["writing"] == pytest.approx(0.5)  # B1: book
    seat = {r.seat: r for r in read_seat_csv(out.with_suffix(".seats.csv")) if r.start == 0}
    assert seat["A1"].subs["resting"] == pytest.approx(1.0)
    assert seat["B1"].subs["writing"] == pytest.approx(1.0)
    groups = {r.group: r for r in read_group_csv(out.with_suffix(".groups.csv")) if r.start == 0}
    assert groups["A"].shares["resting"] == pytest.approx(1.0)
    assert groups["B"].shares["writing"] == pytest.approx(1.0)
    assert groups["A"].participation == pytest.approx(0.0)
    assert groups["B"].participation == pytest.approx(1.0)  # writing + still counts
    beh = read_behaviour_csv(out.with_suffix(".behaviour.csv"))
    assert beh[0].body_activity is not None
    from attention.classlevel.history import read_history
    hist = read_history(tmp_path / "h.csv")
    assert [h["lesson_id"] for h in hist] == ["l"]
    assert hist[0]["participation"] != ""


def test_run_without_seats_uses_in_memory_tracker(fake, tmp_path):
    out = tmp_path / "n.class.csv"
    (tmp_path / "x.mp4").write_bytes(b"")
    rc = run_mod.main(["--source", str(tmp_path / "x.mp4"), "--fps", str(FPS), "--window", "60",
                       "--view", "back", "--out", str(out), "--no-history"])
    assert rc == 0
    rows = read_csv(out)
    assert rows[0].subs["resting"] == pytest.approx(0.5)
    assert rows[0].subs["writing"] == pytest.approx(0.5)
    assert not out.with_suffix(".groups.csv").exists()
    text = out.read_text(encoding="utf-8")
    assert "track" not in text  # no ids written
    assert not (tmp_path / "runs").exists()
