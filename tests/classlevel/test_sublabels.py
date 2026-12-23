"""Sub-labels: writing / resting (HEAD_DOWN) and laptop_active / laptop_passive (UNKNOWN)."""

import json

import numpy as np
import pytest

from attention.classifier import State
from attention.classlevel.aggregate import (
    GROUP_FIELDS, SeatBehaviourObs, aggregate_group_windows, aggregate_seat_windows,
    aggregate_windows, frame_counts, participates, read_csv, read_group_csv, read_seat_csv,
    write_csv, write_group_csv, write_seat_csv,
)
from attention.classlevel.behaviour import (
    Facing, activity, body_activity, hand_activity, leaning_back, wrist_on_keyboard,
)
from attention.classlevel.episodes import PersonFrame, assign_subs, frame_sub
from attention.classlevel.label import (
    L_WRIST, R_WRIST, ClassThresholds, frame_detail, label_person, sleep_pose,
)
from attention.classlevel.run import HeadTracker, resolve_subs
from attention.sideview.detect import DetectedObject
from attention.sideview.features import L_EAR, L_SHOULDER, NOSE, R_EAR, R_SHOULDER

BACK = ClassThresholds(view="back")
TH = ClassThresholds()


def back_kpts(ear_y=100.0, wrist=None):
    """Back view: ears + shoulders 60 px wide at y=140 (body scale 60)."""
    a = np.zeros((17, 3))
    a[L_EAR] = (85, ear_y, 0.9)
    a[R_EAR] = (115, ear_y, 0.9)
    a[L_SHOULDER] = (70, 140, 0.9)
    a[R_SHOULDER] = (130, 140, 0.9)
    if wrist is not None:
        a[R_WRIST] = (*wrist, 0.9)
    return a


HEAD_DOWN = 130.0  # ear rise 10/60 = 0.17 -> head down (<= 0.2), not the sleep pose (> 0.0)
SLEEP = 145.0  # ears below the shoulder line -> sleep pose


# ---------- writing (per frame) ----------

@pytest.mark.parametrize("device", ["laptop", "cell phone"])
def test_book_beats_device(device):
    k = back_kpts(HEAD_DOWN)
    assert label_person(k, [device], BACK) == State.UNKNOWN
    assert label_person(k, [device, "book"], BACK) == State.HEAD_DOWN
    d = frame_detail(k, [device, "book"], BACK)
    assert d.book and d.writing and not d.laptop


def test_book_does_not_change_facing_front():
    assert label_person(back_kpts(), ["book", "laptop"], BACK) == State.ATTENTIVE
    assert not frame_detail(back_kpts(), ["book"], BACK).writing


def test_hand_proxy():
    on_desk = back_kpts(HEAD_DOWN, wrist=(120, 170))  # below the shoulders, 20 px from the head
    d = frame_detail(on_desk, [], BACK)
    assert d.state == State.HEAD_DOWN and d.hand_writing and not d.book
    far = back_kpts(HEAD_DOWN, wrist=(200, 170))  # 100 px = 1.67 body scales away
    assert not frame_detail(far, [], BACK).hand_writing
    assert frame_detail(far, [], ClassThresholds(view="back", writing_wrist_dx=2.0)).hand_writing
    above = back_kpts(HEAD_DOWN, wrist=(120, 120))  # above the shoulder line
    assert not frame_detail(above, [], BACK).hand_writing
    # a laptop given by name only counts as in use: UNKNOWN (laptop use), not writing
    d = frame_detail(on_desk, ["laptop"], BACK)
    assert d.state == State.UNKNOWN and d.laptop and not d.hand_writing


def test_sleep_pose_back_and_front():
    assert sleep_pose(back_kpts(SLEEP), BACK)
    assert not sleep_pose(back_kpts(HEAD_DOWN), BACK)
    d = frame_detail(back_kpts(SLEEP), [], BACK)
    assert d.state == State.HEAD_DOWN and d.sleep_pose
    # front view: head_height in head sizes
    a = np.zeros((17, 3))
    a[0] = (110, 137, 0.9)  # nose: head_height (140 - 137) / 14.1 = 0.21 head sizes
    a[L_EAR] = (100, 127, 0.9)
    a[L_SHOULDER] = (70, 140, 0.9)
    a[R_SHOULDER] = (130, 140, 0.9)
    assert sleep_pose(a, TH)
    assert not sleep_pose(a, ClassThresholds(sleep_head_height=0.1))


def test_thresholds_json_roundtrip(tmp_path):
    t = ClassThresholds(view="back", rest_minutes=5, sleep_pose_seconds=20, passive_minutes=3)
    path = tmp_path / "t.json"
    t.save(path)
    assert ClassThresholds.load(path) == t
    path.write_text(json.dumps({"rest_minutes": 6}), encoding="utf-8")
    assert ClassThresholds.load(path).rest_minutes == 6.0


# ---------- episodes ----------

def down_frames(t0, t1, step=0.5, **kw):
    n = int(round((t1 - t0) / step))
    return [PersonFrame(t=t0 + i * step, state=State.HEAD_DOWN, **kw) for i in range(n + 1)]


def test_long_head_down_6m59_vs_7m00():
    assert set(assign_subs(down_frames(0, 419), TH)) == {""}
    assert set(assign_subs(down_frames(0, 420), TH)) == {"resting"}


def test_sleep_pose_30s():
    short = down_frames(0, 29.5, sleep_pose=True, body_activity=0.02)
    assert set(assign_subs(short, TH)) == {""}
    held = down_frames(0, 30, sleep_pose=True, body_activity=0.02)
    assert set(assign_subs(held, TH)) == {"resting"}
    moving = down_frames(0, 60, sleep_pose=True, body_activity=0.5)  # not still
    assert set(assign_subs(moving, TH)) == {""}


def test_resting_relabels_the_whole_episode():
    frames = (down_frames(0, 100)  # plain head down first
              + down_frames(100.5, 140, sleep_pose=True, body_activity=0.0))
    subs = assign_subs(frames, TH)
    assert subs[0] == "resting" and set(subs) == {"resting"}


def test_gap_tolerance():
    def with_gap(gap):
        a = down_frames(0, 200)
        b = down_frames(200 + gap, 420 + gap)
        mid = [PersonFrame(t=200 + gap / 2, state=State.ATTENTIVE)]
        return a + mid + b
    assert set(assign_subs(with_gap(20), TH)) - {""} == {"resting"}  # 7 min incl. a 20 s gap
    subs = assign_subs(with_gap(21), TH)
    assert "resting" not in subs  # broken into two shorter episodes
    th = ClassThresholds(rest_gap_seconds=30)
    assert "resting" in assign_subs(with_gap(21), th)


def test_writing_never_rests_and_motion_check():
    book = down_frames(0, 500, book=True)
    assert set(assign_subs(book, TH)) == {"writing"}
    steady = down_frames(0, 10, hand_writing=True, hand_activity=0.2)
    assert set(assign_subs(steady, TH)) == {"writing"}
    still = down_frames(0, 10, hand_writing=True, hand_activity=0.01)  # hand resting, not writing
    assert set(assign_subs(still, TH)) == {""}
    unknown_motion = down_frames(0, 10, hand_writing=True)
    assert set(assign_subs(unknown_motion, TH)) == {"writing"}
    assert frame_sub(PersonFrame(0, State.HEAD_DOWN, hand_writing=True)) == "writing"


def laptop_frames(t0, t1, step=0.5, **kw):
    n = int(round((t1 - t0) / step))
    return [PersonFrame(t=t0 + i * step, state=State.UNKNOWN, laptop=True, **kw) for i in range(n + 1)]


def test_laptop_active():
    typing = laptop_frames(0, 30, wrist_on_keyboard=True, hand_activity=0.1, leaning_back=False)
    assert set(assign_subs(typing, TH)) == {"laptop_active"}
    # hands on the keyboard but still for 15 s: active for 10 s after the last motion only
    frames = (laptop_frames(0, 5, wrist_on_keyboard=True, hand_activity=0.1)
              + laptop_frames(5.5, 20, wrist_on_keyboard=True, hand_activity=0.0))
    subs = assign_subs(frames, TH)
    assert subs[[f.t for f in frames].index(15.0)] == "laptop_active"
    assert subs[[f.t for f in frames].index(15.5)] == ""
    leaning = laptop_frames(0, 30, wrist_on_keyboard=True, hand_activity=0.1, leaning_back=True)
    assert set(assign_subs(leaning, TH)) == {"laptop_active"}  # 2026-12-21: leaning back allowed


def test_laptop_passive_after_2_minutes():
    short = laptop_frames(0, 119.5, wrist_on_keyboard=False, leaning_back=True)
    assert set(assign_subs(short, TH)) == {""}
    long = laptop_frames(0, 120, wrist_on_keyboard=False, leaning_back=True)
    assert set(assign_subs(long, TH)) == {"laptop_passive"}
    still = laptop_frames(0, 150, wrist_on_keyboard=True, hand_activity=0.0)  # lean unknown
    assert set(assign_subs(still, TH)) == {"laptop_passive"}
    leaning_in = laptop_frames(0, 150, wrist_on_keyboard=False, leaning_back=False)
    assert set(assign_subs(leaning_in, TH)) == {""}


def test_not_laptop_no_laptop_subs():
    frames = [PersonFrame(t=i, state=State.UNKNOWN, wrist_on_keyboard=True, hand_activity=0.2)
              for i in range(200)]
    assert set(assign_subs(frames, TH)) == {""}


# ---------- behaviour helpers ----------

def test_typing_does_not_raise_body_activity():
    a = back_kpts(HEAD_DOWN, wrist=(120, 170))
    a[L_WRIST] = (90, 170, 0.9)
    b = a.copy()
    b[R_WRIST, :2] += (6, 3)
    b[L_WRIST, :2] += (-6, 3)
    assert body_activity(a, b) == pytest.approx(0.0)
    assert hand_activity(a, b) == pytest.approx(np.hypot(6, 3) / 60)
    assert activity(a, b) > 0  # the old all-keypoint activity did count the hands
    no_wrists = back_kpts(HEAD_DOWN)
    assert hand_activity(no_wrists, no_wrists) is None


def test_wrist_on_keyboard_and_lean():
    k = back_kpts(HEAD_DOWN, wrist=(120, 190))
    laptop = (100, 150, 160, 190)  # keyboard area y 170..210, x 70..190
    assert wrist_on_keyboard(k, [laptop]) is True
    assert wrist_on_keyboard(k, [(300, 150, 360, 190)]) is False
    assert wrist_on_keyboard(back_kpts(), [laptop]) is None  # no wrist visible
    assert wrist_on_keyboard(k, []) is None
    assert leaning_back(0.8) is True and leaning_back(0.3) is False and leaning_back(None) is None


def test_participation_rules():
    base = dict(standing=False, turned_back=False, head_height=0.5, activity=0.05)
    assert participates(SeatBehaviourObs(Facing.OTHER, sub="writing", **base), 0.3)
    assert not participates(SeatBehaviourObs(Facing.OTHER, **base), 0.3)
    assert participates(SeatBehaviourObs(Facing.LAPTOP, sub="laptop_active", **base), 0.3)
    assert not participates(SeatBehaviourObs(Facing.LAPTOP, sub="laptop_passive", **base), 0.3)
    assert not participates(SeatBehaviourObs(Facing.OTHER, sub="resting", **base), 0.3)


# ---------- run helpers ----------

def test_resolve_subs_per_key_and_untracked():
    records = []
    for i in range(841):  # 420 s at 2 fps
        t = i * 0.5
        records.append([("A1", PersonFrame(t, State.HEAD_DOWN)),
                        (None, PersonFrame(t, State.HEAD_DOWN, book=True)),
                        ("A2", PersonFrame(t, State.ATTENTIVE))])
    subs = resolve_subs(records, TH)
    assert subs[0] == ["resting", "writing", ""]
    assert subs[-1] == ["resting", "writing", ""]


def test_head_tracker_keeps_ids():
    tr = HeadTracker()
    a = tr.update(0.0, [(100, 100), (300, 100)], [60, 60])
    b = tr.update(0.5, [(305, 102), (102, 99)], [60, 60])
    assert b == {0: a[1], 1: a[0]}
    c = tr.update(1.0, [(600, 100)], [60])  # far away -> new id
    assert c[0] not in a.values()
    d = tr.update(30.0, [(100, 100)], [60])  # old tracks expired after 20 s
    assert d[0] not in a.values()


# ---------- CSVs ----------

def test_class_csv_subs_roundtrip(tmp_path):
    frames = [frame_counts(0.0, [State.HEAD_DOWN, State.UNKNOWN], ["writing", "laptop_passive"]),
              frame_counts(0.5, [State.HEAD_DOWN, State.ATTENTIVE], ["resting", ""])]
    rows = aggregate_windows(frames, 10)
    assert rows[0].subs["writing"] == pytest.approx(0.25)
    assert rows[0].subs["laptop_active"] == 0.0
    path = tmp_path / "c.csv"
    write_csv(rows, path)
    header = path.read_text(encoding="utf-8").splitlines()[0].split(",")
    assert header[-8:-4] == ["writing", "resting", "laptop_active", "laptop_passive"]
    back = read_csv(path)
    assert back[0].subs["resting"] == pytest.approx(0.25)
    assert back[0].subs["laptop_passive"] == pytest.approx(0.25)


def test_old_csvs_still_read(tmp_path):
    old = tmp_path / "old.class.csv"
    old.write_text("start,end,frames,mean_persons,attentive,head_down,distracted,unknown\n"
                   "0,10,20,3.000,0.5000,0.2500,0.0000,0.2500\n", encoding="utf-8")
    rows = read_csv(old)
    assert rows[0].shares[State.HEAD_DOWN] == pytest.approx(0.25)
    assert rows[0].subs == {"writing": None, "resting": None, "laptop_active": None,
                            "laptop_passive": None}
    from attention.classlevel.report import main as report_main, overall_sub
    assert overall_sub(rows, "writing") is None
    assert report_main([str(old)]) == 0
    old_seats = tmp_path / "old.seats.csv"
    old_seats.write_text("start,end,seat,frames,present,attentive,head_down,distracted,unknown\n"
                         "0,10,A1,20,18,0.5000,0.2500,0.0000,0.2500\n", encoding="utf-8")
    srows = read_seat_csv(old_seats)
    assert srows[0].subs["writing"] is None


def test_seat_csv_subs(tmp_path):
    obs = [(0.0, {"A1": (State.HEAD_DOWN, "writing"), "A2": State.ATTENTIVE}),
           (0.5, {"A1": (State.HEAD_DOWN, "resting")})]
    rows = aggregate_seat_windows(obs, ["A1", "A2"], 10)
    a1 = next(r for r in rows if r.seat == "A1")
    assert a1.subs["writing"] == pytest.approx(0.5) and a1.subs["resting"] == pytest.approx(0.5)
    path = tmp_path / "s.csv"
    write_seat_csv(rows, path)
    assert read_seat_csv(path)[0].subs["writing"] == pytest.approx(0.5)


def test_report_with_subs(tmp_path):
    frames = [frame_counts(t, [State.HEAD_DOWN, State.UNKNOWN, State.ATTENTIVE],
                           ["writing", "laptop_active", ""]) for t in (0.0, 0.5, 10.0)]
    path = tmp_path / "l.class.csv"
    write_csv(aggregate_windows(frames, 10), path)
    from attention.classlevel.report import main as report_main, overall_sub, stack_series
    rows = read_csv(path)
    assert overall_sub(rows, "writing") == pytest.approx(1 / 3, abs=1e-4)
    names = [n for n, _, _ in stack_series(rows)]
    assert "writing" in names and "head_down (other)" in names and "laptop_active" in names
    assert report_main([str(path)]) == 0
    assert (tmp_path / "l.class.png").exists()


def test_groups_csv(tmp_path):
    seats = ["A1", "A2", "B1"]
    obs = [(0.0, {"A1": (State.ATTENTIVE, ""), "A2": (State.HEAD_DOWN, "writing"),
                  "B1": (State.UNKNOWN, "laptop_passive")}),
           (0.5, {"A1": (State.UNKNOWN, ""), "B1": (State.HEAD_DOWN, "resting")})]
    base = dict(standing=False, turned_back=False, head_height=0.5, activity=0.05)
    bobs = [(0.0, {"A1": SeatBehaviourObs(Facing.FRONT, **base),
                   "A2": SeatBehaviourObs(Facing.OTHER, sub="writing", **base),
                   "B1": SeatBehaviourObs(Facing.LAPTOP, sub="laptop_passive", **base)})]
    rows = aggregate_group_windows(obs, seats, 10, bobs)
    a = next(r for r in rows if r.group == "A")
    b = next(r for r in rows if r.group == "B")
    assert a.present == 3 and b.present == 2
    assert a.shares["writing"] == pytest.approx(1 / 3)
    assert a.attentive_of_judged == pytest.approx(0.5)
    assert a.participation == pytest.approx(1.0)
    assert b.participation == pytest.approx(0.0)
    assert b.shares["resting"] == pytest.approx(0.5) and b.attentive_of_judged == pytest.approx(0.0)
    path = tmp_path / "g.csv"
    write_group_csv(rows, path)
    assert path.read_text(encoding="utf-8").splitlines()[0].split(",") == list(GROUP_FIELDS)
    back = read_group_csv(path)
    assert back[0].group == "A" and back[0].shares["writing"] == pytest.approx(1 / 3, abs=1e-4)
    assert back[1].shares["laptop_passive"] == pytest.approx(0.5)
    # no behaviour observations -> participation empty
    assert aggregate_group_windows(obs, seats, 10)[0].participation is None


def test_steep_nose_is_sleep_pose_and_never_hand_writing():
    from attention.sideview.features import NOSE

    k = back_kpts(100.0, wrist=(120, 170))  # ears high, hand on the desk under the head
    ear = k[3, :2] if k[3, 2] >= 0.5 else k[4, :2]
    k[NOSE] = (ear[0] + 10, ear[1] + 40, 0.9)  # 76 deg
    d = frame_detail(k, [], BACK)
    assert d.state == State.HEAD_DOWN and d.sleep_pose and not d.hand_writing
    assert frame_detail(k, ["book"], BACK).writing  # a book still wins
    d = frame_detail(k, [], ClassThresholds(view="back", sleep_pitch=80))
    assert not d.sleep_pose and d.hand_writing


# ---------- a laptop counts only when it is used (back view, 2026-12-23) ----------

LAPTOP = DetectedObject("laptop", (100, 150, 160, 190), 0.9)  # keyboard area y 170..210, x 70..190
FAR_LAPTOP = DetectedObject("laptop", (400, 150, 460, 190), 0.9)
PHONE = DetectedObject("cell phone", (110, 160, 120, 180), 0.9)
BOOK = DetectedObject("book", (100, 160, 130, 180), 0.9)


def test_head_down_with_hands_on_the_laptop_is_unknown():
    d = frame_detail(back_kpts(HEAD_DOWN, wrist=(120, 180)), [LAPTOP], BACK)
    assert d.state == State.UNKNOWN and d.laptop and not d.writing


@pytest.mark.parametrize("wrist, writing", [(None, False), ((120, 165), True)])
def test_head_down_beside_an_unused_laptop(wrist, writing):
    # no visible wrist, or a wrist above the keyboard area (still on the desk under the head)
    d = frame_detail(back_kpts(HEAD_DOWN, wrist=wrist), [LAPTOP, FAR_LAPTOP], BACK)
    assert d.state == State.HEAD_DOWN and not d.laptop
    assert d.hand_writing is writing


def test_keyboard_margin_decides_what_counts_as_used():
    k = back_kpts(HEAD_DOWN, wrist=(85, 180))  # 15 px left of the laptop box
    assert label_person(k, [LAPTOP], BACK) == State.UNKNOWN
    assert label_person(k, [LAPTOP], ClassThresholds(view="back", keyboard_margin=0.0)) == State.HEAD_DOWN


def test_phone_still_unknown_beside_an_unused_laptop():
    d = frame_detail(back_kpts(HEAD_DOWN, wrist=(120, 165)), [PHONE, FAR_LAPTOP], BACK)
    assert d.state == State.UNKNOWN and not d.writing


@pytest.mark.parametrize("obj", [LAPTOP, PHONE, "laptop", "cell phone"])
def test_sleep_pose_beats_devices_but_needs_time_to_rest(obj):
    d = frame_detail(back_kpts(SLEEP, wrist=(120, 180)), [obj], BACK)
    assert d.state == State.HEAD_DOWN and d.sleep_pose and not d.writing and not d.laptop

    def subs(seconds, activity):
        return set(assign_subs([PersonFrame(t=i * 0.5, state=d.state, sleep_pose=d.sleep_pose,
                                            body_activity=activity) for i in range(seconds * 2 + 1)], BACK))
    assert subs(30, 0.05) == {"resting"}
    assert subs(29, 0.05) == {""} and subs(30, 0.5) == {""}


def test_book_wins_over_a_used_laptop():
    d = frame_detail(back_kpts(HEAD_DOWN, wrist=(120, 180)), [BOOK, LAPTOP], BACK)
    assert d.state == State.HEAD_DOWN and d.book


def test_head_up_keeps_laptop_time_with_the_hands_off():
    k = back_kpts()
    k[NOSE] = (125, 105, 0.9)  # profile, head up
    d = frame_detail(k, [FAR_LAPTOP], BACK)
    assert d.state == State.UNKNOWN and d.laptop  # candidate for laptop_active / laptop_passive


def test_front_view_ignores_the_hands():
    k = back_kpts(135)
    k[NOSE] = (100, 150, 0.9)  # pitch 45+ deg
    assert label_person(k, [], TH) == State.HEAD_DOWN
    assert label_person(k, [FAR_LAPTOP], TH) == State.UNKNOWN
