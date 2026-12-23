"""AI summary button: job, saving and API with a fake model."""

import json
import threading

import pytest

from attention.gui.ai import SummaryRunner, input_hash, load_saved, saved_path
from attention.gui.live import LiveConfig, LiveRunner
from attention.gui.server import GuiServer, list_lessons, summary_facts
from test_gui import fake_runner, save_lesson, wait

import http.client

GOOD = "前を向いていた割合は平均50%でした。一方、判定できなかった割合は50%で、数値は目安です。"


@pytest.fixture
def serve(tmp_path):
    servers = []

    def make(model=lambda m: GOOD, problem=None):
        live = LiveRunner(LiveConfig("0", tmp_path), fake_runner)
        ai = SummaryRunner(summary_facts, model_fn=model, probe=lambda: problem)
        server = GuiServer(0, tmp_path, live, ai)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)

        def call(path, method="GET", headers=None):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            conn.request(method, path, headers=headers or {})
            r = conn.getresponse()
            data = json.loads(r.read())
            conn.close()
            return r.status, data

        return call

    yield make
    for s in servers:
        s.live.close(2)
        s.shutdown()
        s.server_close()


POST = "/api/lessons/l1/ai-summary"


def finish(call):
    wait(lambda: call("/api/ai")[1]["state"] != "running")
    return call("/api/ai")[1]


def test_accepted_saved_and_stale(serve, tmp_path):
    p = save_lesson(tmp_path, "l1.csv")
    call = serve()
    assert call("/api/lessons/l1")[1]["ai_summary"] is None
    assert call("/api/ai")[1] == {"state": "idle", "lesson_id": None, "elapsed_s": 0.0,
                                  "model": "qwen3:8b", "available": True, "error": None}
    status, d = call(POST, "POST")
    assert status == 202 and d["lesson_id"] == "l1"
    assert finish(call)["state"] == "done"
    s = call("/api/lessons/l1")[1]["ai_summary"]
    assert set(s) == {"text", "source", "model", "created", "note"}
    assert s["text"] == GOOD and s["source"] == "ai"
    assert sorted(x.name for x in tmp_path.iterdir()) == ["l1.ai_summary.json", "l1.csv"]
    assert [x["id"] for x in list_lessons(tmp_path)] == ["l1"]
    p.with_suffix(".events.csv").write_text("t_seconds,label\n5,x\n", encoding="utf-8")
    assert call("/api/lessons/l1")[1]["ai_summary"] is None


def test_rejected_twice_falls_back(serve, tmp_path):
    save_lesson(tmp_path, "l1.csv")
    calls = []

    def bad(messages):
        calls.append(messages)
        return "生徒の99%が集中していました。"

    call = serve(bad)
    call(POST, "POST")
    assert finish(call)["state"] == "done"
    s = call("/api/lessons/l1")[1]["ai_summary"]
    assert s["source"] == "template" and s["note"] and "判定できなかった割合は50%" in s["text"]
    assert len(calls) == 2 and "99" in calls[1][1]["content"]


def test_unavailable_saves_nothing(serve, tmp_path):
    save_lesson(tmp_path, "l1.csv")
    call = serve(problem="Ollama is not running")
    assert call("/api/ai")[1]["available"] is False
    call(POST, "POST")
    d = finish(call)
    assert d["state"] == "error" and "Ollama" in d["error"]

    def down(messages):
        raise ConnectionRefusedError("x")

    call = serve(down)
    call(POST, "POST")
    assert finish(call)["state"] == "error"
    assert not saved_path(tmp_path / "l1.csv").exists()


def test_conflicts_and_guards(serve, tmp_path):
    save_lesson(tmp_path, "l1.csv")
    release = threading.Event()

    def slow(messages):
        release.wait(10)
        return GOOD

    call = serve(slow)
    assert call("/api/lessons/nope/ai-summary", "POST")[0] == 404
    assert call("/api/lessons/..%2Fl1/ai-summary", "POST")[0] == 404
    assert call(POST, "POST", {"Origin": "http://evil.example"})[0] == 403
    assert call(POST, "POST", {"Host": "evil.example"})[0] == 403
    assert call(POST, "POST")[0] == 202
    assert call(POST, "POST")[0] == 409
    assert call("/api/live/start", "POST")[0] == 409
    release.set()
    finish(call)
    assert call("/api/live/start", "POST")[0] == 200
    assert call(POST, "POST")[0] == 409
    call("/api/live/stop", "POST")
    wait(lambda: call("/api/live")[1]["state"] == "idle")
    assert call(POST, "POST")[0] == 202
    finish(call)


def test_broken_saved_file_is_ignored(tmp_path):
    p = save_lesson(tmp_path, "l1.csv")
    saved_path(p).write_text("{", encoding="utf-8")
    assert load_saved(p) is None
    saved_path(p).write_text(json.dumps({"input_hash": input_hash(p), "source": "ai"}), encoding="utf-8")
    assert load_saved(p) is None


@pytest.mark.parametrize("host", ["http://10.0.0.5:11434", "https://ollama.example",
                                  "http://127.0.0.1@evil.example", "http://127.0.0.1.evil.example"])
def test_only_loopback(host):
    with pytest.raises(ValueError):
        SummaryRunner(summary_facts, host=host)
