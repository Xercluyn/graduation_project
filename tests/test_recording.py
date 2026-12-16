from pathlib import Path

import cv2
import numpy as np
import pytest

from attention.classifier import State
from attention.evaluation import DEFAULT_PROTOCOL, Step
from attention.live import Recorder, protocol_prompt
from attention.evaluation import Protocol
from attention.recording import (SessionRecord, measured_fps, parse_resolution, startup_fps,
                                 protocol_json_path)

STEPS = [Step("screen", State.ATTENTIVE, 10), Step("away", State.DISTRACTED, 5)]


def make_record(**kw) -> SessionRecord:
    base = dict(video="s.mp4", fps=10.0, resolution=(640, 480),
                frame_times=[i * 0.1 for i in range(300)],
                calibration_windows={"screen": (2.0, 5.0), "desk": (7.0, 10.0)},
                protocol_steps=STEPS, grace=3.0, protocol_start=12.0)
    base.update(kw)
    return SessionRecord(**base)


def test_parse_resolution():
    assert parse_resolution("1920x1080") == (1920, 1080)
    assert parse_resolution("640X480") == (640, 480)
    for bad in ("1920", "axb", "0x480", "1920x1080x3"):
        with pytest.raises(ValueError):
            parse_resolution(bad)


def test_protocol_json_path():
    assert protocol_json_path(Path("runs/session_1.mp4")) == Path("runs/session_1.protocol.json")


def test_measured_fps():
    assert measured_fps([0.0, 0.1, 0.2, 0.3]) == pytest.approx(10.0)
    assert measured_fps([]) == 30.0
    assert measured_fps([1.0, 1.0]) == 30.0
    assert measured_fps([0.0, 10.0]) == 1.0  # clamped


def test_round_trip(tmp_path):
    rec = make_record()
    path = tmp_path / "s.protocol.json"
    rec.save(path)
    back = SessionRecord.load(path)
    assert back.video == rec.video and back.fps == rec.fps
    assert back.resolution == (640, 480)
    assert back.calibration_windows == rec.calibration_windows
    assert back.protocol_steps == STEPS
    assert back.grace == 3.0 and back.protocol_start == 12.0
    assert back.frame_times == pytest.approx(rec.frame_times)


def test_round_trip_without_protocol(tmp_path):
    rec = make_record(protocol_steps=None, protocol_start=None)
    path = tmp_path / "s.protocol.json"
    rec.save(path)
    back = SessionRecord.load(path)
    assert back.protocol_steps is None and back.protocol is None
    assert back.expected_at(20.0) is None


def test_default_protocol_round_trip(tmp_path):
    rec = make_record(protocol_steps=list(DEFAULT_PROTOCOL))
    rec.save(tmp_path / "p.json")
    assert SessionRecord.load(tmp_path / "p.json").protocol_steps == list(DEFAULT_PROTOCOL)


def test_expected_at_video_time():
    rec = make_record()  # protocol starts at 12 s, grace 3 s
    assert rec.expected_at(5.0) is None  # before protocol (calibration)
    assert rec.expected_at(13.0) is None  # grace of step 1
    assert rec.expected_at(16.0) == State.ATTENTIVE
    assert rec.expected_at(22.5) is None  # grace of step 2 (starts at 22)
    assert rec.expected_at(25.5) == State.DISTRACTED
    assert rec.expected_at(27.5) is None  # protocol over (ends at 27)


def test_time_of_frame():
    rec = make_record(frame_times=[0.0, 0.05, 0.2])
    assert rec.time_of_frame(1) == 0.05
    assert rec.time_of_frame(3) == pytest.approx(0.3)  # extrapolated at fps=10
    assert make_record(frame_times=[]).time_of_frame(25) == pytest.approx(2.5)


def test_session_start_precedence():
    assert make_record().session_start() == 12.0
    assert make_record(protocol_start=None).session_start() == 10.0  # end of desk window
    assert make_record(protocol_start=None, calibration_windows={}).session_start() == 0.0


def test_calibration_window_of():
    rec = make_record()
    assert rec.calibration_window_of(3.0) == "screen"
    assert rec.calibration_window_of(10.0) == "desk"
    assert rec.calibration_window_of(6.0) is None


def test_protocol_prompt_finishes():
    p = Protocol(STEPS)
    state = {"live": False}
    assert protocol_prompt(p, 0.0, state)[0].startswith("Step 1/2")
    assert protocol_prompt(p, 11.0, state)[0].startswith("Step 2/2")
    assert protocol_prompt(p, 16.0, state) is None


def test_recorder_writes_all_frames(tmp_path):
    rec = Recorder(tmp_path / "v.mp4")
    n = Recorder.WARMUP + 15
    for i in range(n):
        frame = np.full((48, 64, 3), i % 255, np.uint8)
        rec.write(frame, 100.0 + i / 20)  # 20 fps, arbitrary clock offset
    rec.close()
    assert rec.fps == pytest.approx(20.0)
    assert rec.times[0] == 0.0 and rec.times[-1] == pytest.approx((n - 1) / 20)
    cap = cv2.VideoCapture(str(tmp_path / "v.mp4"))
    assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == n
    cap.release()


def test_recorder_short_recording(tmp_path):
    rec = Recorder(tmp_path / "short.mp4")
    for i in range(5):  # fewer than WARMUP frames: still written on close
        rec.write(np.zeros((48, 64, 3), np.uint8), i / 10)
    rec.close()
    assert (tmp_path / "short.mp4").exists()
    assert rec.fps == pytest.approx(10.0)


def burst_times(n, burst=40, burst_gap=0.02, gap=1 / 15):
    """RTSP-like start: `burst` buffered frames arrive fast, then the stream settles at 15 fps."""
    times, t = [], 0.0
    for i in range(n):
        times.append(t)
        t += burst_gap if i < burst else gap
    return times


def test_startup_fps_ignores_burst():
    times = burst_times(90)
    assert measured_fps(times[:30]) > 40  # the old 30-frame estimate
    assert startup_fps(times) == pytest.approx(15.0, abs=0.5)
    assert startup_fps([0.0, 0.1, 0.2]) == pytest.approx(10.0)  # too short to skip: all frames
    assert startup_fps([]) == 30.0


def test_recorder_burst_start(tmp_path):
    rec = Recorder(tmp_path / "b.mp4")
    times = burst_times(150)
    for t in times:
        rec.write(np.zeros((48, 64, 3), np.uint8), 50.0 + t)
    rec.close()
    assert rec.fps == pytest.approx(15.0, abs=0.5)
    cap = cv2.VideoCapture(str(tmp_path / "b.mp4"))
    assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == len(times)
    cap.release()


def test_recorder_nominal_fps(tmp_path):
    rec = Recorder(tmp_path / "n.mp4", nominal_fps=15.0)
    rec.write(np.zeros((48, 64, 3), np.uint8), 0.0)
    assert rec.writer is not None and not rec.buffer  # no warmup buffering
    for i in range(1, 10):
        rec.write(np.zeros((48, 64, 3), np.uint8), i * 0.02)  # burst does not matter
    rec.close()
    assert rec.fps == 15.0
    assert Recorder(tmp_path / "x.mp4", nominal_fps=90000.0).nominal_fps is None  # implausible
