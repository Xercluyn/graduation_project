from dataclasses import fields, replace

import numpy as np
import pytest

from attention.classifier import State
from attention.classlevel.cache import frame_to_dict, load_detections, save_cache
from attention.classlevel.label import L_WRIST, ClassThresholds, label_person
from attention.classlevel.seats import Seat, SeatMap
from attention.classlevel.tune import (
    DETAIL_SKIP, EPISODE_FIELDS, MAIN_GRID, PERSON_FIELDS, SUB_GRID, Pred, Session, SubjectFrame, build_session,
    ground_truth, main_score, pick_subject, reachable, replay, replay_all, scored, search_main,
    tag_balanced_score,
)
from attention.evaluation import Step
from attention.recording import SessionRecord
from attention.sideview.detect import DetectedObject, Person
from attention.sideview.features import L_EAR, L_SHOULDER, NOSE, R_EAR, R_SHOULDER

BACK = ClassThresholds(view="back")


def back_head(x=100.0, ear_y=100.0):
    """Back of the head: ears visible, no face; shoulders 60 px wide at y=140."""
    k = np.zeros((17, 3))
    k[L_EAR] = (x - 15, ear_y, 0.9)
    k[R_EAR] = (x + 15, ear_y, 0.9)
    k[L_SHOULDER] = (x - 30, 140, 0.9)
    k[R_SHOULDER] = (x + 30, 140, 0.9)
    return k


def record(start=10.0):
    steps = [Step("look", State.ATTENTIVE, 10, "attentive"), Step("write", State.HEAD_DOWN, 10, "writing"),
             Step("leave", State.ABSENT, 10, "absent")]
    return SessionRecord("s.mp4", 30.0, (2560, 1440), protocol_steps=steps, grace=3.0, protocol_start=start)


def test_ground_truth_skips_grace_and_pre_start():
    r = record()
    assert ground_truth(r, 5.0) == (None, "")
    assert ground_truth(r, 12.0) == (None, "attentive")  # grace
    assert ground_truth(r, 13.5) == (State.ATTENTIVE, "attentive")
    assert ground_truth(r, 21.0) == (None, "writing")
    assert ground_truth(r, 24.0) == (State.HEAD_DOWN, "writing")
    assert ground_truth(r, 35.0) == (State.ABSENT, "absent")
    assert ground_truth(r, 45.0) == (None, "")


def test_pick_subject_nearest_head_no_cut():
    near, far = back_head(x=1000), back_head(x=100)
    persons = [Person((70, 90, 130, 300), 0.9, far), Person((970, 90, 1030, 300), 0.9, near)]
    assert pick_subject(persons, (5000.0, 100.0)) == 1  # far away from both: still picked
    assert pick_subject([], (0.0, 0.0)) is None
    blank = Person((0, 0, 100, 200), 0.9, np.zeros((17, 3)))  # no head keypoints: box top-centre
    assert pick_subject([persons[0], blank], (50.0, 0.0)) == 1


def test_build_session_scales_seat_and_aligns(tmp_path):
    persons = [Person((970, 90, 1030, 300), 0.9, back_head(x=1000))]
    frames = [frame_to_dict(t, i, persons if t < 30 else [], {}) for i, t in enumerate((5.0, 14.0, 25.0, 35.0))]
    path = tmp_path / "c.json.gz"
    save_cache(path, {"video": "s.mp4", "frame_size": [1280, 720], "fps": 2.0, "imgsz": 1280}, frames)
    seat_map = SeatMap([Seat("A1", 2000.0, 200.0)], (2560, 1440))
    s = build_session("s", record(), load_detections(path), seat_map)
    assert s.seat_xy == (1000.0, 100.0)
    assert [f.expected for f in s.frames] == [None, State.ATTENTIVE, State.HEAD_DOWN, State.ABSENT]
    assert s.frames[3].kpts is None
    preds = replay(s, BACK)
    assert [p.state for p in preds] == [State.ATTENTIVE, State.ATTENTIVE, State.ATTENTIVE, State.ABSENT]


def _session():
    frames = []
    for i in range(20):
        frames.append(SubjectFrame(float(i), back_head(ear_y=100), expected=State.ATTENTIVE, tag="attentive"))
    for i in range(20, 40):
        frames.append(SubjectFrame(float(i), back_head(ear_y=134), expected=State.HEAD_DOWN, tag="writing"))
    return Session("synthetic", (100.0, 100.0), frames)


def test_search_fixes_a_bad_threshold():
    s = _session()  # ear rise: attentive 0.67, head down 0.1
    bad = replace(BACK, back_head_down_ear=0.9)  # everything head down
    assert main_score(scored(replay_all([s], bad, subs=False))) == pytest.approx(0.5)
    score, th = search_main([s], bad)
    assert score == pytest.approx(1.0)
    assert 0.1 <= th.back_head_down_ear < 0.67


def test_saved_thresholds_load(tmp_path):
    th = replace(BACK, back_head_down_ear=0.35)
    th.save(tmp_path / "t.json")
    assert ClassThresholds.load(tmp_path / "t.json") == th


def test_nose_pitch_is_head_down_with_ears_visible():
    k = back_head(ear_y=100)
    k[NOSE] = (80, 125, 0.9)  # nose well below the ears -> steep pitch
    assert label_person(k, [], BACK) == State.HEAD_DOWN
    assert label_person(k, [], replace(BACK, head_down_pitch=85)) == State.UNKNOWN
    assert reachable(k, [], State.HEAD_DOWN) and reachable(k, [], State.UNKNOWN)
    assert not reachable(k, [], State.ATTENTIVE)  # nose visible
    # pitch 79 deg = sleep pose: head down even with a device; a writing pitch (45-65 deg) is not
    assert reachable(k, ["cell phone"], State.HEAD_DOWN)
    k[NOSE] = (80, 108, 0.9)
    assert reachable(k, [], State.HEAD_DOWN) and not reachable(k, ["cell phone"], State.HEAD_DOWN)
    # a laptop blocks it only with a wrist on its keyboard area
    k[L_WRIST] = (100, 190, 0.9)
    assert not reachable(k, [DetectedObject("laptop", (60, 160, 140, 200), 0.9)], State.HEAD_DOWN)
    assert reachable(k, [DetectedObject("laptop", (400, 160, 480, 200), 0.9)], State.HEAD_DOWN)


def test_tag_balanced_score_ignores_step_length():
    preds = ([Pred(State.UNKNOWN, "long", State.UNKNOWN, "")] * 90
             + [Pred(State.UNKNOWN, "short", State.HEAD_DOWN, "")] * 10)
    assert main_score(preds) == pytest.approx(0.9)
    assert tag_balanced_score(preds) == pytest.approx(0.5)


def test_replay_memo_does_not_change_results():
    """One session replayed under many settings == a fresh session for each setting."""
    rng = np.random.default_rng(0)

    def session():
        r = np.random.default_rng(1)
        frames = []
        for i in range(120):
            k = back_head(ear_y=100 + r.uniform(0, 45))
            k[NOSE] = (80, k[L_EAR, 1] + r.uniform(0, 40), 0.9 if r.random() < 0.8 else 0.1)
            k[L_WRIST] = (100 + r.uniform(-40, 40), 170 + r.uniform(0, 10), 0.9)
            objs = [DetectedObject("laptop", (60, 160, 140, 200), 0.9)] if r.random() < 0.3 else []
            frames.append(SubjectFrame(i / 2, None if i % 37 == 5 else k, (70, 90, 130, 300), objs,
                                       State.HEAD_DOWN, "writing"))
        return Session("s", (100.0, 100.0), frames)

    shared, grids = session(), {**MAIN_GRID, **SUB_GRID}
    outputs = set()
    for _ in range(40):
        th = replace(BACK, sleep_pose_seconds=2.0, passive_minutes=0.05,
                     **{k: float(rng.choice(v)) for k, v in grids.items()})
        for subs in (True, False):
            got = replay(shared, th, subs)
            assert got == replay(session(), th, subs)
            outputs.add(tuple((p.state, p.sub) for p in got))
    assert len(outputs) > 5  # the settings do matter


def test_memo_keys_cover_every_field_the_frame_code_reads():
    assert EPISODE_FIELDS | PERSON_FIELDS <= {f.name for f in fields(ClassThresholds)}
    assert "keyboard_margin" not in DETAIL_SKIP  # frame_detail reads it (laptop in use or not)
    assert {"sleep_pitch", "sleep_ear_rise", "writing_wrist_dx", "view"}.isdisjoint(EPISODE_FIELDS | PERSON_FIELDS)
