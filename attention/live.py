"""Stage 1: live (webcam) or offline (video file) single-person attention tracking.

    python -m attention.live                       # webcam 0, calibrate, track
    python -m attention.live --protocol            # scripted self-test with accuracy report
    python -m attention.live --protocol --record   # same, and save raw video + timing JSON
    python -m attention.live --record-only --protocol back --source 1 --resolution 1920x1080
                                                   # just record footage (no face model)
    python -m attention.live --source runs/session_x.mp4 --no-display
                                                   # replay a recording (uses its .protocol.json)
    python -m attention.live --source lesson.mp4 --calibration runs/calibration.json --no-display
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

from .classifier import (ATTENTIVE_STATES, Calibration, RuleClassifier, State, Thresholds,
                         sidecar_calibration_path)
from .evaluation import PROTOCOLS, Protocol, attention_share, evaluate, state_shares
from .features import FaceFeatures, extract_features
from .recording import SessionRecord, parse_resolution, protocol_json_path, startup_fps

WINDOW = "Attention - Stage 1"
CALIBRATION_SECONDS = 3.0
MIN_CALIBRATION_SAMPLES = 10
KEY_ESC, KEY_SPACE = 27, 32

STATE_COLORS = {  # BGR
    State.ATTENTIVE: (60, 200, 60),
    State.DISTRACTED: (0, 140, 255),
    State.HEAD_DOWN: (255, 160, 0),
    State.EYES_CLOSED: (200, 0, 200),
    State.ABSENT: (128, 128, 128),
    State.UNKNOWN: (0, 200, 200),
}


class UserQuit(Exception):
    pass


def beep() -> None:
    try:
        import winsound

        winsound.Beep(880, 200)
    except Exception:
        pass


class Recorder:
    """Writes raw frames (no overlay) to an mp4 file.

    The mp4 header needs a frame rate before the first frame is written:
    - `nominal_fps` (the rate a network camera's stream declares, if plausible) is used as is;
    - otherwise frames are buffered for WARMUP_SECONDS (at most WARMUP frames, to bound memory)
      and the rate is measured with `startup_fps`, which ignores the first SKIP_SECONDS because
      RTSP streams send a burst of buffered frames when they open (a 30-frame average gave
      40-50 fps for a real ~15 fps Tapo stream).
    The header rate is only an approximation either way: each frame's real capture time is kept
    in `times` (video time, 0 = first frame) and saved in the .protocol.json sidecar, which
    replays use for exact timing, gaps included.
    """

    WARMUP = 90  # max frames buffered before the writer opens (~1 GB at 2560x1440)
    WARMUP_SECONDS = 5.0
    SKIP_SECONDS = 2.0

    def __init__(self, path: Path, nominal_fps: float | None = None):
        self.path = path
        self.writer = None
        self.buffer: list = []
        self.times: list[float] = []
        self.t_first: float | None = None
        self.size: tuple[int, int] | None = None
        self.nominal_fps = nominal_fps if nominal_fps and 1.0 <= nominal_fps <= 60.0 else None
        self.fps = self.nominal_fps or 30.0

    def video_time(self, t: float) -> float:
        return 0.0 if self.t_first is None else t - self.t_first

    def write(self, frame, t: float) -> None:
        if self.t_first is None:
            self.t_first = t
            self.size = (frame.shape[1], frame.shape[0])
        self.times.append(t - self.t_first)
        if self.writer is None:
            self.buffer.append(frame.copy())
            if (self.nominal_fps or len(self.buffer) >= self.WARMUP
                    or self.times[-1] >= self.WARMUP_SECONDS):
                self._open()
        else:
            self.writer.write(frame)

    def _open(self) -> None:
        if self.nominal_fps is None:
            self.fps = startup_fps(self.times, self.SKIP_SECONDS)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.writer = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*"mp4v"),
                                      self.fps, self.size)
        if not self.writer.isOpened():
            raise SystemExit(f"Could not open video writer: {self.path}")
        for f in self.buffer:
            self.writer.write(f)
        self.buffer.clear()

    def close(self) -> None:
        if self.t_first is None:
            return
        if self.writer is None:
            self._open()
        self.writer.release()


STREAM_SCHEMES = ("rtsp://", "rtsps://", "http://", "https://")


def is_stream_url(source: str) -> bool:
    """True for network camera URLs (e.g. a Tapo C210's rtsp://user:pass@ip:554/stream1)."""
    return source.strip().lower().startswith(STREAM_SCHEMES)


class FrameSource:
    """Wraps cv2.VideoCapture and yields (frame, t_seconds, timestamp_ms)."""

    def __init__(self, source: str, resolution: tuple[int, int] | None = None,
                 record: SessionRecord | None = None):
        self.is_stream = is_stream_url(source)  # network camera: live, wall-clock time
        self.is_file = not source.isdigit() and not self.is_stream
        self.cap = cv2.VideoCapture(int(source) if source.isdigit() else source)
        if not self.cap.isOpened():
            raise SystemExit(f"Could not open video source: {source}")
        if resolution and not self.is_file and not self.is_stream:
            w, h = resolution
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # needed for HD fps
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
            aw = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            ah = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            print(f"Requested {w}x{h}, camera gives {aw}x{ah}")
        fps = self.cap.get(cv2.CAP_PROP_FPS)
        self.reported_fps = fps if fps and fps > 0 else None  # what the source declares
        self.fps = self.reported_fps or 30.0
        self.record = record  # exact frame times for recorded videos
        self.recorder: Recorder | None = None
        self.index = 0
        self.start = time.monotonic()
        self.last_ms = -1

    def _file_time(self, index: int) -> float:
        return self.record.time_of_frame(index) if self.record else index / self.fps

    def read(self):
        ok, frame = self.cap.read()
        if not ok:
            return None
        t = self._file_time(self.index) if self.is_file else time.monotonic() - self.start
        self.index += 1
        if self.recorder is not None:
            self.recorder.write(frame, t)  # raw frame, before any overlay is drawn
        ms = max(int(t * 1000), self.last_ms + 1)  # MediaPipe needs strictly increasing ms
        self.last_ms = ms
        return frame, t, ms

    def skip_until(self, t_start: float) -> None:
        """Video files only: drop frames before t_start."""
        while self._file_time(self.index) < t_start and self.cap.grab():
            self.index += 1

    def release(self) -> None:
        self.cap.release()


def create_landmarker(model: Path) -> vision.FaceLandmarker:
    if not model.exists():
        raise SystemExit(f"Model not found: {model} (see README for the download command)")
    options = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(model)),
        running_mode=vision.RunningMode.VIDEO,
        num_faces=1,
        output_facial_transformation_matrixes=True,
        output_face_blendshapes=True,
    )
    return vision.FaceLandmarker.create_from_options(options)


def detect(landmarker: vision.FaceLandmarker, frame, ms: int) -> FaceFeatures | None:
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    result = landmarker.detect_for_video(image, ms)
    h, w = frame.shape[:2]
    return extract_features(result, w, h)


DISPLAY_MAX_WIDTH = 1280  # the window is shown at most this wide; recordings keep full resolution


def display_factor(frame) -> float:
    """How much show() will shrink this frame (1.0 for frames up to DISPLAY_MAX_WIDTH wide)."""
    return max(1.0, frame.shape[1] / DISPLAY_MAX_WIDTH)


def fit_for_display(frame):
    """Scale a large frame (e.g. a 2560x1440 IP camera) down to DISPLAY_MAX_WIDTH.

    cv2.imshow shows frames at 1:1, so a 2560-wide frame overflows a laptop screen and the
    visible part looks zoomed in compared with the Tapo app.
    """
    k = display_factor(frame)
    if k == 1.0:
        return frame
    h, w = frame.shape[:2]
    return cv2.resize(frame, (round(w / k), round(h / k)), interpolation=cv2.INTER_AREA)


def put_lines(frame, lines, origin=(10, 30), color=(255, 255, 255), scale=0.7) -> None:
    """Draw text lines. Sizes and positions are for a display-sized frame; on larger frames they
    are scaled up (keeping the distance from the nearest edge) so they look the same after
    fit_for_display."""
    k = display_factor(frame)
    h, w = frame.shape[:2]
    x, y = origin
    if k != 1.0:
        x = round(w - (w - x) * k) if x > w / 2 else round(x * k)
        y = round(h - (h - y) * k) if y > h / 2 else round(y * k)
    scale_k = scale * k
    thin, thick = max(1, round(2 * k)), max(1, round(4 * k))
    for line in lines:
        cv2.putText(frame, line, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale_k, (0, 0, 0), thick, cv2.LINE_AA)
        cv2.putText(frame, line, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale_k, color, thin, cv2.LINE_AA)
        y += int(32 * scale_k / 0.7)


def show(frame) -> int:
    cv2.imshow(WINDOW, fit_for_display(frame))
    return cv2.waitKey(1) & 0xFF


# --------------------------------------------------------------------------- calibration

Window = tuple[float, float]


def collect_pose(src: FrameSource, landmarker, prompt: str, wait_key: bool = True,
                 delay: float = 0.0) -> tuple[list[FaceFeatures], Window]:
    """Wait for SPACE (if wait_key), then `delay` seconds, then hold the pose.

    The delay lets you press SPACE at the laptop and walk to a seat before the hold starts;
    a beep marks the start and end of the hold. Returns the face features seen (empty when
    landmarker is None, i.e. record-only) and the (start, end) source times of the hold window.
    """
    while wait_key:
        got = src.read()
        if got is None:
            raise UserQuit
        frame, _, ms = got
        f = detect(landmarker, frame, ms) if landmarker else None
        if f:
            cv2.rectangle(frame, f.bbox[:2], f.bbox[2:], (255, 255, 255), 1)
        put_lines(frame, ["CALIBRATION", prompt, "Press SPACE when ready (ESC quits)"])
        key = show(frame)
        if key == KEY_ESC:
            raise UserQuit
        if key == KEY_SPACE:
            break

    t_go = time.monotonic() + delay
    while time.monotonic() < t_go:
        got = src.read()
        if got is None:
            raise UserQuit
        frame = got[0]
        put_lines(frame, ["CALIBRATION", prompt, f"Get ready... {t_go - time.monotonic():.0f}s"])
        if show(frame) == KEY_ESC:
            raise UserQuit
    if delay or not wait_key:
        beep()

    samples: list[FaceFeatures] = []
    t_start = t_last = None
    t_end = time.monotonic() + CALIBRATION_SECONDS
    while time.monotonic() < t_end:
        got = src.read()
        if got is None:
            raise UserQuit
        frame, t, ms = got
        t_start = t if t_start is None else t_start
        t_last = t
        if landmarker:
            f = detect(landmarker, frame, ms)
            if f:
                samples.append(f)
        left = t_end - time.monotonic()
        status = f"Hold still... {left:.1f}s"
        if landmarker:
            status += f"  ({len(samples)} samples)"
        put_lines(frame, ["CALIBRATION", prompt, status])
        if show(frame) == KEY_ESC:
            raise UserQuit
    return samples, (t_start, t_last)


SCREEN_PROMPT = "Look at the SCREEN"
DESK_PROMPT = "Look DOWN at your desk (as if writing)"
POSE_SWITCH_SECONDS = 3.0


def run_calibration(src: FrameSource, landmarker, start_delay: float = 0.0
                    ) -> tuple[Calibration | None, dict[str, Window]]:
    """Two-pose calibration. With landmarker=None (record-only) it only records the windows.

    Record-only needs a single SPACE press: after the screen pose it beeps and moves on to the
    desk pose by itself, so you can stay in your seat.
    """
    if landmarker is None:
        _, screen = collect_pose(src, None, SCREEN_PROMPT, delay=start_delay)
        _, desk = collect_pose(src, None, DESK_PROMPT, wait_key=False, delay=POSE_SWITCH_SECONDS)
        return None, {"screen": screen, "desk": desk}

    message = ""
    while True:
        front, screen = collect_pose(src, landmarker, f"{SCREEN_PROMPT} {message}".strip(),
                                     delay=start_delay)
        down, desk = collect_pose(src, landmarker, DESK_PROMPT)
        if len(front) < MIN_CALIBRATION_SAMPLES or len(down) < MIN_CALIBRATION_SAMPLES:
            message = "(face not found often enough - retry)"
            continue
        try:
            return Calibration.from_samples(front, down), {"screen": screen, "desk": desk}
        except ValueError as exc:
            print(f"Calibration failed: {exc}")
            message = "(retry: look further down next step)"


def calibrate_from_record(video: Path, record: SessionRecord, model: Path) -> Calibration:
    """Rebuild the calibration from the screen/desk windows stored with a recording."""
    windows = record.calibration_windows
    if "screen" not in windows or "desk" not in windows:
        raise SystemExit(f"{video} has no calibration windows; pass --calibration")
    last = max(end for _, end in windows.values())
    samples: dict[str, list[FaceFeatures]] = {"screen": [], "desk": []}
    src = FrameSource(str(video), record=record)
    landmarker = create_landmarker(model)
    try:
        while (got := src.read()) is not None:
            frame, t, ms = got
            if t > last:
                break
            name = record.calibration_window_of(t)
            if name in samples:
                f = detect(landmarker, frame, ms)
                if f:
                    samples[name].append(f)
    finally:
        landmarker.close()
        src.release()
    counts = {k: len(v) for k, v in samples.items()}
    if min(counts.values()) < MIN_CALIBRATION_SAMPLES:
        raise SystemExit(f"Face found too rarely in the calibration windows of {video} "
                         f"({counts}); the face model may not work at this camera angle.")
    try:
        return Calibration.from_samples(samples["screen"], samples["desk"])
    except ValueError as exc:
        raise SystemExit(f"Calibration from {video} failed: {exc}") from None


# --------------------------------------------------------------------------- session


def draw_overlay(frame, features, state, attention_pct, protocol_line) -> None:
    color = STATE_COLORS[state]
    if features:
        cv2.rectangle(frame, features.bbox[:2], features.bbox[2:], color, 2)
    lines = [f"State: {state.value}", f"Attention so far: {attention_pct:.0f}%"]
    if features:
        lines.append(f"yaw {features.yaw:+.0f}  pitch {features.pitch:+.0f}  EAR {features.ear:.2f}"
                     + ("" if features.eye_closed is None else f"  closed {features.eye_closed:.2f}"))
    put_lines(frame, lines[:1], color=color, scale=0.9)
    put_lines(frame, lines[1:], origin=(10, 65))
    if protocol_line:
        h = frame.shape[0]
        put_lines(frame, protocol_line, origin=(10, h - 50), color=(0, 255, 255))
    put_lines(frame, ["q = quit"], origin=(frame.shape[1] - 120, 25), scale=0.5)


def protocol_prompt(protocol: Protocol, t: float, state: dict) -> list[str] | None:
    """Current instruction lines at session time t, beeping on step change (live only).

    Returns None when the protocol is finished.
    """
    step = protocol.step_at(t)
    if step is None:
        return None
    idx, s, remaining = step
    if idx != state.get("last_step", -1):
        if state.get("live"):
            beep()
        state["last_step"] = idx
    return [f"Step {idx + 1}/{len(protocol.steps)}: {s.instruction}", f"{remaining:.0f}s left"]


def run_session(src, landmarker, classifier, out: Path, protocol: Protocol | None, display: bool,
                marks: dict, t0: float | None = None):
    out.parent.mkdir(parents=True, exist_ok=True)
    times: list[float] = []
    states: list[State] = []
    pairs: list[tuple[State | None, State]] = []
    prompt_state = {"live": not src.is_file}

    with out.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["t", "state", "expected", "yaw", "pitch", "roll", "ear", "eye_closed"])
        while True:
            got = src.read()
            if got is None:
                break
            frame, t_abs, ms = got
            if t0 is None:
                t0 = t_abs
            marks.setdefault("session_start", t0)
            t = t_abs - t0

            expected = None
            protocol_line = None
            if protocol:
                protocol_line = protocol_prompt(protocol, t, prompt_state)
                if protocol_line is None:
                    break
                expected = protocol.expected_at(t)

            features = detect(landmarker, frame, ms)
            state = classifier.update(t, features)
            times.append(t)
            states.append(state)
            pairs.append((expected, state))
            writer.writerow([
                f"{t:.3f}", state.value, expected.value if expected else "",
                *(("", "", "", "", "") if features is None else
                  (f"{features.yaw:.2f}", f"{features.pitch:.2f}", f"{features.roll:.2f}",
                   f"{features.ear:.4f}",
                   "" if features.eye_closed is None else f"{features.eye_closed:.3f}")),
            ])

            if display:
                pct = 100 * attention_share(times, states)
                draw_overlay(frame, features, state, pct, protocol_line)
                if show(frame) in (ord("q"), KEY_ESC):
                    break

    print(f"\nSaved {len(states)} frames to {out}")
    if states:
        print("Time share per state:")
        for s, share in state_shares(times, states).items():
            print(f"  {s.value:<12} {share:6.1%}")
        print(f"Attention ({', '.join(s.value for s in ATTENTIVE_STATES)}): "
              f"{attention_share(times, states):.1%}")
    if protocol:
        print("\nProtocol evaluation:")
        print(evaluate(pairs).format())


def run_recording_only(src: FrameSource, protocol: Protocol | None, marks: dict) -> None:
    """Show prompts and record; no face model, no classification."""
    prompt_state = {"live": True}
    t0 = None
    while True:
        got = src.read()
        if got is None:
            break
        frame, t_abs, _ = got
        if t0 is None:
            t0 = t_abs
            marks["session_start"] = t0
        t = t_abs - t0
        lines = ["RECORDING (record-only)"]
        if protocol:
            step_lines = protocol_prompt(protocol, t, prompt_state)
            if step_lines is None:
                break
            lines += step_lines
        else:
            lines.append(f"{t:.0f}s recorded - press q to stop")
        put_lines(frame, lines[:1], color=(0, 0, 255), scale=0.9)
        put_lines(frame, lines[1:], origin=(10, frame.shape[0] - 50), color=(0, 255, 255))
        if show(frame) in (ord("q"), KEY_ESC):
            break


def save_recording(recorder: Recorder, json_path: Path, windows: dict[str, Window],
                   protocol: Protocol | None, marks: dict) -> None:
    recorder.close()
    if recorder.t_first is None:
        return
    record = SessionRecord(
        video=recorder.path.name,
        fps=recorder.fps,
        resolution=recorder.size,
        frame_times=recorder.times,
        calibration_windows={k: (recorder.video_time(a), recorder.video_time(b))
                             for k, (a, b) in windows.items() if a is not None},
        protocol_steps=list(protocol.steps) if protocol else None,
        grace=protocol.grace if protocol else 3.0,
        protocol_start=(recorder.video_time(marks["session_start"])
                        if protocol and "session_start" in marks else None),
    )
    record.save(json_path)
    print(f"Recorded {len(recorder.times)} frames at {recorder.fps:.1f} fps "
          f"{recorder.size[0]}x{recorder.size[1]} -> {recorder.path}\nTiming -> {json_path}")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", default="0", help="webcam index (e.g. 0) or video file path")
    p.add_argument("--model", type=Path, default=Path("models/face_landmarker.task"))
    p.add_argument("--out", type=Path, help="CSV path (default runs/session_<time>.csv, "
                   "or <video>.replay.csv for a video file); the .mp4/.protocol.json share its name")
    p.add_argument("--calibration", type=Path, help="load calibration JSON instead of calibrating")
    p.add_argument("--save-calibration", type=Path, default=Path("runs/calibration.json"))
    p.add_argument("--thresholds", type=Path, help="load tuned thresholds JSON (from attention.tune)")
    p.add_argument("--protocol", nargs="?", const="webcam", choices=sorted(PROTOCOLS),
                   help="run the scripted self-test protocol: webcam (default, Stage 1) or back "
                        "(Stage 2, back-cabinet camera; use with --record-only)")
    p.add_argument("--no-display", action="store_true", help="no window (video files only)")
    p.add_argument("--record", action="store_true",
                   help="camera or rtsp:// stream only (not video files): also save raw video + <session>.protocol.json")
    p.add_argument("--record-only", action="store_true",
                   help="camera or rtsp:// stream only (not video files): prompts + recording, no face model (for side-view footage)")
    p.add_argument("--resolution", help="webcam capture size, e.g. 1920x1080")
    p.add_argument("--start-delay", type=float, default=0.0,
                   help="seconds between pressing SPACE and the first calibration hold "
                        "(time to walk to your seat)")
    p.add_argument("--protocol-file", type=Path,
                   help="video files: timing JSON (default <video>.protocol.json if it exists)")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    args.record = args.record or args.record_only
    try:
        resolution = parse_resolution(args.resolution) if args.resolution else None
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    is_file = not args.source.isdigit() and not is_stream_url(args.source)

    record = None
    if is_file:
        if args.record:
            raise SystemExit("--record/--record-only need a webcam --source (e.g. 0 or 1)")
        protocol_file = args.protocol_file or protocol_json_path(Path(args.source))
        if protocol_file.exists():
            record = SessionRecord.load(protocol_file)
            print(f"Using timing/protocol from {protocol_file}")
        elif args.protocol_file:
            raise SystemExit(f"Protocol file not found: {protocol_file}")
    out = args.out or (Path(args.source).with_suffix(".replay.csv") if is_file else
                       Path("runs") / f"session_{datetime.now():%Y%m%d_%H%M%S}.csv")

    src = FrameSource(args.source, resolution, record)
    if args.no_display and not src.is_file:
        raise SystemExit("--no-display is only supported for video files")
    if src.is_file and args.calibration is None and record is None:
        raise SystemExit("Video files need --calibration (calibrate once with the webcam first)")

    # a network stream's declared rate beats a measurement disturbed by its startup burst
    recorder = (Recorder(out.with_suffix(".mp4"), src.reported_fps if src.is_stream else None)
                if args.record else None)
    src.recorder = recorder
    protocol = Protocol(PROTOCOLS[args.protocol]) if args.protocol else None
    windows: dict[str, Window] = {}
    marks: dict = {}

    if args.record_only:
        try:
            _, windows = run_calibration(src, None, args.start_delay)
            run_recording_only(src, protocol, marks)
        except UserQuit:
            print("Quit early; saving what was recorded.")
        finally:
            src.release()
            cv2.destroyAllWindows()
            save_recording(recorder, out.with_suffix(".protocol.json"), windows, protocol, marks)
        return 0

    t0 = None
    if record is not None:
        calibration = (Calibration.load(args.calibration) if args.calibration
                       else calibrate_from_record(Path(args.source), record, args.model))
        print(f"Calibration: {calibration}")
        t0 = record.session_start()
        src.skip_until(t0)
        protocol = record.protocol or protocol

    landmarker = create_landmarker(args.model)
    try:
        if record is None and args.calibration:
            calibration = Calibration.load(args.calibration)
        elif record is None:
            calibration, windows = run_calibration(src, landmarker, args.start_delay)
            calibration.save(args.save_calibration)
            print(f"Calibration saved to {args.save_calibration}: {calibration}")
        calibration.save(sidecar_calibration_path(out))  # keep with the session for tuning
        thresholds = Thresholds.load(args.thresholds) if args.thresholds else Thresholds()
        run_session(src, landmarker, RuleClassifier(calibration, thresholds), out, protocol,
                    display=not args.no_display, marks=marks, t0=t0)
    except UserQuit:
        print("Quit.")
        return 1
    finally:
        landmarker.close()
        src.release()
        cv2.destroyAllWindows()
        if recorder is not None:
            save_recording(recorder, out.with_suffix(".protocol.json"), windows, protocol, marks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
