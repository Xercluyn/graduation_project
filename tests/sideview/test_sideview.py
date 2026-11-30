import numpy as np
import pytest

from attention.classifier import ATTENTIVE_STATES, State
from attention.sideview.classify import (
    CalibrationCollector,
    SideCalibration,
    SideThresholds,
    classify_side,
)
from attention.sideview.detect import DetectedObject, Person, associate_objects
from attention.sideview.features import (
    L_EAR,
    L_EYE,
    L_SHOULDER,
    NOSE,
    R_EAR,
    R_EYE,
    R_SHOULDER,
    SideFeatures,
    extract_side_features,
    has_usable_head,
    head_reference,
    pitch_angle,
)


def kpts(**points):
    """Build a (17, 3) keypoint array; points given as name=(x, y[, conf])."""
    idx = {"nose": NOSE, "l_eye": L_EYE, "r_eye": R_EYE, "l_ear": L_EAR, "r_ear": R_EAR,
           "l_sh": L_SHOULDER, "r_sh": R_SHOULDER}
    a = np.zeros((17, 3))
    for name, p in points.items():
        a[idx[name]] = (p[0], p[1], p[2] if len(p) > 2 else 0.9)
    return a


# ---------- features ----------

def test_pitch_angle_level_and_down():
    assert pitch_angle(np.array([110, 100]), np.array([100, 100])) == pytest.approx(0)
    assert pitch_angle(np.array([110, 110]), np.array([100, 100])) == pytest.approx(45)
    # facing the other way gives the same pitch (uses |dx|)
    assert pitch_angle(np.array([90, 110]), np.array([100, 100])) == pytest.approx(45)
    assert pitch_angle(np.array([110, 90]), np.array([100, 100])) == pytest.approx(-45)


def test_profile_features():
    k = kpts(nose=(120, 100), l_ear=(100, 100), l_sh=(100, 160))
    f = extract_side_features(k)
    assert f.reference == "left_ear"
    assert f.pitch == pytest.approx(0)
    assert f.yaw == pytest.approx(1.0)  # full profile facing +x
    assert f.head_size == pytest.approx(20)
    assert f.head_height == pytest.approx(3.0)  # 60 px above shoulders / 20 px head


def test_head_down_lowers_pitch_and_height():
    up = extract_side_features(kpts(nose=(120, 100), l_ear=(100, 100), l_sh=(100, 160)))
    down = extract_side_features(kpts(nose=(110, 137), l_ear=(100, 120), l_sh=(100, 160)))
    assert down.pitch > up.pitch + 30
    assert down.head_height < up.head_height


def test_frontal_yaw_near_zero_and_sign():
    front = extract_side_features(kpts(nose=(100, 100), l_ear=(80, 95), r_ear=(120, 95)))
    assert front.yaw == pytest.approx(0)
    left = extract_side_features(kpts(nose=(80, 100), r_ear=(100, 100)))
    assert left.yaw == pytest.approx(-1.0)


def test_reference_prefers_most_confident_ear_then_eye():
    assert head_reference(kpts(nose=(0, 0), l_ear=(1, 0, 0.6), r_ear=(2, 0, 0.8))) == R_EAR
    assert head_reference(kpts(nose=(0, 0), l_eye=(1, 0, 0.7))) == L_EYE
    assert head_reference(kpts(nose=(0, 0), l_ear=(1, 0, 0.2))) is None


def test_missing_head_returns_none():
    assert extract_side_features(kpts(l_ear=(100, 100))) is None  # no nose
    assert extract_side_features(kpts(nose=(100, 100))) is None  # nothing to compare with
    assert extract_side_features(kpts(nose=(100, 100), l_ear=(100, 100))) is None  # zero size
    assert extract_side_features(kpts(nose=(100, 100, 0.3), l_ear=(80, 100))) is None


def test_head_height_none_without_shoulders():
    f = extract_side_features(kpts(nose=(120, 100), l_ear=(100, 100)))
    assert f.head_height is None


def test_has_usable_head():
    assert has_usable_head(kpts(nose=(0, 0), r_eye=(1, 1)))
    assert not has_usable_head(kpts(nose=(0, 0)))
    assert not has_usable_head(kpts(l_ear=(0, 0), r_ear=(1, 1)))


# ---------- classifier ----------

CAL = SideCalibration(front_pitch=0.0, down_pitch=40.0, front_yaw=1.0)


def feat(pitch, yaw=1.0):
    return SideFeatures(pitch=pitch, yaw=yaw, head_height=None, reference="left_ear",
                        head_size=20, confidences={})


@pytest.mark.parametrize(
    "pitch,yaw,objects,expected",
    [
        (2, 1.0, (), State.ATTENTIVE),
        (2, 0.2, (), State.DISTRACTED),  # turned toward the camera / neighbour
        (-25, 1.0, (), State.DISTRACTED),  # looking up
        (30, 1.0, (), State.HEAD_DOWN),
        (30, 1.0, ("laptop",), State.UNKNOWN),
        (30, 1.0, ("cell phone",), State.DISTRACTED),
        (30, 1.0, ("laptop", "cell phone"), State.DISTRACTED),
        (2, 1.0, ("laptop",), State.ATTENTIVE),  # laptop only matters when head is down
        (30, 1.0, ("book",), State.HEAD_DOWN),
    ],
)
def test_classify_side_rules(pitch, yaw, objects, expected):
    assert classify_side(feat(pitch, yaw), CAL, objects) == expected


def test_classify_absent_and_unknown():
    assert classify_side(None, CAL, person_present=False) == State.ABSENT
    assert classify_side(None, CAL) == State.UNKNOWN
    assert classify_side(feat(0), None) == State.UNKNOWN


def test_thresholds_are_respected():
    th = SideThresholds(head_down_fraction=0.9)
    assert classify_side(feat(30), CAL, thresholds=th) == State.ATTENTIVE


def test_unknown_is_not_attentive():
    assert State.UNKNOWN not in ATTENTIVE_STATES


def test_calibration_from_samples_and_errors():
    cal = SideCalibration.from_samples([feat(0), feat(2), feat(4)], [feat(30), feat(40)])
    assert cal.front_pitch == 2 and cal.down_pitch == 35 and cal.front_yaw == 1.0
    with pytest.raises(ValueError):
        SideCalibration.from_samples([], [feat(30)])
    with pytest.raises(ValueError):
        SideCalibration.from_samples([feat(0)], [feat(3)])


def test_calibration_collector_per_track():
    c = CalibrationCollector()
    for p in (0, 1, 2):
        c.add("front", 1, feat(p))
        c.add("front", 2, feat(p))
    c.add("down", 1, feat(35))
    c.add("down", 1, None)  # ignored
    c.add("down", 2, feat(3))  # too small a change -> error
    cals, errors = c.build()
    assert set(cals) == {1} and cals[1].down_pitch == 35
    assert set(errors) == {2}


# ---------- association ----------

def person(box, nose=None):
    k = np.zeros((17, 3))
    if nose:
        k[NOSE] = (*nose, 0.9)
    return Person(box, 0.9, k)


def test_objects_go_to_nearest_head_above():
    a = person((0, 0, 100, 300), nose=(50, 40))
    b = person((300, 0, 400, 300), nose=(350, 40))
    laptop = DetectedObject("laptop", (40, 150, 120, 200), 0.8)
    phone = DetectedObject("cell phone", (330, 120, 360, 140), 0.8)
    above = DetectedObject("book", (40, 0, 60, 20), 0.8)  # above heads -> unassigned
    out = associate_objects([a, b], [laptop, phone, above])
    assert out == {0: [laptop], 1: [phone]}


def test_object_too_far_sideways_unassigned():
    a = person((0, 0, 100, 300), nose=(50, 40))
    far = DetectedObject("laptop", (900, 150, 1000, 200), 0.8)
    assert associate_objects([a], [far]) == {}


def test_head_point_falls_back_to_box():
    p = person((0, 0, 100, 200))
    assert p.head_point() == (50, 30)
