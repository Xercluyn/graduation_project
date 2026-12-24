"""Raised diagonal back camera: profile-toward-the-front rule and box-width head height."""

from dataclasses import replace

import numpy as np

from attention.classifier import State
from attention.classlevel.label import ClassThresholds, frame_detail, label_person

OLD = ClassThresholds(view="back")
DIAG = replace(OLD, box_head_down=0.12, box_sleep=0.09, front_dir=-1.0)
WIDTH = 300.0


def person(nose=(460, 300, 0.8), l_eye=(465, 292, 0.8), r_eye=(462, 292, 0.1), l_ear=(500, 302, 0.95),
           r_ear=(495, 302, 0.1), l_sh=(560, 380, 0.95), r_sh=(480, 380, 0.95)):
    k = np.zeros((17, 3))
    k[:7] = [nose, l_eye, r_eye, l_ear, r_ear, l_sh, r_sh]
    return k


def test_profile_toward_front_is_attentive_only_with_the_rule_on():
    assert label_person(person(), [], OLD, WIDTH) == State.UNKNOWN
    assert label_person(person(), [], DIAG, WIDTH) == State.ATTENTIVE


def test_both_eyes_visible_is_the_laptop_not_the_front():
    assert label_person(person(r_eye=(462, 292, 0.85)), [], DIAG, WIDTH) == State.UNKNOWN


def test_profile_away_from_the_front_stays_unknown():
    assert label_person(person(), [], replace(DIAG, front_dir=1.0), WIDTH) == State.UNKNOWN


def test_nose_pitched_down_is_not_facing_the_front():
    assert label_person(person(nose=(460, 335, 0.8)), [], DIAG, WIDTH) != State.ATTENTIVE


# asleep, edge-on shoulders (10 px apart), weak nose: ear rise divides by 10 px and looks high
SLEEP = dict(nose=(620, 398, 0.3), l_eye=(615, 390, 0.02), r_eye=(618, 390, 0.4), l_ear=(600, 385, 0.02),
             r_ear=(600, 375, 0.8), l_sh=(520, 380, 0.8), r_sh=(530, 380, 0.8))


def test_edge_on_sleep_is_head_down_with_box_height():
    k = person(**SLEEP)
    assert label_person(k, [], OLD, WIDTH) != State.HEAD_DOWN
    detail = frame_detail(k, [], DIAG, WIDTH)
    assert detail.state == State.HEAD_DOWN and detail.sleep_pose


def test_box_height_works_when_ears_are_too_weak_for_the_old_rule():
    k = person(**{**SLEEP, "r_ear": (600, 375, 0.4)})
    assert label_person(k, [], OLD, WIDTH) == State.UNKNOWN
    assert label_person(k, [], DIAG, WIDTH) == State.HEAD_DOWN


def test_without_a_box_the_older_rules_apply():
    for k in (person(), person(**SLEEP)):
        assert label_person(k, [], DIAG) == label_person(k, [], OLD)


def test_new_fields_survive_save_and_load(tmp_path):
    DIAG.save(tmp_path / "t.json")
    assert ClassThresholds.load(tmp_path / "t.json") == DIAG
