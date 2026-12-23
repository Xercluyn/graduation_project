"""GUI server: JSON API, request checks, credential scrubbing and live start/stop (fake runner)."""

import http.client
import json
import subprocess
import sys
import threading
import time

import numpy as np
import pytest

import attention.sideview.detect as detect_mod
from attention.classifier import State
from attention.classlevel import run as run_mod
from attention.classlevel.aggregate import aggregate_windows, frame_counts, write_csv
from attention.gui.live import LiveConfig, LiveConflict, LiveRunner, scrub, source_label
from attention.gui.server import GuiServer, parse_config
from attention.sideview.detect import FrameDetections

URL = "rtsp://cam:s3cret@10.0.0.9:554/stream1"


def frames(n=20):
    return [frame_counts(i, [State.ATTENTIVE, State.UNKNOWN]) for i in range(n)]


def wait(cond, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("timed out")


def fake_runner(args, on_frame, should_stop):
    fs = frames()
    for f in fs:
        on_frame(f, {"A1": State.ATTENTIVE})
    while not should_stop():
        time.sleep(0.005)
    write_csv(aggregate_windows(fs, args.window), args.out)
    return 0


@pytest.fixture
def serve(tmp_path):
    servers = []

    def make(source=None, runner=fake_runner):
        live = LiveRunner(LiveConfig(source=source, runs=tmp_path), runner)
        server = GuiServer(0, tmp_path, live)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)

        def call(path, method="GET", headers=None):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            conn.request(method, path, headers=headers or {})
            r = conn.getresponse()
            body = r.read()
            conn.close()
            call.headers = r.headers
            try:
                return r.status, json.loads(body)
            except ValueError:
                return r.status, body

        call.port, call.live = server.server_port, live
        return call

    yield make
    for s in servers:
        s.live.close(2)
        s.shutdown()
        s.server_close()


def save_lesson(folder, name="class_20261221_103500.csv"):
    path = folder / name
    write_csv(aggregate_windows(frames(), 10), path)
    return path


def test_lessons_and_detail(serve, tmp_path):
    p = save_lesson(tmp_path)
    save_lesson(tmp_path, "old_20261101.class.csv")
    p.with_suffix(".seats.csv").write_text(
        "start,end,seat,frames,present,attentive,head_down,distracted,unknown,writing,resting,"
        "laptop_active,laptop_passive\n0,10,A1,10,8,0.5,0,0,0.5,0,0,0,0\n", encoding="utf-8")
    p.with_suffix(".events.csv").write_text("t_seconds,label\n5,講義\n", encoding="utf-8")
    p.with_suffix(".groups.csv").write_text("broken\n1\n", encoding="utf-8")
    # not lessons: Stage 1 CSV, malformed, empty, NaN
    (tmp_path / "session.csv").write_text("t,state\n0,attentive\n", encoding="utf-8")
    header = p.read_text(encoding="utf-8").splitlines()[0]
    (tmp_path / "bad.csv").write_text(header + "\nx,y\n", encoding="utf-8")
    (tmp_path / "empty.csv").write_text("", encoding="utf-8")
    (tmp_path / "nan.csv").write_text(header + "\n0,10,5,nan" + ",0" * 12 + "\n", encoding="utf-8")
    (tmp_path / "bin.csv").write_bytes(b"\xff\xfe\x00")
    before = sorted(x.name for x in tmp_path.iterdir())

    call = serve()
    status, data = call("/api/lessons")
    assert status == 200 and call.headers["Cache-Control"] == "no-store"
    assert [x["id"] for x in data["lessons"]] == ["class_20261221_103500", "old_20261101.class"]
    first = data["lessons"][0]
    assert first["date"] == "2026-12-21" and first["duration_s"] == 20 and first["windows"] == 2
    assert first["has_seats"] and first["has_events"]

    status, d = call("/api/lessons/class_20261221_103500")
    assert status == 200
    assert d["windows"][0]["attentive"] == 0.5 and d["windows"][0]["persons"] == 2
    assert d["seats"][0]["seat"] == "A1" and d["seats"][0]["present"] == 8
    assert d["events"] == [{"t": 5, "label": "講義"}] and d["groups"] == []
    assert "50%" in d["summary"]["headline"] and d["summary"]["body"]
    assert sorted(x.name for x in tmp_path.iterdir()) == before  # nothing written


def test_old_csv_has_nulls(serve, tmp_path):
    (tmp_path / "old.csv").write_text(
        "start,end,frames,mean_persons,attentive,head_down,distracted,unknown\n"
        "0,10,5,2,0.5,0,0,0.5\n", encoding="utf-8")
    w = serve()("/api/lessons/old")[1]["windows"][0]
    assert w["writing"] is None and w["peer"] is None


@pytest.mark.parametrize("path", [
    "/api/lessons/nope", "/api/lessons/..%2Fsecret", "/api/lessons/%2e%2e%5csecret", "/../server.py",
    "/%2e%2e/server.py", "/static/app.js", "/server.py", "/api/other"])
def test_not_found(serve, tmp_path, path):
    save_lesson(tmp_path.parent, "secret.csv")
    assert serve()(path)[0] == 404


def test_host_and_origin(serve):
    call = serve(URL)
    assert call("/api/lessons", headers={"Host": "evil.example"})[0] == 403
    assert call("/api/lessons", headers={"Host": f"evil.example:{call.port}"})[0] == 403
    assert call("/api/lessons", headers={"Host": f"localhost:{call.port}"})[0] == 200
    for origin in ("http://evil.example", "null", "http://127.0.0.1:1"):
        assert call("/api/live/start", "POST", {"Origin": origin})[0] == 403
    assert call("/api/live")[1]["state"] == "idle"
    assert call("/api/live/start", "POST", {"Origin": f"http://127.0.0.1:{call.port}"})[0] == 200


def test_live_cycle(serve, tmp_path):
    call = serve(URL)
    assert call("/api/live/stop", "POST")[0] == 409
    assert call("/api/live/start", "POST")[0] == 200
    wait(lambda: len(call("/api/live")[1]["windows"]) == 2)
    status, body = call("/api/live/start", "POST")
    assert status == 409 and body["error"]
    d = call("/api/live")[1]
    assert d["state"] == "running" and d["source_label"] == "camera (RTSP)"
    assert d["seats"] == {"A1": "attentive"} and d["persons"] == 2
    assert d["shares"] == {"attentive": 0.5, "head_down": 0, "unknown": 0.5}
    assert d["windows"][0]["resting"] is None and d["lesson_id"] is None
    assert "s3cret" not in json.dumps(d) and "10.0.0.9" not in json.dumps(d)
    assert call("/api/live/stop", "POST")[0] == 200
    wait(lambda: call("/api/live")[1]["state"] == "idle")
    lesson = call("/api/live")[1]["lesson_id"]
    assert call(f"/api/lessons/{lesson}")[0] == 200
    # a second run gets its own file
    call("/api/live/start", "POST")
    call("/api/live/stop", "POST")
    wait(lambda: call("/api/live")[1]["state"] == "idle")
    assert call("/api/live")[1]["lesson_id"] != lesson
    assert len(list(tmp_path.glob("class_*.csv"))) == 2


def test_not_configured(serve):
    call = serve()
    assert call("/api/live")[1]["configured"] is False
    assert call("/api/live/start", "POST")[0] == 400


def test_error_is_scrubbed(serve, capsys):
    def broken(args, on_frame, should_stop):
        raise SystemExit(f"Could not open video source: {args.source}")

    def crashed(args, on_frame, should_stop):
        raise RuntimeError(f"failed {args.source}")

    for runner in (broken, crashed):
        call = serve(URL, runner)
        call("/api/live/start", "POST")
        wait(lambda: call("/api/live")[1]["state"] == "error")
        d = call("/api/live")[1]
        assert "s3cret" not in d["error"] and "camera (RTSP)" in d["error"] and d["lesson_id"] is None
    assert "s3cret" not in capsys.readouterr().out


def test_scrub_and_labels():
    odd = "rtsp://cam:p@ss/w%21rd@10.0.0.9/s"
    out = scrub(f"a {odd} b p@ss/w!rd c p@ss/w%21rd d rtsp://x:y@h/", odd)
    assert "p@ss" not in out and "x:y" not in out
    assert source_label("0") == "webcam 0"
    assert source_label("C:/Users/me/lesson.mp4") == "lesson.mp4"
    assert source_label(None) == ""


def test_blocked_read_does_not_freeze(serve):
    release = threading.Event()

    def blocked(args, on_frame, should_stop):
        release.wait(10)  # a camera read that ignores the stop request
        return 1

    call = serve(URL, blocked)
    call("/api/live/start", "POST")
    t0 = time.monotonic()
    assert call("/api/live/stop", "POST")[1]["state"] == "finishing"
    assert call("/api/live")[1]["state"] == "finishing"
    assert call("/api/lessons")[0] == 200
    assert time.monotonic() - t0 < 3
    assert call("/api/live/start", "POST")[0] == 409  # one at a time
    release.set()
    wait(lambda: call("/api/live")[1]["state"] == "idle")


def test_config(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("ATTENTION_SOURCE", URL)
    args, cfg = parse_config([])
    assert cfg.source == URL and args.port == 8765
    assert parse_config(["--source", "0"])[1].source == "0"
    with pytest.raises(SystemExit):
        parse_config(["--seats", str(tmp_path / "missing.json")])
    assert "s3cret" not in capsys.readouterr().err


def test_replay_needs_no_camera_packages(tmp_path):
    save_lesson(tmp_path, "l.csv")
    code = ("import sys; from pathlib import Path; from attention.gui.server import *; "
            f"r = Path({str(tmp_path)!r}); assert lesson_detail(r, 'l')['summary']; "
            "LiveRunner(LiveConfig()).snapshot(); "
            "assert not {'cv2', 'ultralytics', 'mediapipe', 'torch'} & set(sys.modules)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# ---------------- run.py hook ----------------

class EmptyDetector:
    def __init__(self, *a, **kw):
        pass

    def detect(self, frame, track=False):
        return FrameDetections([], [], {})


class EndlessSource:
    reads = 0

    def __init__(self, *a, **kw):
        self.is_file = False
        EndlessSource.reads = 0

    def read(self):
        EndlessSource.reads += 1
        return np.zeros((24, 40, 3), np.uint8), EndlessSource.reads / 100, 0

    def release(self):
        pass


def test_run_hook_through_the_gui_args(monkeypatch, tmp_path):
    monkeypatch.setattr(detect_mod, "SideViewDetector", EmptyDetector)
    monkeypatch.setattr(run_mod, "FrameSource", EndlessSource)
    seen = []
    args = LiveRunner(LiveConfig("0", tmp_path))._args(tmp_path / "x.csv")
    # 2 fps of a 100 fps source: stop in the middle of skipped frames
    code = run_mod.run(args, on_frame=lambda c, s: seen.append((c, s)),
                       should_stop=lambda: EndlessSource.reads >= 125)
    assert code == 0 and EndlessSource.reads == 125
    assert len(seen) == 3 and seen[0][0].persons == 0 and seen[0][1] == {}
    assert (tmp_path / "x.csv").exists() and not (tmp_path / "history").exists()


def test_stop_without_run():
    with pytest.raises(LiveConflict):
        LiveRunner(LiveConfig("0")).stop()
