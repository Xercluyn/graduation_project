import numpy as np
import pytest

from attention.classifier import State
from attention.classlevel.label import ClassThresholds, label_person
from attention.sideview.features import L_EAR, L_EYE, L_SHOULDER, NOSE, R_EAR, R_EYE, R_SHOULDER


def kpts(**points):
    """Build a (17, 3) keypoint array; points given as name=(x, y[, conf])."""
    idx = {"nose": NOSE, "l_eye": L_EYE, "r_eye": R_EYE, "l_ear": L_EAR, "r_ear": R_EAR,
           "l_sh": L_SHOULDER, "r_sh": R_SHOULDER}
    a = np.zeros((17, 3))
    for name, p in points.items():
        a[idx[name]] = (p[0], p[1], p[2] if len(p) > 2 else 0.9)
    return a


def facing(shoulder_y=140):
    # nose centred between both ears, both eyes visible: yaw 0, pitch 0, head_size 20
    return kpts(nose=(100, 100), l_eye=(93, 95), r_eye=(107, 95),
                l_ear=(80, 100), r_ear=(120, 100, 0.8),
                l_sh=(70, shoulder_y), r_sh=(130, shoulder_y))


def profile():
    # one ear and one eye, nose far to the side: yaw ~1
    return kpts(nose=(120, 100), l_eye=(115, 95), l_ear=(100, 100), l_sh=(100, 140))


def head_down():
    # nose well below the ear: pitch ~63 deg
    return kpts(nose=(110, 120), l_eye=(107, 112), l_ear=(100, 100))


def test_facing_front_is_attentive():
    assert label_person(facing()) == State.ATTENTIVE


def test_profile_is_unknown():
    assert label_person(profile()) == State.UNKNOWN


def test_facing_but_one_eye_hidden_is_unknown():
    k = facing()
    k[R_EYE, 2] = 0.1
    assert label_person(k) == State.UNKNOWN


def test_yaw_above_tolerance_is_unknown():
    k = facing()
    k[NOSE, 0] = 113  # yaw = 13 / head size (33, to the left ear) ~ 0.39
    assert label_person(k) == State.UNKNOWN
    assert label_person(k, thresholds=ClassThresholds(facing_yaw=0.6)) == State.ATTENTIVE


def test_phone_does_not_change_facing_front():
    assert label_person(facing(), ["cell phone"]) == State.ATTENTIVE


def test_phone_with_unusable_head_is_unknown():
    assert label_person(np.zeros((17, 3)), ["cell phone", "laptop"]) == State.UNKNOWN


def test_head_down_with_phone_is_unknown():
    assert label_person(head_down(), ["cell phone"]) == State.UNKNOWN


def test_never_distracted():
    for objs in ([], ["cell phone"], ["laptop"], ["cell phone", "laptop"]):
        for k in (facing(), head_down(), np.zeros((17, 3))):
            assert label_person(k, objs) != State.DISTRACTED


def test_unusable_head_is_unknown():
    assert label_person(kpts(nose=(100, 100))) == State.UNKNOWN
    assert label_person(np.zeros((17, 3))) == State.UNKNOWN


def test_head_down_by_pitch():
    assert label_person(head_down()) == State.HEAD_DOWN


def test_head_down_with_laptop_is_unknown():
    assert label_person(head_down(), ["laptop"]) == State.UNKNOWN


def test_head_down_by_low_head_height():
    k = facing(shoulder_y=110)  # nose only 0.5 head sizes above shoulders
    assert label_person(k) == State.HEAD_DOWN
    assert label_person(k, ["laptop"]) == State.UNKNOWN


def test_laptop_alone_does_not_change_facing():
    assert label_person(facing(), ["laptop", "book"]) == State.ATTENTIVE


def test_thresholds_roundtrip(tmp_path):
    t = ClassThresholds(facing_yaw=0.5, head_down_pitch=30.0, head_down_height=1.0)
    path = tmp_path / "th.json"
    t.save(path)
    assert ClassThresholds.load(path) == t


def test_thresholds_load_subset(tmp_path):
    path = tmp_path / "th.json"
    path.write_text('{"facing_yaw": 0.2}')
    assert ClassThresholds.load(path) == ClassThresholds(facing_yaw=0.2)


def test_thresholds_load_rejects_unknown(tmp_path):
    path = tmp_path / "th.json"
    path.write_text('{"nope": 1}')
    with pytest.raises(ValueError):
        ClassThresholds.load(path)
