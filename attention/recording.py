"""Metadata for raw-video recordings: frame timing, calibration windows and protocol timing.

A recording is `runs/<session>.mp4` plus `runs/<session>.protocol.json`. The JSON lets offline
tools replay the video through any model: it says when each frame was captured, when the
person held the "screen" and "desk" calibration poses, and which protocol step was running.
All times are in seconds of *video time* (0 = first recorded frame).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Sequence

from .classifier import State
from .evaluation import Protocol, Step

FORMAT_VERSION = 1


def parse_resolution(text: str) -> tuple[int, int]:
    """'1920x1080' -> (1920, 1080)."""
    try:
        w, h = (int(v) for v in text.lower().split("x"))
    except ValueError:
        raise ValueError(f"Resolution must look like 1920x1080, got {text!r}") from None
    if w <= 0 or h <= 0:
        raise ValueError(f"Resolution must be positive, got {text!r}")
    return w, h


def protocol_json_path(video: Path) -> Path:
    """runs/session_x.mp4 -> runs/session_x.protocol.json"""
    return Path(video).with_suffix(".protocol.json")


def measured_fps(times: Sequence[float], default: float = 30.0) -> float:
    """Average frame rate from capture timestamps, clamped to a sane range."""
    if len(times) < 2 or times[-1] <= times[0]:
        return default
    fps = (len(times) - 1) / (times[-1] - times[0])
    return min(max(fps, 1.0), 120.0)


def startup_fps(times: Sequence[float], skip: float = 2.0, default: float = 30.0) -> float:
    """Frame rate from the first seconds of a capture, ignoring the first `skip` seconds.

    Network cameras (RTSP) deliver a burst of buffered frames when the stream opens, so the
    rate over the first frames is far too high; measuring only after `skip` seconds avoids
    most of it. Falls back to all frames when fewer than 2 remain after the skip.
    """
    if not times:
        return default
    later = [t for t in times if t - times[0] >= skip]
    return measured_fps(later if len(later) >= 2 else times, default)


@dataclass
class SessionRecord:
    video: str  # video file name (same folder as the JSON)
    fps: float  # frame rate written into the video file
    resolution: tuple[int, int]
    frame_times: list[float] = field(default_factory=list)  # real capture time of each frame
    calibration_windows: dict[str, tuple[float, float]] = field(default_factory=dict)  # screen/desk
    protocol_steps: list[Step] | None = None
    grace: float = 3.0
    protocol_start: float | None = None

    @cached_property
    def protocol(self) -> Protocol | None:
        if self.protocol_steps is None:
            return None
        return Protocol(self.protocol_steps, self.grace)

    def time_of_frame(self, index: int) -> float:
        """Video time of frame `index` (real capture time when known, else index / fps)."""
        if index < len(self.frame_times):
            return self.frame_times[index]
        if self.frame_times:
            return self.frame_times[-1] + (index - len(self.frame_times) + 1) / self.fps
        return index / self.fps

    def session_start(self) -> float:
        """Where analysis starts: the protocol start, else the end of calibration, else 0."""
        if self.protocol_start is not None:
            return self.protocol_start
        if "desk" in self.calibration_windows:
            return self.calibration_windows["desk"][1]
        return 0.0

    def expected_at(self, t_video: float) -> State | None:
        """Ground-truth state at a video time (None outside the protocol or in grace periods)."""
        if self.protocol is None or self.protocol_start is None or t_video < self.protocol_start:
            return None
        return self.protocol.expected_at(t_video - self.protocol_start)

    def calibration_window_of(self, t_video: float) -> str | None:
        """'screen' / 'desk' if t_video lies inside that calibration window."""
        for name, (start, end) in self.calibration_windows.items():
            if start <= t_video <= end:
                return name
        return None

    # ------------------------------------------------------------------ JSON

    def to_dict(self) -> dict:
        return {
            "format_version": FORMAT_VERSION,
            "video": self.video,
            "fps": self.fps,
            "resolution": list(self.resolution),
            "calibration_windows": {k: list(v) for k, v in self.calibration_windows.items()},
            "protocol": None if self.protocol_steps is None else {
                "start": self.protocol_start,
                "grace": self.grace,
                "steps": [{"instruction": s.instruction, "expected": s.expected.value,
                           "seconds": s.seconds, "tag": s.tag} for s in self.protocol_steps],
            },
            "frame_times": [round(t, 4) for t in self.frame_times],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "SessionRecord":
        proto = d.get("protocol")
        return cls(
            video=d["video"],
            fps=float(d["fps"]),
            resolution=tuple(d["resolution"]),
            frame_times=[float(t) for t in d.get("frame_times", [])],
            calibration_windows={k: (float(a), float(b))
                                 for k, (a, b) in d.get("calibration_windows", {}).items()},
            protocol_steps=None if proto is None else [
                Step(s["instruction"], State(s["expected"]), float(s["seconds"]), s.get("tag", ""))
                for s in proto["steps"]],
            grace=3.0 if proto is None else float(proto["grace"]),
            protocol_start=None if proto is None or proto["start"] is None else float(proto["start"]),
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=1))

    @classmethod
    def load(cls, path: Path) -> "SessionRecord":
        return cls.from_dict(json.loads(Path(path).read_text()))
