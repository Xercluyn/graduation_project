import numpy as np
import pytest

from attention.classifier import State
from attention.classlevel.behaviour import (
    Behaviour,
    BehaviourThresholds,
    Facing,
    activity,
    behaviour_flags,
    body_scale,
    facing_target,
    head_point,
)
from attention.sideview.features import L_EAR, L_EYE, L_SHOULDER, NOSE, R_EAR, R_EYE, R_SHOULDER

IDX = {"nose": NOSE, "l_eye": L_EYE, "r_eye": R_EYE, "l_ear": L_EAR, "r_ear": R_EAR,
       "l_sh": L_SHOULDER, "r_sh": R_SHOULDER}


def kpts(**points):
    a = np.zeros((17, 3))
    for name, p in points.items():
        a[IDX[name]] = (p[0], p[1], p[2] if len(p) > 2 else 0.9)
    return a


def seated(**extra):
    # head at y=100, shoulders 60 px wide at y=140 -> scale 60, head_height 40/60
    base = dict(nose=(100, 100), l_eye=(93, 95), r_eye=(107, 95), l_ear=(85, 100), r_ear=(115, 100),
                l_sh=(70, 140), r_sh=(130, 140))
    base.update(extra)
    return kpts(**base)


def test_head_point_and_scale():
    k = seated()
    assert head_point(k) == (100.0, 100.0)
    assert body_scale(k) == pytest.approx(60)
    back = kpts(l_ear=(90, 100), r_ear=(110, 104))
    assert head_point(back) == (100.0, 102.0)
    assert body_scale(back) is None
    no_shoulders = kpts(nose=(100, 100), l_ear=(85, 100))
    assert body_scale(no_shoulders) == pytest.approx(30)
    assert head_point(np.zeros((17, 3))) is None


def test_standing_needs_seat_reference():
    assert behaviour_flags(seated()).standing is None
    assert behaviour_flags(seated(), seat_head_xy=(100, 100)).standing is False
    # head 100 px above the seat reference -> 100/60 = 1.67 >= 1.5
    assert behaviour_flags(seated(), seat_head_xy=(100, 200)).standing is True


def test_turned_back_only_in_back_view():
    assert not behaviour_flags(seated(), view="front").turned_back
    assert behaviour_flags(seated(), view="back").turned_back
    back_of_head = kpts(l_ear=(85, 100), r_ear=(115, 100), l_sh=(70, 140), r_sh=(130, 140))
    assert not behaviour_flags(back_of_head, view="back").turned_back


def test_head_height():
    assert behaviour_flags(seated()).head_height == pytest.approx(40 / 60)
    assert behaviour_flags(kpts(nose=(100, 100), l_ear=(85, 100))).head_height is None


def test_activity_normalised_by_scale():
    a = seated()
    b = a.copy()
    b[:, 0] += 6  # every point moves 6 px; scale 60 -> 0.1
    b[:, 2] = a[:, 2]
    assert activity(a, b) == pytest.approx(0.1)
    assert activity(a, a) == pytest.approx(0.0)


def test_activity_none_cases():
    a = kpts(nose=(100, 100), l_ear=(85, 100))  # only 2 points
    assert activity(a, a) is None
    no_scale = kpts(l_ear=(85, 100), r_ear=(115, 100), l_eye=(93, 95))  # 3 points, no shoulders/nose
    assert activity(no_scale, no_scale) is None


# ---------- facing target (participation) ----------

STILL = Behaviour(standing=False, turned_back=False, head_height=0.7)
TURNED = Behaviour(standing=False, turned_back=True, head_height=0.7)


def test_no_hand_raise_field():
    assert not hasattr(behaviour_flags(seated()), "hand_raised")
    assert not hasattr(BehaviourThresholds(), "hand_above_head")
    assert BehaviourThresholds().max_activity == pytest.approx(0.3)


def test_facing_front_when_attentive():
    assert facing_target(State.ATTENTIVE, [], STILL, True) == Facing.FRONT
    assert facing_target(State.ATTENTIVE, ["laptop"], STILL, True) == Facing.FRONT


def test_facing_turned_back_is_other():
    assert facing_target(State.UNKNOWN, ["laptop"], TURNED, True) == Facing.OTHER


def test_facing_unknown_without_usable_head():
    assert facing_target(State.UNKNOWN, ["laptop"], STILL, False) == Facing.UNKNOWN


def test_facing_laptop_needs_detected_laptop():
    assert facing_target(State.UNKNOWN, ["laptop"], STILL, True) == Facing.LAPTOP
    assert facing_target(State.HEAD_DOWN, ["laptop", "cell phone"], STILL, True) == Facing.LAPTOP
    assert facing_target(State.UNKNOWN, ["cell phone"], STILL, True) == Facing.OTHER
    assert facing_target(State.UNKNOWN, [], STILL, True) == Facing.OTHER


def test_head_down_without_device_is_other():
    assert facing_target(State.HEAD_DOWN, [], STILL, True) == Facing.OTHER
