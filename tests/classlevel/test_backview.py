import numpy as np
import pytest

from attention.classifier import State
from attention.classlevel.label import ClassThresholds, ear_rise, label_person
from attention.sideview.features import L_EAR, L_EYE, L_SHOULDER, NOSE, R_EAR, R_EYE, R_SHOULDER

BACK = ClassThresholds(view="back")


def kpts(**points):
    idx = {"nose": NOSE, "l_eye": L_EYE, "r_eye": R_EYE, "l_ear": L_EAR, "r_ear": R_EAR,
           "l_sh": L_SHOULDER, "r_sh": R_SHOULDER}
    a = np.zeros((17, 3))
    for name, p in points.items():
        a[idx[name]] = (p[0], p[1], p[2] if len(p) > 2 else 0.9)
    return a


def back_of_head(ear_y=100):
    # ears visible, no face; shoulders 60 px wide at y=140 -> ear rise 40/60 = 0.67
    return kpts(l_ear=(85, ear_y), r_ear=(115, ear_y), l_sh=(70, 140), r_sh=(130, 140))


def test_back_of_head_is_attentive():
    assert label_person(back_of_head(), thresholds=BACK) == State.ATTENTIVE


def test_one_ear_is_enough():
    k = back_of_head()
    k[R_EAR, 2] = 0.1
    assert label_person(k, thresholds=BACK) == State.ATTENTIVE


def test_face_toward_back_camera_is_unknown():
    k = back_of_head()
    k[NOSE] = (100, 105, 0.9)
    k[L_EYE] = (93, 98, 0.9)
    k[R_EYE] = (107, 98, 0.9)
    assert label_person(k, thresholds=BACK) == State.UNKNOWN


def test_profile_from_back_is_unknown():
    k = kpts(nose=(125, 105), l_eye=(118, 98), l_ear=(100, 100), l_sh=(70, 140), r_sh=(130, 140))
    assert label_person(k, thresholds=BACK) == State.UNKNOWN


def test_missing_shoulder_is_unknown():
    k = back_of_head()
    k[R_SHOULDER, 2] = 0.1
    assert label_person(k, thresholds=BACK) == State.UNKNOWN


def test_no_ear_no_nose_is_unknown():
    k = kpts(l_sh=(70, 140), r_sh=(130, 140))
    assert label_person(k, thresholds=BACK) == State.UNKNOWN


def test_head_down_by_ear_height():
    k = back_of_head(ear_y=130)  # rise 10/60 = 0.17 <= 0.2
    assert label_person(k, thresholds=BACK) == State.HEAD_DOWN


@pytest.mark.parametrize("device", ["laptop", "cell phone"])
def test_head_down_with_device_is_unknown(device):
    assert label_person(back_of_head(ear_y=130), [device], BACK) == State.UNKNOWN


def test_head_down_threshold_is_tunable():
    k = back_of_head(ear_y=130)
    assert label_person(k, thresholds=ClassThresholds(view="back", back_head_down_ear=0.1)) == State.ATTENTIVE


def test_no_ear_falls_back_to_nose_pitch():
    # nose + eye, no ear: pitch from eye to nose ~63 deg -> head down
    k = kpts(nose=(110, 120), l_eye=(100, 100), l_sh=(70, 140), r_sh=(130, 140))
    assert label_person(k, thresholds=BACK) == State.HEAD_DOWN
    level = kpts(nose=(110, 100), l_eye=(100, 100), l_sh=(70, 140), r_sh=(130, 140))
    assert label_person(level, thresholds=BACK) == State.UNKNOWN


def test_never_distracted_in_back_view():
    for objs in ([], ["cell phone"], ["laptop"]):
        for k in (back_of_head(), back_of_head(ear_y=130), np.zeros((17, 3))):
            assert label_person(k, objs, BACK) != State.DISTRACTED


def test_view_validation():
    with pytest.raises(ValueError):
        ClassThresholds(view="side")


def test_thresholds_roundtrip_with_view(tmp_path):
    t = ClassThresholds(view="back", back_head_down_ear=0.3, facing_yaw=0.4)
    p = tmp_path / "t.json"
    t.save(p)
    loaded = ClassThresholds.load(p)
    assert loaded == t and loaded.view == "back"


def test_front_view_unchanged_by_default():
    # back-of-head pose is not attentive for a front camera
    assert ClassThresholds().view == "front"
    assert label_person(back_of_head()) == State.UNKNOWN


def test_nose_pitch_counts_even_with_an_ear_visible():
    # profile, ear high above the shoulders (rise 0.67), nose 60 deg below the ear -> writing pose
    k = kpts(nose=(110, 117), l_ear=(100, 100), l_sh=(70, 140), r_sh=(130, 140))
    assert label_person(k, thresholds=BACK) == State.HEAD_DOWN
    assert label_person(k, ["laptop"], BACK) == State.UNKNOWN
    assert label_person(k, ["laptop", "book"], BACK) == State.HEAD_DOWN
    assert label_person(k, thresholds=ClassThresholds(view="back", head_down_pitch=70)) == State.UNKNOWN


def test_hidden_nose_gives_no_pitch():
    k = back_of_head()
    k[NOSE] = (100, 135, 0.4)  # steep, but below the confidence limit
    assert label_person(k, thresholds=BACK) == State.ATTENTIVE


def test_ear_rise_uses_the_full_shoulder_distance():
    # edge-on shoulders: 6 px apart horizontally, 80 px vertically; mid-shoulder y = 140
    k = kpts(l_ear=(100, 132), l_sh=(97, 100), r_sh=(103, 180))
    assert ear_rise(k) == pytest.approx(8 / np.hypot(6, 80))  # 0.10, not 8 / 6 = 1.33
    assert label_person(k, thresholds=BACK) == State.HEAD_DOWN
