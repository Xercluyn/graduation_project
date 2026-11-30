import pytest

from attention.classifier import Calibration, RuleClassifier, State
from attention.features import FaceFeatures


def ff(yaw=0.0, pitch=0.0, ear=0.3, eye_closed=None):
    return FaceFeatures(yaw, pitch, 0.0, ear, (0, 0, 1, 1), eye_closed)


def calib(down_pitch=30.0):
    return Calibration(front_yaw=0.0, front_pitch=0.0, down_pitch=down_pitch, open_ear=0.3)


def test_from_samples_medians():
    c = Calibration.from_samples(
        [ff(1, 2, 0.3), ff(3, 4, 0.28), ff(100, 6, 0.32)], [ff(0, 30), ff(0, 40), ff(0, 35)]
    )
    assert c == Calibration(front_yaw=3, front_pitch=4, down_pitch=35, open_ear=0.3)


@pytest.mark.parametrize("front, down", [([], [ff()]), ([ff()], [])])
def test_from_samples_empty(front, down):
    with pytest.raises(ValueError):
        Calibration.from_samples(front, down)


def test_from_samples_small_down_range():
    with pytest.raises(ValueError):
        Calibration.from_samples([ff(pitch=0)], [ff(pitch=3)])


def test_save_load_roundtrip(tmp_path):
    path = tmp_path / "sub" / "calib.json"
    c = calib(-25.0)
    c.save(path)
    assert Calibration.load(path) == c


def test_attentive():
    assert RuleClassifier(calib()).update(0, ff(yaw=10, pitch=5)) == State.ATTENTIVE


def test_distracted_by_yaw():
    assert RuleClassifier(calib()).update(0, ff(yaw=50)) == State.DISTRACTED
    assert RuleClassifier(calib()).update(0, ff(yaw=-50)) == State.DISTRACTED


@pytest.mark.parametrize("down_pitch, up_pitch", [(30.0, -25.0), (-30.0, 25.0)])
def test_distracted_looking_up(down_pitch, up_pitch):
    assert RuleClassifier(calib(down_pitch)).update(0, ff(pitch=up_pitch)) == State.DISTRACTED


@pytest.mark.parametrize("down_pitch", [30.0, -30.0])
def test_head_down_both_sign_conventions(down_pitch):
    clf = RuleClassifier(calib(down_pitch))
    assert clf.update(0, ff(pitch=down_pitch * 0.8)) == State.HEAD_DOWN
    assert clf.update(1, ff(pitch=down_pitch * 0.2)) == State.ATTENTIVE


def test_head_down_ignores_closed_eyes():
    assert RuleClassifier(calib()).update(0, ff(pitch=28, ear=0.05)) == State.HEAD_DOWN


def test_eyes_closed_only_after_duration():
    clf = RuleClassifier(calib())
    assert clf.update(0.0, ff(ear=0.1)) == State.ATTENTIVE
    assert clf.update(1.9, ff(ear=0.1)) == State.ATTENTIVE
    assert clf.update(2.0, ff(ear=0.1)) == State.EYES_CLOSED
    assert clf.update(3.0, ff(ear=0.1)) == State.EYES_CLOSED


def test_blink_does_not_trigger():
    clf = RuleClassifier(calib())
    states = [
        clf.update(0.0, ff(ear=0.1)),
        clf.update(0.2, ff(ear=0.3)),  # eyes open again -> timer resets
        clf.update(1.5, ff(ear=0.1)),
        clf.update(3.0, ff(ear=0.1)),  # only 1.5 s since re-closing
    ]
    assert State.EYES_CLOSED not in states


def test_absent_resets_closed_timer():
    clf = RuleClassifier(calib())
    clf.update(0.0, ff(ear=0.1))
    assert clf.update(1.0, None) == State.ABSENT
    assert clf.update(2.5, ff(ear=0.1)) == State.ATTENTIVE
    assert clf.update(4.5, ff(ear=0.1)) == State.EYES_CLOSED


def test_eyes_closed_from_blendshape_score():
    clf = RuleClassifier(calib())
    # EAR looks wide open, but the blendshape says closed -> blendshape wins
    assert clf.update(0.0, ff(ear=0.4, eye_closed=0.9)) == State.ATTENTIVE
    assert clf.update(2.0, ff(ear=0.4, eye_closed=0.9)) == State.EYES_CLOSED


def test_blendshape_open_overrides_low_ear():
    clf = RuleClassifier(calib())
    assert clf.update(0.0, ff(ear=0.05, eye_closed=0.1)) == State.ATTENTIVE
    assert clf.update(3.0, ff(ear=0.05, eye_closed=0.1)) == State.ATTENTIVE


def test_blendshape_blink_resets_timer():
    clf = RuleClassifier(calib())
    clf.update(0.0, ff(eye_closed=0.9))
    clf.update(0.3, ff(eye_closed=0.2))
    assert clf.update(2.0, ff(eye_closed=0.9)) == State.ATTENTIVE


def test_ear_fallback_when_no_blendshapes():
    clf = RuleClassifier(calib())
    clf.update(0.0, ff(ear=0.1, eye_closed=None))
    assert clf.update(2.0, ff(ear=0.1, eye_closed=None)) == State.EYES_CLOSED


# --- eyes-closed precedence over mild head-down (blendshape path) -----------------------


def test_eyes_closed_beats_mild_head_down():
    clf = RuleClassifier(calib())  # head_down at progress >= 0.5 (15 deg), override < 0.75 (22.5)
    assert clf.update(0.0, ff(pitch=20, eye_closed=0.9)) == State.HEAD_DOWN  # not closed long yet
    assert clf.update(2.0, ff(pitch=20, eye_closed=0.9)) == State.EYES_CLOSED


def test_very_far_down_stays_head_down_even_with_closed_eyes():
    clf = RuleClassifier(calib())
    clf.update(0.0, ff(pitch=28, eye_closed=0.9))
    assert clf.update(3.0, ff(pitch=28, eye_closed=0.9)) == State.HEAD_DOWN


def test_head_down_open_eyes_is_head_down():
    clf = RuleClassifier(calib())
    clf.update(0.0, ff(pitch=20, eye_closed=0.2))
    assert clf.update(3.0, ff(pitch=20, eye_closed=0.2)) == State.HEAD_DOWN


def test_closed_timer_keeps_running_through_mild_head_down():
    clf = RuleClassifier(calib())
    clf.update(0.0, ff(pitch=5, eye_closed=0.9))  # closed, facing screen
    clf.update(1.0, ff(pitch=20, eye_closed=0.9))  # head drops while still closed
    assert clf.update(2.0, ff(pitch=20, eye_closed=0.9)) == State.EYES_CLOSED


def test_override_factor_configurable():
    from attention.classifier import Thresholds
    clf = RuleClassifier(calib(), Thresholds(eyes_closed_override_factor=1.0))
    clf.update(0.0, ff(pitch=20, eye_closed=0.9))
    assert clf.update(3.0, ff(pitch=20, eye_closed=0.9)) == State.HEAD_DOWN


def test_thresholds_save_load_roundtrip(tmp_path):
    from attention.classifier import Thresholds
    th = Thresholds(yaw_tolerance=20, head_down_fraction=0.8)
    path = tmp_path / "t" / "thresholds.json"
    th.save(path)
    assert Thresholds.load(path) == th


def test_sidecar_calibration_path():
    from pathlib import Path
    from attention.classifier import sidecar_calibration_path
    assert sidecar_calibration_path(Path("runs/session_1.csv")) == Path("runs/session_1.calibration.json")
