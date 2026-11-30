from pathlib import Path

import numpy as np
import pytest

from attention.features import extract_features

MODEL = Path(__file__).resolve().parent.parent / "models" / "face_landmarker.task"


@pytest.mark.skipif(not MODEL.exists(), reason="models/face_landmarker.task not downloaded")
def test_blank_image_has_no_face():
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision

    options = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.IMAGE,
        output_facial_transformation_matrixes=True,
        output_face_blendshapes=True,
    )
    frame = np.full((480, 640, 3), 128, dtype=np.uint8)
    with vision.FaceLandmarker.create_from_options(options) as landmarker:
        result = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=frame))
    assert extract_features(result, 640, 480) is None
