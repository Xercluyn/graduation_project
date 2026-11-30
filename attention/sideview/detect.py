"""Person keypoints (YOLO11n-pose) + desk objects (YOLO11n) for one frame, CPU.

`associate_objects` is pure (no model) so it can be unit tested.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .features import MIN_CONF, NOSE

# COCO class ids in the standard YOLO detect models.
OBJECT_CLASSES = {63: "laptop", 67: "cell phone", 73: "book"}
MODELS_DIR = Path(__file__).resolve().parents[2] / "models"


@dataclass
class Person:
    box: tuple[float, float, float, float]  # x1, y1, x2, y2
    conf: float
    keypoints: np.ndarray  # (17, 3) x, y, conf
    track_id: int | None = None

    def head_point(self) -> tuple[float, float]:
        if self.keypoints[NOSE, 2] >= MIN_CONF:
            return float(self.keypoints[NOSE, 0]), float(self.keypoints[NOSE, 1])
        x1, y1, x2, y2 = self.box
        return (x1 + x2) / 2, y1 + 0.15 * (y2 - y1)


@dataclass(frozen=True)
class DetectedObject:
    label: str
    box: tuple[float, float, float, float]
    conf: float

    @property
    def center(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.box
        return (x1 + x2) / 2, (y1 + y2) / 2


@dataclass
class FrameDetections:
    persons: list[Person]
    objects: list[DetectedObject]
    assignments: dict[int, list[DetectedObject]] = field(default_factory=dict)  # person idx


def associate_objects(
    persons: list[Person], objects: list[DetectedObject], max_dx_widths: float = 1.5
) -> dict[int, list[DetectedObject]]:
    """Give each object to the nearest person whose head is above it.

    Candidates: object centre lies below the person's head point and within
    `max_dx_widths` person-box widths horizontally. Nearest head (Euclidean) wins.
    """
    out: dict[int, list[DetectedObject]] = {}
    for obj in objects:
        ox, oy = obj.center
        best, best_d = None, float("inf")
        for i, p in enumerate(persons):
            hx, hy = p.head_point()
            width = max(p.box[2] - p.box[0], 1.0)
            if oy <= hy or abs(ox - hx) > max_dx_widths * width:
                continue
            d = float(np.hypot(ox - hx, oy - hy))
            if d < best_d:
                best, best_d = i, d
        if best is not None:
            out.setdefault(best, []).append(obj)
    return out


class SideViewDetector:
    def __init__(
        self,
        pose_weights: str | Path = MODELS_DIR / "yolo11n-pose.pt",
        det_weights: str | Path = MODELS_DIR / "yolo11n.pt",
        imgsz: int = 1280,
        conf: float = 0.25,
        device: str = "cpu",
    ):
        from ultralytics import YOLO  # heavy import, keep it lazy

        self.pose = YOLO(str(pose_weights))
        self.det = YOLO(str(det_weights))
        self.imgsz, self.conf, self.device = imgsz, conf, device

    def _persons(self, result) -> list[Person]:
        persons = []
        boxes = result.boxes
        if boxes is None or len(boxes) == 0:
            return persons
        kpts = result.keypoints.data.cpu().numpy()
        ids = boxes.id.int().tolist() if boxes.id is not None else [None] * len(boxes)
        for box, conf, kp, tid in zip(
            boxes.xyxy.cpu().numpy(), boxes.conf.cpu().numpy(), kpts, ids
        ):
            persons.append(Person(tuple(map(float, box)), float(conf), kp, tid))
        return persons

    def _objects(self, frame) -> list[DetectedObject]:
        result = self.det.predict(
            frame, imgsz=self.imgsz, conf=self.conf, device=self.device,
            classes=list(OBJECT_CLASSES), verbose=False,
        )[0]
        return [
            DetectedObject(OBJECT_CLASSES[int(c)], tuple(map(float, b)), float(s))
            for b, c, s in zip(
                result.boxes.xyxy.cpu().numpy(),
                result.boxes.cls.cpu().numpy(),
                result.boxes.conf.cpu().numpy(),
            )
        ]

    def detect(self, frame, track: bool = False) -> FrameDetections:
        """Run both models. With track=True, persons get ByteTrack ids (call per video frame)."""
        kwargs = dict(imgsz=self.imgsz, conf=self.conf, device=self.device, verbose=False)
        if track:
            result = self.pose.track(frame, persist=True, tracker="bytetrack.yaml", **kwargs)[0]
        else:
            result = self.pose.predict(frame, **kwargs)[0]
        persons = self._persons(result)
        objects = self._objects(frame)
        return FrameDetections(persons, objects, associate_objects(persons, objects))
