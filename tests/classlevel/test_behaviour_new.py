import numpy as np
import pytest

from attention.classlevel.behaviour import (
    L_HIP,
    L_KNEE,
    L_WRIST,
    R_HIP,
    R_KNEE,
    R_WRIST,
    BehaviourThresholds,
    chin_on_hand,
    face_direction,
    neighbour_sides,
    peer_flags,
    standing_pose,
)
from attention.sideview.features import L_EAR, L_EYE, L_SHOULDER, NOSE, R_EAR, R_EYE, R_SHOULDER

IDX = {"nose": NOSE, "l_eye": L_EYE, "r_eye": R_EYE, "l_ear": L_EAR, "r_ear": R_EAR,
       "l_sh": L_SHOULDER, "r_sh": R_SHOULDER, "l_wr": L_WRIST, "r_wr": R_WRIST,
       "l_hip": L_HIP, "r_hip": R_HIP, "l_knee": L_KNEE, "r_knee": R_KNEE}


def kpts(**points):
    a = np.zeros((17, 3))
    for name, p in points.items():
        a[IDX[name]] = (p[0], p[1], p[2] if len(p) > 2 else 0.9)
    return a


def frontal(x=100, **extra):
    # head at (x, 100) facing the camera, shoulders 60 px wide at y=140 -> scale 60
    base = dict(nose=(x, 100), l_eye=(x - 7, 95), r_eye=(x + 7, 95), l_ear=(x - 15, 100),
                r_ear=(x + 15, 100), l_sh=(x - 30, 140), r_sh=(x + 30, 140))
    base.update(extra)
    return kpts(**base)


def profile(x=100, direction=1):
    # face pointing toward image right (+1) or left (-1): nose ahead of the single visible ear
    return kpts(nose=(x + 10 * direction, 100), r_eye=(x + 5 * direction, 95),
                l_ear=(x - 5 * direction, 100), l_sh=(x - 30, 140), r_sh=(x + 30, 140))


def test_new_threshold_defaults():
    t = BehaviourThresholds()
    assert t.chin_hand_dist == pytest.approx(0.6)
    assert t.peer_head_dist == pytest.approx(2.5)
    assert t.standing_thigh_min == pytest.approx(0.8)
    assert t.standing_thigh_max_angle == pytest.approx(35.0)
    assert t.peer_laptop_margin == pytest.approx(0.25)
    assert t.peer_scale_ratio == pytest.approx(1.5)
    assert t.peer_row_dy == pytest.approx(1.0)
    assert t.standing_rise == pytest.approx(1.5) and t.max_activity == pytest.approx(0.3)


# ---------- chin on hand ----------

def test_chin_on_hand_true_when_wrist_at_chin():
    # chin = (100, 100 + 0.25*60) = (100, 115); wrist ~11 px away, limit 0.6*60 = 36
    assert chin_on_hand(frontal(l_wr=(105, 125))) is True


def test_chin_on_hand_false_when_wrists_low():
    assert chin_on_hand(frontal(l_wr=(80, 220), r_wr=(120, 220))) is False


def test_chin_on_hand_fallback_without_nose():
    # ears only: chin = (100, 100 + 0.4*60) = (100, 124)
    k = kpts(l_ear=(85, 100), r_ear=(115, 100), l_sh=(70, 140), r_sh=(130, 140), r_wr=(100, 130))
    assert chin_on_hand(k) is True


def test_chin_on_hand_none_cases():
    assert chin_on_hand(frontal()) is None  # no wrist
    assert chin_on_hand(kpts(l_sh=(70, 140), r_sh=(130, 140), l_wr=(100, 115))) is None  # no head
    no_scale = kpts(l_ear=(85, 100), r_ear=(115, 100), l_wr=(100, 120))
    assert chin_on_hand(no_scale) is None
    hidden = frontal(l_wr=(105, 125, 0.1))  # wrist below MIN_CONF
    assert chin_on_hand(hidden) is None


# ---------- standing pose ----------

def test_standing_pose_vertical_thigh():
    # drop 60/60 = 1.0 >= 0.8, ~3 degrees from vertical
    assert standing_pose(frontal(l_hip=(85, 200), l_knee=(88, 260))) is True


def test_standing_pose_seated_thigh_horizontal():
    assert standing_pose(frontal(l_hip=(85, 200), l_knee=(145, 210),
                                 r_hip=(115, 200), r_knee=(175, 212))) is False


def test_standing_pose_tilted_thigh_not_standing():
    # drop 1.0 but 45 degrees from vertical
    assert standing_pose(frontal(l_hip=(85, 200), l_knee=(145, 260))) is False


def test_standing_pose_any_side_suffices():
    k = frontal(l_hip=(85, 200), l_knee=(145, 210), r_hip=(115, 200), r_knee=(117, 262))
    assert standing_pose(k) is True


def test_standing_pose_none_cases():
    assert standing_pose(frontal()) is None  # legs hidden under the table
    assert standing_pose(frontal(l_hip=(85, 200), r_knee=(117, 262))) is None  # no full side
    no_scale = kpts(l_ear=(85, 100), l_hip=(85, 200), l_knee=(88, 260))
    assert standing_pose(no_scale) is None


# ---------- face direction ----------

def test_face_direction_left_right():
    assert face_direction(profile(direction=1)) == 1
    assert face_direction(profile(direction=-1)) == -1


def test_face_direction_eye_fallback():
    k = kpts(nose=(110, 100), r_eye=(100, 95), l_sh=(70, 140), r_sh=(130, 140))
    assert face_direction(k) == 1


def test_face_direction_none_cases():
    assert face_direction(frontal()) is None  # facing the camera: dx = 0
    assert face_direction(kpts(l_ear=(85, 100), r_ear=(115, 100), l_sh=(70, 140),
                               r_sh=(130, 140))) is None  # nose hidden (back of head)
    assert face_direction(kpts(nose=(100, 100), l_sh=(70, 140), r_sh=(130, 140))) is None


# ---------- peer flags ----------

def test_peer_empty_and_single():
    assert peer_flags([], []) == []
    assert peer_flags([frontal()], [[(70, 130, 130, 170)]]) == [False]


def test_peer_leaning_over_neighbour_laptop_flags_both():
    a = frontal(100)  # at own laptop
    b = frontal(140)  # head over a's laptop region (x 55..145, y 70..170)
    c = frontal(600)
    boxes = [[(70, 130, 130, 170)], [(320, 130, 380, 170)], [(570, 130, 630, 170)]]
    assert peer_flags([a, b, c], boxes) == [True, True, False]


def test_peer_leaning_helper_without_own_laptop():
    a = frontal(100)
    b = frontal(140)
    assert peer_flags([a, b], [[(70, 130, 130, 170)], []]) == [True, True]


def test_peer_own_laptop_not_flagged():
    # widened regions overlap: a's head is over b's region but also over its own laptop
    a = frontal(128)
    b = frontal(170)
    boxes = [[(70, 130, 130, 170)], [(140, 130, 200, 170)]]
    assert peer_flags([a, b], boxes) == [False, False]


def test_peer_head_far_above_laptop_not_flagged():
    a = frontal(100)
    b = frontal(110)
    b[:, 1] -= 200  # head at y=-100, above the region top (130 - 1.5*40 = 70)
    b[:, 2] = 0.9 * (b[:, 2] > 0)
    assert peer_flags([a, b], [[(70, 130, 130, 170)], []]) == [False, False]


def far_person(x, y, scale):
    # a frontal person whose head is at (x, y) with shoulder width `scale`
    s = scale / 60
    return kpts(nose=(x, y), l_ear=(x - 15 * s, y), r_ear=(x + 15 * s, y),
                l_sh=(x - 30 * s, y + 40 * s), r_sh=(x + 30 * s, y + 40 * s))


def test_peer_mutual_facing_no_longer_flagged():
    a = profile(100, direction=1)
    b = profile(200, direction=-1)  # face each other at close range, no laptops
    assert peer_flags([a, b], [[], []]) == [False, False]


def test_peer_depth_rejects_far_person_above_near_laptop():
    near = frontal(100)  # scale 60, own laptop below
    far_small = far_person(140, 90, 30)  # head projects inside near's region, scale ratio 2
    assert peer_flags([near, far_small], [[(70, 130, 130, 170)], []]) == [False, False]


def test_peer_depth_rejects_different_row():
    near = frontal(100)  # head y 100, scale 60
    other_row = far_person(140, 165, 60)  # head inside near's region but |dy| = 65 > 60
    assert peer_flags([near, other_row], [[(70, 130, 130, 170)], []]) == [False, False]


def test_peer_depth_allows_similar_scale():
    near = frontal(100)
    neighbour = far_person(140, 110, 50)  # ratio 1.2, dy 10 <= 50
    assert peer_flags([near, neighbour], [[(70, 130, 130, 170)], []]) == [True, True]


def test_peer_needs_neighbour_head_and_scale():
    a = frontal(100)
    no_scale = kpts(nose=(140, 100))  # nose only: no scale
    assert peer_flags([a, no_scale], [[(70, 130, 130, 170)], []]) == [False, False]
    assert peer_flags([np.zeros((17, 3)), frontal(140)], [[(70, 130, 130, 170)], []]) == [
        False, False]


# ---------- neighbour sides ----------

def test_neighbour_sides_left_and_right():
    left, mid, right = frontal(0), frontal(100), frontal(200)  # 100 px apart <= 150
    assert neighbour_sides([left, mid, right]) == [{1}, {-1, 1}, {-1}]


def test_neighbour_sides_too_far():
    assert neighbour_sides([frontal(0), frontal(400)]) == [set(), set()]


def test_neighbour_sides_depth_check():
    near = frontal(100)
    far_small = far_person(180, 90, 30)  # close in the image but scale ratio 2
    assert neighbour_sides([near, far_small]) == [set(), set()]
    lower_row = far_person(200, 180, 60)  # dy 80 > 60
    assert neighbour_sides([near, lower_row]) == [set(), set()]


def test_neighbour_sides_missing_head_or_scale():
    no_scale = kpts(nose=(150, 100))
    assert neighbour_sides([frontal(100), no_scale, np.zeros((17, 3))]) == [set(), set(), set()]
    assert neighbour_sides([]) == []
    assert neighbour_sides([frontal(100)]) == [set()]
