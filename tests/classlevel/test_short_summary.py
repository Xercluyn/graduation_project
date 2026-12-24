"""Short summary: fixed text, checks and fallback."""

import pytest

from attention.classlevel.summary import check_short, short_findings, summarise_short, template_text

BASE = {"shares_pct": {"attentive": 12, "head_down": 4, "unknown": 80}}
DROP = {**BASE, "drop": {"from_min": 0, "from_end_min": 5, "to_min": 5, "to_end_min": 10,
                         "from_pct": 20, "to_pct": 9, "points": 11}}
PEAK = {**BASE, "peak": {"start_min": 10, "end_min": 15, "pct": 25}}
PHASE = {**DROP, "drop": {**DROP["drop"], "phase": "1 講義"}}
SAME = {"shares_pct": {"attentive": 50, "head_down": 0, "unknown": 50}}

D = "0〜5分から5〜10分にかけて20%から9%へ11ポイント低下しました。"
OK = f"前を向いていた割合は平均12%で、開始{D}判定できなかった割合は80%で、数値は目安です。"


@pytest.mark.parametrize("facts", [BASE, DROP, PEAK, PHASE, SAME])
def test_template_passes_and_states_unjudged(facts):
    f = short_findings(facts)
    text = template_text(f)
    assert check_short(text, f) == []
    assert f"判定できなかった割合は{facts['shares_pct']['unknown']}%" in text
    assert "判定できた" not in text


def test_good_rewrite():
    assert check_short(OK, short_findings(DROP)) == []


@pytest.mark.parametrize("text", [
    OK.replace("判定できなかった割合は80%で、", ""),  # cannot-judge share dropped
    OK.replace("80%", "12%", 1).replace("平均12%", "平均80%"),  # swapped meaning
    OK.replace("平均12%", "平均80%").replace("割合は80%で、数値", "割合は12%で、数値"),
    OK.replace("20%から9%", "9%から20%"),
    OK.replace("0〜5分から5〜10分", "5〜10分から0〜5分"),
    OK.replace("低下", "上昇"),
    OK.replace("平均12%", "平均13%"),
    OK.replace("判定できなかった割合は80%", "判定できた割合は80%"),
    OK.replace("数値は目安です", "生徒は集中していました"),
    OK.replace("数値は目安です", "席A1の数値は目安です"),
    OK.replace("しました。判定", "したため、判定"),
    OK.replace("。", "。\n"),
    "# " + OK,
    OK + "以上です。追加の文です。",
])
def test_bad_rewrites(text):
    assert text != OK
    assert check_short(text, short_findings(DROP))


def test_change_invented_without_a_drop():
    assert check_short("前を向いていた割合は平均12%で、低下しました。判定できなかった割合は80%で、数値は目安です。",
                       short_findings(BASE))


def test_retry_then_ai_and_fallback():
    replies = iter(["だめ", OK])
    r = summarise_short(DROP, lambda m: next(replies))
    assert r["source"] == "ai" and r["text"] == OK and len(r["attempts"]) == 2
    r = summarise_short(DROP, lambda m: "")
    assert r["source"] == "template" and "80%" in r["text"] and r["note"]


def test_unreachable_model_raises():
    def down(m):
        raise ConnectionRefusedError

    with pytest.raises(OSError):
        summarise_short(DROP, down)
