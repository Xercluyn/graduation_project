import subprocess
import sys

import numpy as np

from attention.classlevel.cache import cache_path, frame_to_dict, load_detections, save_cache
from attention.sideview.detect import DetectedObject, Person


def _person(x=100.0):
    k = np.zeros((17, 3))
    k[:, 0] = np.arange(17) + x
    k[:, 1] = np.arange(17) * 2.0
    k[:, 2] = 0.9
    return Person((x, 10.0, x + 50.0, 200.0), 0.87, k)


def test_cache_path():
    assert cache_path("runs/session_x.mp4").name == "session_x.detections.json.gz"


def test_round_trip(tmp_path):
    persons = [_person(100), _person(400)]
    laptop = DetectedObject("laptop", (90.0, 150.0, 160.0, 210.0), 0.66)
    frames = [frame_to_dict(0.5, 7, persons, {1: [laptop]}), frame_to_dict(1.0, 15, [], {})]
    path = tmp_path / "s.detections.json.gz"
    save_cache(path, {"video": "s.mp4", "frame_size": [2560, 1440], "fps": 2.0, "imgsz": 1280}, frames)

    cache = load_detections(path)
    assert cache.frame_size == (2560, 1440) and cache.video == "s.mp4"
    assert [f.t for f in cache.frames] == [0.5, 1.0] and cache.frames[0].index == 7
    f0 = cache.frames[0]
    assert len(f0.persons) == 2 and f0.objects[0] == []
    assert f0.objects[1][0].label == "laptop" and f0.objects[1][0].box == laptop.box
    np.testing.assert_allclose(f0.persons[1].keypoints, persons[1].keypoints, atol=0.05)
    assert f0.persons[1].keypoints.shape == (17, 3)
    assert cache.frames[1].persons == []


def test_loading_needs_no_ultralytics():
    code = ("import sys, attention.classlevel.cache, attention.classlevel.tune; "
            "sys.exit(int('ultralytics' in sys.modules))")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
