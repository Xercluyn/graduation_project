import math
from types import SimpleNamespace

import numpy as np
import pytest

from attention.features import LEFT_EYE, RIGHT_EYE, euler_from_matrix, eye_aspect_ratio, extract_features


def rx(deg):
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def ry(deg):
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rz(deg):
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def test_identity_is_zero():
    assert euler_from_matrix(np.eye(3)) == pytest.approx((0, 0, 0), abs=1e-9)


@pytest.mark.parametrize(
    "matrix, expected",
    [(rx(20), (0, 20, 0)), (ry(-30), (-30, 0, 0)), (rz(15), (0, 0, 15))],
)
def test_single_axis(matrix, expected):
    assert euler_from_matrix(matrix) == pytest.approx(expected, abs=1e-6)


def test_composite_zyx():
    m = rz(10) @ ry(25) @ rx(-15)
    assert euler_from_matrix(m) == pytest.approx((25, -15, 10), abs=1e-6)


def test_scaled_4x4_with_translation():
    m = np.eye(4)
    m[:3, :3] = (ry(12) @ rx(8)) * 3.5
    m[:3, 3] = [1, 2, -40]
    assert euler_from_matrix(m) == pytest.approx((12, 8, 0), abs=1e-6)


def eye_points(opening):
    # p1..p6: corners at x=0/10, lids at x=3/7
    return np.array([[0, 0], [3, -opening], [7, -opening], [10, 0], [7, opening], [3, opening]])


def test_ear_open_vs_closed():
    assert eye_aspect_ratio(eye_points(1.5)) == pytest.approx(0.3)
    assert eye_aspect_ratio(eye_points(0.0)) == 0.0
    assert eye_aspect_ratio(eye_points(1.5)) > eye_aspect_ratio(eye_points(0.5))


def test_ear_zero_width():
    assert eye_aspect_ratio(np.zeros((6, 2))) == 0.0


def fake_result(matrix=np.eye(4), with_face=True, with_matrix=True, blink=None):
    lms = [SimpleNamespace(x=0.5, y=0.5) for _ in range(478)]
    w, h = 100.0, 100.0
    # place both eyes with a known EAR of 0.3 (normalised coords, 100x100 image)
    for idx in (LEFT_EYE, RIGHT_EYE):
        for i, (px, py) in zip(idx, eye_points(1.5)):
            lms[i] = SimpleNamespace(x=(40 + px) / w, y=(40 + py) / h)
    lms[0] = SimpleNamespace(x=0.1, y=0.2)
    lms[1] = SimpleNamespace(x=0.9, y=0.8)
    return SimpleNamespace(
        face_landmarks=[lms] if with_face else [],
        facial_transformation_matrixes=[matrix] if with_matrix else [],
        face_blendshapes=[] if blink is None else [[
            SimpleNamespace(category_name="eyeBlinkLeft", score=blink[0]),
            SimpleNamespace(category_name="eyeBlinkRight", score=blink[1]),
            SimpleNamespace(category_name="jawOpen", score=0.9),
        ]],
    )


def test_extract_features():
    m = np.eye(4)
    m[:3, :3] = ry(20)
    f = extract_features(fake_result(m), 100, 100)
    assert f is not None
    assert f.yaw == pytest.approx(20, abs=1e-6)
    assert f.pitch == pytest.approx(0, abs=1e-6)
    assert f.ear == pytest.approx(0.3)
    assert f.bbox == (10, 20, 90, 80)


@pytest.mark.parametrize("kwargs", [{"with_face": False}, {"with_matrix": False}])
def test_extract_features_none(kwargs):
    assert extract_features(fake_result(**kwargs), 100, 100) is None


def test_extract_features_blendshapes():
    f = extract_features(fake_result(blink=(0.8, 0.6)), 100, 100)
    assert f.eye_closed == pytest.approx(0.7)


def test_extract_features_without_blendshapes():
    assert extract_features(fake_result(), 100, 100).eye_closed is None
    no_attr = fake_result()
    del no_attr.face_blendshapes
    assert extract_features(no_attr, 100, 100).eye_closed is None
