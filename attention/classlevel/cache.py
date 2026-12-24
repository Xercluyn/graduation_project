"""Cache the detector output of a self-test recording, so thresholds can be tuned without re-running YOLO.

    python -m attention.classlevel.cache runs/session_X.mp4 [--fps 2] [--imgsz 1280]

OPT-IN, for your OWN self-test recordings only -- never for class footage. The cache holds
per-frame body keypoints, which are personal data: it is written next to the video in runs/
(gitignored, kept local) as `runs/session_X.detections.json.gz` and must not be shared.

Per sampled frame (same timing as `classlevel.run`: the sidecar's real capture times and
`sample_due`): t, frame index, and per detected person its box, confidence, 17x3 keypoints and
the desk objects assigned to it (label, box, confidence). `load_detections` needs no ultralytics.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..sideview.detect import DetectedObject, Person

FORMAT_VERSION = 1


@dataclass
class CachedFrame:
    t: float
    index: int
    persons: list[Person]
    objects: list[list[DetectedObject]]  # per person: assigned objects


@dataclass
class DetectionCache:
    video: str
    frame_size: tuple[int, int]  # (w, h)
    fps: float
    imgsz: int
    frames: list[CachedFrame]


def cache_path(video: str | Path) -> Path:
    """runs/session_x.mp4 -> runs/session_x.detections.json.gz"""
    return Path(video).with_suffix(".detections.json.gz")


def _r(values, nd: int) -> list[float]:
    return [round(float(v), nd) for v in values]


def frame_to_dict(t: float, index: int, persons, assignments) -> dict:
    return {
        "t": round(float(t), 4),
        "i": int(index),
        "persons": [{
            "box": _r(p.box, 1),
            "conf": round(float(p.conf), 3),
            "kpts": [[round(float(x), 1), round(float(y), 1), round(float(c), 3)]
                     for x, y, c in np.asarray(p.keypoints, dtype=float)],
            "objects": [{"label": o.label, "box": _r(o.box, 1), "conf": round(float(o.conf), 3)}
                        for o in assignments.get(pi, [])],
        } for pi, p in enumerate(persons)],
    }


def save_cache(path: Path, meta: dict, frames: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"format_version": FORMAT_VERSION, **meta, "frames": frames}
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(data, fh, separators=(",", ":"))


def load_detections(path: str | Path) -> DetectionCache:
    with gzip.open(Path(path), "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    frames = []
    for f in data["frames"]:
        persons, objects = [], []
        for p in f["persons"]:
            persons.append(Person(tuple(p["box"]), float(p["conf"]),
                                  np.asarray(p["kpts"], dtype=float).reshape(17, 3)))
            objects.append([DetectedObject(o["label"], tuple(o["box"]), float(o["conf"]))
                            for o in p["objects"]])
        frames.append(CachedFrame(float(f["t"]), int(f["i"]), persons, objects))
    return DetectionCache(data["video"], tuple(data["frame_size"]), float(data["fps"]),
                          int(data["imgsz"]), frames)


def build_cache(video: Path, fps: float = 2.0, imgsz: int = 1280,
                max_seconds: float | None = None) -> tuple[dict, list[dict]]:
    from ..live import FrameSource
    from ..sideview.detect import SideViewDetector  # heavy import
    from .run import load_sidecar, sample_due

    detector = SideViewDetector(imgsz=imgsz)
    src = FrameSource(str(video), record=load_sidecar(str(video)))
    frames: list[dict] = []
    size = None
    next_t = None
    try:
        while True:
            index = src.index
            item = src.read()
            if item is None:
                break
            frame, t, _ = item
            if max_seconds is not None and t > max_seconds:
                break
            due, next_t = sample_due(t, next_t, fps)
            if not due:
                continue
            size = (int(frame.shape[1]), int(frame.shape[0]))
            det = detector.detect(frame, track=False)
            frames.append(frame_to_dict(t, index, det.persons, det.assignments))
            if len(frames) % 50 == 0:
                print(f"  {len(frames)} frames, t={t:.0f}s", flush=True)
    finally:
        src.release()
    meta = {"video": video.name, "frame_size": list(size or (0, 0)), "fps": fps, "imgsz": imgsz}
    return meta, frames


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("video", type=Path)
    p.add_argument("--fps", type=float, default=2.0, help="frames processed per second (as classlevel.run)")
    p.add_argument("--imgsz", type=int, default=1280)
    p.add_argument("--max-seconds", type=float, help="stop after this many seconds (smoke test)")
    p.add_argument("--out", type=Path, help="default <video>.detections.json.gz")
    args = p.parse_args(argv)
    if not args.video.exists():
        raise SystemExit(f"Video not found: {args.video}")
    meta, frames = build_cache(args.video, args.fps, args.imgsz, args.max_seconds)
    out = args.out or cache_path(args.video)
    save_cache(out, meta, frames)
    print(f"{len(frames)} frames -> {out} (keypoints = personal data: keep in runs/, never share)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
