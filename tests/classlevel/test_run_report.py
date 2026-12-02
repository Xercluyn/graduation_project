import pytest

from attention.classifier import State
from attention.classlevel.aggregate import WindowRow, read_csv, write_csv
from attention.classlevel.report import load_events, main as report_main, overall_share
from attention.classlevel.run import default_out, sample_due
from attention.live import is_stream_url


# ---------- stream URLs ----------

@pytest.mark.parametrize("src", [
    "rtsp://user:pass@192.168.1.20:554/stream1", "RTSP://cam/stream2", "rtsps://cam/x",
    "http://cam/video", "https://cam/video", "  rtsp://cam/s",
])
def test_is_stream_url_true(src):
    assert is_stream_url(src)


@pytest.mark.parametrize("src", ["0", "1", "runs/session.mp4", r"C:\videos\rtsp_test.mp4", "rtsp.mp4"])
def test_is_stream_url_false(src):
    assert not is_stream_url(src)


def test_default_out(tmp_path):
    assert default_out("lesson.mp4").name == "lesson.class.csv"
    assert default_out("0").parent.name == "runs"
    assert default_out("rtsp://cam/stream1").name.startswith("class_")


# ---------- frame sampling ----------

def processed_times(times, fps):
    out, next_t = [], None
    for t in times:
        due, next_t = sample_due(t, next_t, fps)
        if due:
            out.append(t)
    return out


def test_sample_due_30fps_to_2fps():
    times = [i / 30 for i in range(300)]  # 10 s
    got = processed_times(times, 2.0)
    assert len(got) == 20
    assert got[0] == 0.0
    assert all(abs(b - a - 0.5) < 1 / 30 + 1e-9 for a, b in zip(got, got[1:]))


def test_sample_due_zero_fps_processes_everything():
    times = [0.0, 0.1, 0.2]
    assert processed_times(times, 0) == times


def test_sample_due_resyncs_when_behind():
    # live source stalls for 5 s: one frame processed, no burst of catch-up frames
    got = processed_times([0.0, 0.5, 5.5, 5.6, 5.7, 6.0], 2.0)
    assert got == [0.0, 0.5, 5.5, 6.0]


# ---------- events ----------

def test_load_events_header_sorting_comments(tmp_path):
    p = tmp_path / "events.csv"
    p.write_text("t_seconds,label\n600,exercise start\n# note\n\n120,quiz, part 1\n", encoding="utf-8")
    assert load_events(p) == [(120.0, "quiz, part 1"), (600.0, "exercise start")]


def test_load_events_rejects_bad_time(tmp_path):
    p = tmp_path / "events.csv"
    p.write_text("0,start\nten,oops\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_events(p)


# ---------- report ----------

def rows():
    def shares(a, h, d, u):
        return {State.ATTENTIVE: a, State.HEAD_DOWN: h, State.DISTRACTED: d, State.UNKNOWN: u}
    return [
        WindowRow(0.0, 10.0, 20, 30.0, shares(0.6, 0.1, 0.1, 0.2)),
        WindowRow(10.0, 20.0, 20, 31.0, shares(0.2, 0.3, 0.1, 0.4)),
        WindowRow(20.0, 25.0, 10, 29.0, shares(0.5, 0.1, 0.0, 0.4)),
    ]


def test_overall_share_is_duration_weighted():
    assert overall_share(rows()) == pytest.approx((0.6 * 10 + 0.2 * 10 + 0.5 * 5) / 25)


def test_report_writes_png(tmp_path):
    csv_path = tmp_path / "lesson.class.csv"
    write_csv(rows(), csv_path)
    assert len(read_csv(csv_path)) == 3
    events = tmp_path / "events.csv"
    events.write_text("5,lecture\n15,exercise\n", encoding="utf-8")
    out = tmp_path / "plot.png"
    assert report_main([str(csv_path), "--events", str(events), "--out", str(out)]) == 0
    assert out.exists() and out.stat().st_size > 1000
