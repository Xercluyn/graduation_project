"""Per-phase report, local lesson history and the checked Japanese summary (workstream 3)."""

import json
import urllib.error

import pytest

from attention.classifier import State
from attention.classlevel import history as hist
from attention.classlevel import summary as sm
from attention.classlevel.aggregate import (
    BehaviourWindowRow, GroupWindowRow, WindowRow, write_csv, write_group_csv,
)
from attention.classlevel.report import (
    PHASE_FIELDS, phase_bounds, phase_summary, write_phases_csv,
)

SUB0 = {"writing": 0.1, "resting": 0.05, "laptop_active": 0.2, "laptop_passive": 0.05}


def rows_from(att, window=60.0, subs=True):
    """One WindowRow per value of `att`; head_down 0.2, unknown = rest."""
    out = []
    for i, a in enumerate(att):
        hd = 0.2
        shares = {State.ATTENTIVE: a, State.HEAD_DOWN: hd, State.DISTRACTED: 0.0,
                  State.UNKNOWN: max(0.0, 1 - a - hd)}
        out.append(WindowRow(i * window, (i + 1) * window, 6, 10.0, shares,
                             dict(SUB0) if subs else {k: None for k in SUB0}))
    return out


def brow(start, part, judged=10, end=None):
    return BehaviourWindowRow(start, end if end is not None else start + 60, "A1", 6, 6, judged, part,
                              0.5, 0.3, 0.0, 0.0, 1.0, 0.1)


# ---------------- phases ----------------

def test_phase_bounds_start_phase_and_split():
    rows = rows_from([0.5] * 10)
    b = phase_bounds(rows, [(120, "lecture"), (300, "group work")])
    assert b == [("start", 0, 120), ("lecture", 120, 300), ("group work", 300, 600)]
    assert phase_bounds(rows, [(0, "intro")]) == [("intro", 0, 600)]
    assert phase_bounds(rows, []) == [("start", 0, 600)]


def test_phase_summary_overlap_weighted():
    rows = rows_from([1.0, 0.0, 0.0])  # 0-60 all attentive
    ph = phase_summary(rows, [(30, "b")])
    assert [p["phase"] for p in ph] == ["start", "b"]
    assert ph[0]["attentive"] == pytest.approx(1.0)  # 0-30 inside the first window
    assert ph[1]["attentive"] == pytest.approx(30 / 150)  # 30 s of 1.0 over 150 s
    assert ph[1]["writing"] == pytest.approx(0.1)
    assert ph[0]["participation"] is None


def test_phase_summary_old_csv_and_participation(tmp_path):
    rows = rows_from([0.5, 0.5], subs=False)
    ph = phase_summary(rows, [(60, "x")], [brow(0, 0.2), brow(60, 0.8)])
    assert ph[0]["writing"] is None
    assert ph[0]["participation"] == pytest.approx(0.2)
    assert ph[1]["participation"] == pytest.approx(0.8)
    out = tmp_path / "p.csv"
    write_phases_csv(ph, out)
    head = out.read_text(encoding="utf-8").splitlines()[0].split(",")
    assert tuple(head) == PHASE_FIELDS


# ---------------- history ----------------

def write_lesson(tmp_path, name, att, events=None):
    p = tmp_path / f"{name}.class.csv"
    write_csv(rows_from(att), p)
    if events:
        p.with_suffix(".events.csv").write_text(events, encoding="utf-8")
    return p


def test_history_add_is_idempotent(tmp_path):
    h = tmp_path / "h.csv"
    p = write_lesson(tmp_path, "l1", [0.5, 0.7], "60,group work\n")
    hist.add_lesson(p, h, date="2026-12-14")
    hist.add_lesson(p, h, date="2026-12-14")
    rows = hist.read_history(h)
    assert len(rows) == 1
    r = rows[0]
    assert r["lesson_id"] == "l1" and r["week"] == "2026-W51"
    assert float(r["attentive"]) == pytest.approx(0.6)
    assert float(r["writing"]) == pytest.approx(0.1)
    assert json.loads(r["phases"]) == {"start": 0.5, "group work": 0.7}
    assert r["thresholds_hash"] == "default"
    write_csv(rows_from([0.9, 0.9]), p)  # re-run replaces the row
    hist.add_lesson(p, h, date="2026-12-14")
    rows = hist.read_history(h)
    assert len(rows) == 1 and float(rows[0]["attentive"]) == pytest.approx(0.9)


def test_history_layout_and_thresholds_markers(tmp_path):
    h = tmp_path / "h.csv"
    g = tmp_path / "groups.json"
    g.write_text(json.dumps({"layout_id": "L2"}), encoding="utf-8")
    t = tmp_path / "thr.json"
    t.write_text("{}", encoding="utf-8")
    hist.add_lesson(write_lesson(tmp_path, "a", [0.5]), h, date="2026-12-01")
    hist.add_lesson(write_lesson(tmp_path, "b", [0.5]), h, date="2026-12-02")
    hist.add_lesson(write_lesson(tmp_path, "c", [0.5]), h, date="2026-12-08", groups_json=g)
    hist.add_lesson(write_lesson(tmp_path, "d", [0.5]), h, date="2026-12-09", groups_json=g, thresholds=t)
    rows = hist.read_history(h)
    assert [r["lesson_id"] for r in rows] == ["a", "b", "c", "d"]
    assert hist.change_points(rows) == [(2, "layout changed"), (3, "thresholds changed")]
    weeks = hist.weekly_means(rows, "attentive")
    assert [w for w, _ in weeks] == ["2026-W49", "2026-W50"]
    out = tmp_path / "trend.png"
    hist.plot_trend(rows, out)
    assert out.stat().st_size > 0
    assert hist.set_summary_path("d", "x.md", h)
    assert hist.read_history(h)[-1]["summary_path"] == "x.md"


# ---------------- summary: facts and template ----------------

def groups_rows():
    return [GroupWindowRow(0, 60, "A", 6, 30, {"attentive": 0.8}, None, None),
            GroupWindowRow(0, 60, "B", 6, 30, {"attentive": 0.4}, None, None)]


def lesson_facts(**kw):
    # 30 min in 60-s windows: high first 10 min, drop, partial recovery
    att = [0.7] * 10 + [0.3] * 10 + [0.5] * 10
    history = [{"lesson_id": "old", "date": "2026-12-01", "attentive": "0.4000", "thresholds_hash": "default"}]
    args = dict(events=[(600, "group work")], group_rows=groups_rows(),
                behaviour_rows=[brow(0, 0.6)], history_rows=history, lesson="l",
                lesson_date="2026-12-09", tuned=False, bin_seconds=300, thresholds_hash="default")
    args.update(kw)
    return sm.build_facts(rows_from(att), **args)


def test_facts():
    f = lesson_facts()
    assert f["duration_min"] == 30
    assert f["shares_pct"]["attentive"] == 50
    assert f["coverage_pct"] == 70  # unknown = 0.3 on average
    assert f["peak"] == {"start_min": 0, "end_min": 5, "pct": 70}
    # the 70% -> 30% step is the start of "group work": not reported as a drop (phase boundary)
    assert "drop" not in f
    assert f["phases"] == [{"label": "start", "start_min": 0, "attentive_pct": 70},
                           {"label": "group work", "start_min": 10, "attentive_pct": 40}]
    assert f["groups_pct"] == {"A": 80, "B": 40}
    assert f["history"] == {"n": 1, "mean_pct": 40, "diff_points": 10}
    assert f["participation_pct"] == 60


def test_template_contains_numbers_and_passes_own_checks():
    fs = sm.findings_from(lesson_facts())
    text = sm.template_text(fs)
    for n in ("30", "70", "50", "40", "80", "10", "60"):
        assert n in text
    assert "グループA" in text and "グループB" in text
    assert "40ポイント" not in text and "10ポイント上昇" in text
    assert "調整前" in text
    assert sm.check(text, fs) == []


def test_template_old_csv_and_tuned():
    f = sm.build_facts(rows_from([0.5, 0.5], subs=False), tuned=True, lesson="x")
    fs = sm.findings_from(f)
    text = sm.template_text(fs)
    assert "筆記" not in text and "調整前" not in text
    assert sm.check(text, fs) == []


# ---------------- summary: checks ----------------

@pytest.fixture
def fs():
    return sm.findings_from(lesson_facts())


def test_check_number_mismatch(fs):
    bad = sm.template_text(fs).replace("約30分", "約31分")
    assert any("数値" in x for x in sm.check(bad, fs))


def test_check_full_width_digits_ok(fs):
    text = sm.template_text(fs).translate(str.maketrans("0123456789%", "０１２３４５６７８９％"))
    assert sm.check(text, fs) == []


def test_check_wrong_direction(fs):
    bad = sm.template_text(fs).replace("10ポイント上昇", "10ポイント低下")
    assert any("向き" in x for x in sm.check(bad, fs))
    fs2 = sm.findings_from(lesson_facts(events=[]))  # no events: drop measured over the whole lesson
    bad2 = sm.template_text(fs2).replace("40ポイント低下", "40ポイント上昇")
    assert any("向き" in x for x in sm.check(bad2, fs2))


def test_check_causal_word(fs):
    bad = sm.template_text(fs).replace("グループ別では、", "グループワークのため、グループ別では、")
    assert any("因果" in x for x in sm.check(bad, fs))


def test_check_missing_finding(fs):
    text = sm.template_text(fs)
    groups = next(f.text for f in fs if f.id == "groups")
    assert any("groups" in x for x in sm.check(text.replace(groups, ""), fs))


def test_check_unknown_group_letter(fs):
    bad = sm.template_text(fs).replace("グループB", "グループC")
    assert any("グループ名" in x for x in sm.check(bad, fs))


# ---------------- summary: model + fallback ----------------

def test_summarise_accepts_good_rewrite(fs):
    good = sm.template_document(fs).replace("でした。", "です。")
    seen = []
    r = sm.summarise(fs, lambda m: seen.append(m) or good)
    assert r["source"] == "ai" and r["text"] == good
    assert r["headline"] and r["body"]
    assert len(seen) == 1
    assert [m["role"] for m in seen[0]] == ["system", "user"]
    assert sm.template_document(fs) in seen[0][1]["content"]  # only the template's facts are sent


def test_summarise_retries_then_accepts(fs):
    good = sm.template_document(fs)
    replies = iter(["原因は不明ですが 99%", good])
    calls = []

    def model(msgs):
        calls.append(msgs)
        return next(replies)
    r = sm.summarise(fs, model)
    assert r["source"] == "ai"
    assert len(r["attempts"]) == 2 and r["attempts"][0]["failures"]
    assert "前回の出力には次の問題" in calls[1][1]["content"]


def test_summarise_falls_back_after_two_failures(fs):
    r = sm.summarise(fs, lambda m: "授業は良かったです。")
    assert r["source"] == "template" and r["text"] == sm.template_document(fs)
    assert "twice" in r["note"]


def test_summarise_connection_error(fs):
    def down(m):
        raise urllib.error.URLError("connection refused")
    r = sm.summarise(fs, down)
    assert r["source"] == "template" and "not reachable" in r["note"]


def test_main_writes_outputs(tmp_path):
    p = write_lesson(tmp_path, "m", [0.7] * 10 + [0.3] * 10, "300,quiz\n")
    write_group_csv([GroupWindowRow(0, 60, "A", 6, 30, {k: 0.0 for k in
                                                         ("attentive", "head_down", "writing", "resting",
                                                          "unknown", "laptop_active", "laptop_passive")},
                                    None, None)], p.with_suffix(".groups.csv"))
    h = tmp_path / "h.csv"
    hist.add_lesson(p, h, date="2026-12-09")
    tmpl_holder = {}

    def model(msgs):
        tmpl_holder["user"] = msgs[1]["content"]
        return msgs[1]["content"].split("元の文章:\n")[1].split("\n\n必ず含める")[0]
    rc = sm.main([str(p), "--backend", "local", "--history", str(h)], model_fn=model)
    assert rc == 0
    md = p.with_suffix(".summary.md").read_text(encoding="utf-8")
    assert "AI-written, numbers verified" in md and "| 前を向いていた | 50% |" in md
    head_line = md.split("\n")[4]
    assert head_line.startswith("**") and head_line.endswith("**")  # bold headline
    data = json.loads(p.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert data["source"] == "ai" and data["fallback"] is False and data["model"] == sm.DEFAULT_MODEL
    assert "「quiz」" in data["template"]
    assert hist.read_history(h)[0]["summary_path"].endswith(".summary.md")
    rc = sm.main([str(p), "--history", str(h)])
    assert rc == 0
    assert "_template_" in p.with_suffix(".summary.md").read_text(encoding="utf-8")


# ---------------- summary: headline, in-phase drop, evaluative words, caveats ----------------

def test_drop_never_spans_a_phase_boundary():
    # lecture 0-20 min: 70% then a smaller in-phase dip to 55%; group work from 20 min at 20%
    att = [0.7] * 10 + [0.55] * 10 + [0.2] * 10
    f = sm.build_facts(rows_from(att), events=[(0, "講義"), (1200, "グループワーク")], lesson="x")
    assert f["drop"]["phase"] == "講義" and f["drop"]["points"] == 15
    assert (f["drop"]["from_min"], f["drop"]["to_min"]) == (5, 10)
    text = sm.template_text(sm.findings_from(f))
    assert "「講義」の中で最も大きく下がった" in text and "50ポイント" not in text


def test_short_tail_bins_are_ignored():
    # phase "b" starts at 7 min: the 5-7 min tail of "start" is only 2 of 5 min and is dropped
    att = [0.6] * 7 + [0.1] * 23
    f = sm.build_facts(rows_from(att), events=[(420, "b")], lesson="x")
    starts = [f["peak"]["start_min"]] + ([f["drop"]["from_min"]] if "drop" in f else [])
    assert 5 not in starts


def test_template_has_headline_and_paragraphs(fs):
    doc = sm.template_document(fs, "見出しです。")
    head, body = sm.split_headline(doc)
    assert head == "見出しです。" and body.count("\n\n") >= 2
    assert sm.check(sm.template_document(fs), fs, require_headline=True) == []


def test_headline_text_uses_fact_numbers():
    f = lesson_facts()
    h = sm.headline_text(f)
    assert "50%" in h and "10ポイント上昇" in h
    fs = sm.findings_from(f)
    assert sm.check(h + "\n\n" + sm.template_body(fs), fs, require_headline=True) == []


def test_missing_headline_fails(fs):
    one_block = sm.template_text(fs)
    assert any("見出し" in x for x in sm.check(one_block, fs, require_headline=True))


def test_reorganised_rewrite_passes(fs):
    # paragraphs reordered, markdown-bold headline: all numbers, letters, labels and caveats kept
    head, body = sm.split_headline(sm.template_document(fs))
    paras = body.split("\n\n")
    reordered = "**" + head + "**\n\n" + "\n\n".join([paras[1], paras[0], *paras[2:]])
    r = sm.summarise(fs, lambda m: reordered)
    assert r["source"] == "ai" and r["headline"] == head and r["attempts"][0]["failures"] == []


def test_evaluative_word_fails(fs):
    bad = sm.template_document(fs).replace("でした。", "で、良好でした。", 1)
    assert any("評価" in x for x in sm.check(bad, fs, require_headline=True))


def test_missing_caveat_fails(fs):
    bad = sm.template_document(fs).replace("判定のしきい値はまだ調整前です。", "")
    assert any("limitations" in x for x in sm.check(bad, fs, require_headline=True))


def test_missing_phase_label_fails(fs):
    bad = sm.template_document(fs).replace("「group work」", "「後半」")
    assert any("phase" in x for x in sm.check(bad, fs, require_headline=True))
