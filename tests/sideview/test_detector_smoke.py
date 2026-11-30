import numpy as np
import pytest

from attention.sideview.detect import MODELS_DIR

pytest.importorskip("ultralytics")
if not (MODELS_DIR / "yolo11n-pose.pt").exists() or not (MODELS_DIR / "yolo11n.pt").exists():
    pytest.skip("YOLO weights not downloaded", allow_module_level=True)


def test_blank_frame_has_no_people():
    from attention.sideview.detect import SideViewDetector

    det = SideViewDetector(imgsz=320).detect(np.zeros((240, 320, 3), dtype=np.uint8))
    assert det.persons == [] and det.assignments == {}
