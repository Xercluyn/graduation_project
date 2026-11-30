"""Visual check of the side-view detector on an image or video.

    python -m attention.sideview.demo <image_or_video> [--out path] [--imgsz 1280]

Draws person boxes (with track id for video), head/shoulder keypoints, desk objects,
and the raw head features per person. Prints coverage stats and CPU timing.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import numpy as np

from .detect import FrameDetections, SideViewDetector
from .features import MIN_CONF, extract_side_features, has_usable_head

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
HEAD_KPTS = range(7)  # nose, eyes, ears, shoulders
OBJ_COLORS = {"laptop": (255, 160, 0), "cell phone": (0, 0, 255), "book": (200, 0, 200)}


def annotate(frame: np.ndarray, det: FrameDetections) -> tuple[np.ndarray, list[str]]:
    out = frame.copy()
    scale = max(out.shape[:2]) / 1500
    thick = max(1, round(2 * scale))
    font = 0.5 * scale
    lines = []
    for obj in det.objects:
        x1, y1, x2, y2 = map(int, obj.box)
        cv2.rectangle(out, (x1, y1), (x2, y2), OBJ_COLORS[obj.label], thick)
        cv2.putText(out, obj.label, (x1, max(0, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX,
                    font, OBJ_COLORS[obj.label], thick, cv2.LINE_AA)
    for i, p in enumerate(det.persons):
        usable = has_usable_head(p.keypoints)
        color = (60, 200, 60) if usable else (0, 200, 255)
        x1, y1, x2, y2 = map(int, p.box)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, thick)
        for k in HEAD_KPTS:
            x, y, c = p.keypoints[k]
            if c >= MIN_CONF:
                cv2.circle(out, (int(x), int(y)), max(2, thick + 1), (0, 255, 255), -1)
        f = extract_side_features(p.keypoints)
        objs = ",".join(o.label for o in det.assignments.get(i, [])) or "-"
        name = f"#{p.track_id}" if p.track_id is not None else f"p{i}"
        if f:
            hh = f"{f.head_height:.1f}" if f.head_height is not None else "-"
            text = f"{name} pitch {f.pitch:.0f} yaw {f.yaw:+.2f} hh {hh}"
            lines.append(f"{text} ref={f.reference} head={f.head_size:.0f}px objs={objs}")
        else:
            text = f"{name} no head"
            lines.append(f"{text} (box {x2 - x1}x{y2 - y1}px) objs={objs}")
        cv2.putText(out, text, (x1, max(0, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX,
                    font, color, thick, cv2.LINE_AA)
    return out, lines


def summarize(det: FrameDetections) -> str:
    usable = sum(has_usable_head(p.keypoints) for p in det.persons)
    counts = {}
    for o in det.objects:
        counts[o.label] = counts.get(o.label, 0) + 1
    return f"persons={len(det.persons)} usable_heads={usable} objects={counts}"


def run_image(detector: SideViewDetector, path: Path, out: Path) -> None:
    frame = cv2.imread(str(path))
    if frame is None:
        raise SystemExit(f"Cannot read image {path}")
    detector.detect(frame)  # warm-up (first call includes model init)
    t0 = time.perf_counter()
    det = detector.detect(frame)
    ms = (time.perf_counter() - t0) * 1000
    annotated, lines = annotate(frame, det)
    cv2.imwrite(str(out), annotated)
    print(f"{path.name} {frame.shape[1]}x{frame.shape[0]}: {summarize(det)}")
    print(f"inference (pose + objects, imgsz={detector.imgsz}): {ms:.0f} ms/frame")
    for line in lines:
        print("  " + line)
    print(f"saved {out}")


def run_video(detector: SideViewDetector, path: Path, out: Path) -> None:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"Cannot open video {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 10
    writer, times, n = None, [], 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t0 = time.perf_counter()
        det = detector.detect(frame, track=True)
        times.append(time.perf_counter() - t0)
        annotated, _ = annotate(frame, det)
        if writer is None:
            h, w = annotated.shape[:2]
            writer = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        writer.write(annotated)
        n += 1
    cap.release()
    if writer:
        writer.release()
    if times:
        print(f"{n} frames, mean {1000 * sum(times) / len(times):.0f} ms/frame; saved {out}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--imgsz", type=int, default=1280)
    args = ap.parse_args(argv)
    is_image = args.source.suffix.lower() in IMAGE_EXTS
    out = args.out or args.source.with_name(
        args.source.stem + "_sideview" + (args.source.suffix if is_image else ".mp4"))
    detector = SideViewDetector(imgsz=args.imgsz)
    (run_image if is_image else run_video)(detector, args.source, out)


if __name__ == "__main__":
    main()
