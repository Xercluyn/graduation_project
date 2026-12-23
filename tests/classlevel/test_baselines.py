"""Per-person baselines for peer / leaning back / out of seat (2026-12-21)."""

from attention.classifier import State
from attention.classlevel.baselines import (
    BaselineThresholds, apply_baselines, untracked_frame, usual_direction,
)
from attention.classlevel.episodes import PersonFrame
from attention.classlevel.run import baseline_records

TH = BaselineThresholds()  # min_frames 20, lean_delta 0.3, stand_rise 1.5
N = 30


def pf(i=0, **kw):
    base = dict(t=i * 0.5, state=State.UNKNOWN, head_height=0.5, head_y=100.0, scale=60.0)
    base.update(kw)
    return PersonFrame(**base)


def series(n=N, **kw):
    return [pf(i, **kw) for i in range(n)]


# ---------- peer ----------

def test_pair_always_facing_each_other_is_not_peer():
    # across the table: always facing +1, a "neighbour" on that side every frame
    out = apply_baselines(series(face_dir=1, neighbour_sides=frozenset({1})), TH)
    assert not any(f.peer for f in out)


def test_turn_toward_neighbour_away_from_usual_is_peer():
    frames = series(face_dir=1, neighbour_sides=frozenset({-1}))
    frames[10] = pf(10, face_dir=-1, neighbour_sides=frozenset({-1}))
    out = apply_baselines(frames, TH)
    assert [i for i, f in enumerate(out) if f.peer] == [10]


def test_turn_without_neighbour_on_that_side_is_not_peer():
    frames = series(face_dir=1, neighbour_sides=frozenset({1}))
    frames[10] = pf(10, face_dir=-1, neighbour_sides=frozenset({1}))
    assert not any(f.peer for f in apply_baselines(frames, TH))


def test_peer_lean_always_counts():
    frames = series(face_dir=1)
    frames[3] = pf(3, face_dir=1, peer_lean=True)
    out = apply_baselines(frames, TH)
    assert [i for i, f in enumerate(out) if f.peer] == [3]
    # frame-level peer from before the baselines is replaced
    assert not apply_baselines(series(face_dir=1, peer=True), TH)[0].peer


def test_too_few_frames_no_turn_flag_and_no_leaning():
    frames = series(n=TH.min_frames - 1, face_dir=1, neighbour_sides=frozenset({-1}),
                    leaning_back=True)
    frames[5] = pf(5, face_dir=-1, neighbour_sides=frozenset({-1}), head_height=2.0)
    out = apply_baselines(frames, TH)
    assert not any(f.peer for f in out)
    assert all(f.leaning_back is None for f in out)
    assert usual_direction(frames, TH.min_frames) is None


def test_usual_direction_tie_is_none():
    frames = series(n=20, face_dir=1) + series(n=20, face_dir=-1)
    assert usual_direction(frames, TH.min_frames) is None
    assert usual_direction(series(face_dir=-1), TH.min_frames) == -1


# ---------- leaning back ----------

def test_leaning_back_relative_to_own_median():
    # this person sits upright (0.9) all the time: no lean although 0.9 > the fixed 0.6
    upright = apply_baselines(series(head_height=0.9, leaning_back=True), TH)
    assert all(f.leaning_back is False for f in upright)
    frames = series(head_height=0.4)
    frames[7] = pf(7, head_height=0.7)  # median 0.4 + 0.3
    frames[8] = pf(8, head_height=0.69)
    frames[9] = pf(9, head_height=None)
    out = apply_baselines(frames, TH)
    assert out[7].leaning_back is True
    assert out[8].leaning_back is False
    assert out[9].leaning_back is None


# ---------- out of seat ----------

def test_out_of_seat_by_head_rise():
    frames = series(out_of_seat=True)  # frame-level seat standing is replaced
    frames[4] = pf(4, head_y=100.0 - 1.5 * 60.0)
    frames[5] = pf(5, head_y=100.0 - 1.4 * 60.0)
    frames[6] = pf(6, head_y=10.0, scale=None)
    out = apply_baselines(frames, TH)
    assert [i for i, f in enumerate(out) if f.out_of_seat] == [4]


def test_out_of_seat_by_standing_pose_even_with_few_frames():
    frames = [pf(0, standing_pose=True), pf(1, standing_pose=False), pf(2, head_y=0.0)]
    out = apply_baselines(frames, TH)
    assert [f.out_of_seat for f in out] == [True, False, False]


# ---------- untracked ----------

def test_untracked_frame():
    f = untracked_frame(pf(peer=True, peer_lean=False, face_dir=-1, neighbour_sides=frozenset({-1}),
                           leaning_back=True, out_of_seat=True, standing_pose=None))
    assert (f.peer, f.leaning_back, f.out_of_seat) == (False, None, False)
    f = untracked_frame(pf(peer_lean=True, standing_pose=True))
    assert (f.peer, f.leaning_back, f.out_of_seat) == (True, None, True)


def test_baseline_records_per_key_and_untracked():
    a = series(head_height=0.4)
    a[7] = pf(7, head_height=1.0)
    records = [[("A1", a[i]), (None, pf(i, head_height=1.0, leaning_back=True))] for i in range(N)]
    out = baseline_records(records, TH)
    assert [fi for fi, persons in enumerate(out) if persons[0][1].leaning_back] == [7]
    assert all(persons[0][0] == "A1" and persons[1][0] is None for persons in out)
    assert all(persons[1][1].leaning_back is None for persons in out)


# ---------- end to end ----------

def test_run_writes_baselined_flags(monkeypatch, tmp_path):
    """Constant posture all lesson: frame-level leaning back would fire on every frame of the
    upright student; against their own baseline it never does."""
    import attention.sideview.detect as detect_mod
    from attention.classlevel import run as run_mod
    from attention.classlevel.aggregate import read_behaviour_csv, read_csv
    from attention.classlevel.seats import Seat, SeatMap
    from tests.classlevel.test_run_pipeline import FakeDetector, FakeSource, back_person

    class Upright(FakeDetector):
        def detect(self, frame, track=False):
            det = super().detect(frame, track)
            det.persons[0] = back_person(100, ear_y=90.0)  # head height 50/60 > 0.6
            return det

    monkeypatch.setattr(detect_mod, "SideViewDetector", Upright)
    monkeypatch.setattr(run_mod, "FrameSource", FakeSource)
    seats = tmp_path / "seats.json"
    SeatMap([Seat("A1", 100, 100), Seat("B1", 300, 100)], (400, 240)).save(seats)
    out = tmp_path / "l.class.csv"
    (tmp_path / "x.mp4").write_bytes(b"")
    assert run_mod.main(["--source", str(tmp_path / "x.mp4"), "--fps", "2", "--window", "60",
                         "--view", "back", "--seats", str(seats), "--out", str(out),
                         "--no-history"]) == 0
    assert all(r.flags["leaning_back"] == 0.0 and r.flags["out_of_seat"] == 0.0
               for r in read_csv(out))
    beh = read_behaviour_csv(out.with_suffix(".behaviour.csv"))
    assert all(r.leaning_back_share == 0.0 and r.peer_share == 0.0 for r in beh)
