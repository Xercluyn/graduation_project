from pathlib import Path

import pytest

from attention.classifier import State
from attention.classlevel.protocol_events import default_out, main, protocol_events
from attention.classlevel.report import load_events
from attention.evaluation import BACK_VIEW_PROTOCOL, PROTOCOLS, Step
from attention.recording import SessionRecord


def make_record(steps, start=12.5) -> SessionRecord:
    return SessionRecord(video="s.mp4", fps=10.0, resolution=(640, 480),
                         protocol_steps=list(steps), protocol_start=start)


def test_back_view_protocol_shape():
    assert PROTOCOLS["back"] is BACK_VIEW_PROTOCOL
    tags = {s.tag for s in BACK_VIEW_PROTOCOL}
    assert {"writing", "resting", "laptop_active", "laptop_passive", "turned", "standing"} <= tags
    assert all(s.expected != State.DISTRACTED for s in BACK_VIEW_PROTOCOL)  # never produced in back view
    # resting needs >= sleep_pose_seconds (30 s), passive >= passive_minutes (2 min)
    by_tag = {s.tag: s for s in BACK_VIEW_PROTOCOL}
    assert by_tag["resting"].seconds >= 30 + 10
    assert by_tag["laptop_passive"].seconds >= 120


def test_events_use_tags_and_cumulative_times():
    steps = [Step("look", State.ATTENTIVE, 20, "attentive"), Step("write", State.HEAD_DOWN, 15, "writing")]
    assert protocol_events(make_record(steps)) == [
        (12.5, "1 attentive"), (32.5, "2 writing"), (47.5, "protocol end")]


def test_old_recording_without_tags_uses_instruction():
    steps = [Step("Look at the screen", State.ATTENTIVE, 10)]
    assert protocol_events(make_record(steps, start=3.0))[0] == (3.0, "1 Look at the screen")


def test_no_protocol_is_an_error():
    with pytest.raises(ValueError):
        protocol_events(make_record([], start=None))


def test_tags_round_trip_and_cli_output_loads(tmp_path: Path):
    json_path = tmp_path / "session_x.protocol.json"
    make_record(BACK_VIEW_PROTOCOL).save(json_path)
    assert SessionRecord.load(json_path).protocol_steps == list(BACK_VIEW_PROTOCOL)
    main([str(json_path)])
    out = default_out(json_path)
    assert out.name == "session_x.events.csv"
    events = load_events(out)
    assert len(events) == len(BACK_VIEW_PROTOCOL) + 1
    assert events[-1][0] == pytest.approx(12.5 + sum(s.seconds for s in BACK_VIEW_PROTOCOL))
