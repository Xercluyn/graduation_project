"""Recorded videos with a .protocol.json sidecar are timed by its frame_times, not the header fps."""

import cv2
import numpy as np
import pytest

import attention.sideview.detect as detect_mod
from attention.classlevel import run as run_mod
from attention.classlevel.aggregate import read_csv
from attention.classlevel.seatmap import read_reference, sidecar_frame_index
from attention.live import FrameSource
from attention.recording import SessionRecord, protocol_json_path

N = 40
HEADER_FPS = 40.0  # wrong header: the whole file "lasts" 1 s
# real capture: one frame per second, with a 6 s gap after frame 20 -> 0..19, 26..45
REAL_TIMES = [float(i) if i < 20 else float(i + 6) for i in range(N)]


def make_video(tmp_path, with_sidecar=True):
    video = tmp_path / "rec.mp4"
    w = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), HEADER_FPS, (64, 48))
    for i in range(N):
        w.write(np.full((48, 64, 3), i * 6, np.uint8))  # frame i has brightness ~6*i
    w.release()
    if with_sidecar:
        SessionRecord(video=video.name, fps=HEADER_FPS, resolution=(64, 48),
                      frame_times=REAL_TIMES).save(protocol_json_path(video))
    return video


def test_load_sidecar(tmp_path, capsys):
    video = make_video(tmp_path)
    record = run_mod.load_sidecar(str(video))
    assert record is not None and record.frame_times == REAL_TIMES
    assert "Using per-frame timing" in capsys.readouterr().out
    protocol_json_path(video).unlink()
    assert run_mod.load_sidecar(str(video)) is None
    assert run_mod.load_sidecar("0") is None
    assert run_mod.load_sidecar("rtsp://cam/stream1") is None


def test_frame_source_uses_sidecar_times(tmp_path):
    video = make_video(tmp_path)
    src = FrameSource(str(video), record=run_mod.load_sidecar(str(video)))
    times = []
    while (item := src.read()) is not None:
        times.append(item[1])
    src.release()
    assert times == REAL_TIMES


class EmptyDetector:
    def __init__(self, *a, **kw):
        pass

    def detect(self, frame, track=False):
        from attention.sideview.detect import FrameDetections
        return FrameDetections([], [], {})


@pytest.mark.parametrize("max_seconds, last_start", [(None, 40.0), ("15", 10.0)])
def test_run_windows_in_real_seconds(tmp_path, monkeypatch, max_seconds, last_start):
    monkeypatch.setattr(detect_mod, "SideViewDetector", EmptyDetector)
    video = make_video(tmp_path)
    out = tmp_path / "o.class.csv"
    argv = ["--source", str(video), "--fps", "1", "--window", "10", "--view", "back",
            "--out", str(out), "--no-history"]
    if max_seconds:
        argv += ["--max-seconds", max_seconds]
    assert run_mod.main(argv) == 0
    rows = read_csv(out)
    # header timing would put all 40 frames in the first second -> one window
    assert rows[-1].start == pytest.approx(last_start)
    assert sum(r.frames for r in rows) == (N if max_seconds is None else 16)
    assert max(r.end for r in rows) <= (REAL_TIMES[-1] + 10 if max_seconds is None else 20)


def test_seatmap_frame_at_uses_sidecar(tmp_path):
    video = make_video(tmp_path)
    assert sidecar_frame_index(video, 0.0) == 0
    assert sidecar_frame_index(video, 22.0) == 20  # inside the gap: next captured frame
    assert sidecar_frame_index(video, 30.0) == 24
    assert sidecar_frame_index(video, 999.0) == N - 1
    frame = read_reference(video, 30.0)
    assert abs(float(frame.mean()) - 24 * 6) < 8
    protocol_json_path(video).unlink()
    assert sidecar_frame_index(video, 30.0) is None
