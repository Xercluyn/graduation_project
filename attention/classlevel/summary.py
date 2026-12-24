"""Trustworthy Japanese summary of one lesson, from the computed numbers only (never the video).

    python -m attention.classlevel.summary runs/lesson.class.csv [--backend template|local]
        [--model qwen3:8b] [--tuned] [--history runs/history/history.csv]

Pipeline (docs/ai-daily-summary.md):
  1. fact sheet: deterministic numbers from the lesson CSVs (class, and when present the sibling
     `.groups.csv`, `.behaviour.csv`, `.events.csv`, plus the local history)
  2. template: a deterministic headline, then one fixed Japanese sentence per finding grouped into
     short paragraphs (overall / time course and phases / groups / caveats); always faithful,
     always available
  3. optional local rewrite (`--backend local`): Ollama on this laptop (http://127.0.0.1:11434),
     free, nothing leaves the machine. Only numbers, phase labels and group letters are sent,
     never names or student ids. The model may reorganise: a one-sentence headline, then 2-4
     short paragraphs, merging and reordering sentences.
  4. checks on the rewrite: every number and group letter must come from the template, direction
     words must match the sign of each change, no causal or evaluative wording, every phase label
     and caveat kept, no finding missing, a headline line present. On failure the model is asked
     once more with the reasons, then the template is used.

With lesson events, the biggest drop is measured only inside a phase (time bins are split at
phase starts and never cross a boundary), so the expected change when, e.g., group work starts
is not reported as a drop.

Outputs `<lesson>.class.summary.md` (the summary, labelled "AI-written, numbers verified" or
"template", then a numbers table) and `<lesson>.class.summary.json` (facts, findings, backend,
model, check results, fallback flag).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from ..classifier import State
from .aggregate import read_behaviour_csv, read_csv, read_group_csv
from .episodes import SUBS

DEFAULT_MODEL = "qwen3:8b"
DEFAULT_HOST = "http://127.0.0.1:11434"
UP_WORDS = ("上昇", "増加", "上が", "高くな", "高まっ", "伸び", "増え")
DOWN_WORDS = ("低下", "減少", "下降", "下が", "低くな", "落ち", "減っ")
CAUSAL = ("ので", "ため", "なぜなら", "原因", "影響", "によって", "によるもの", "せいで", "おかげ",
          "からだ", "からです", "だから", "ですから", "理由")
EVALUATIVE = ("良好", "悪い", "問題", "優秀", "不十分", "素晴らしい", "心配", "良かった", "よかった")
THEMES = ("overall", "time", "groups", "caveat")  # paragraph order
HEADLINE_MAX = 90  # characters
LETTER = re.compile(r"(?<![A-Za-z])([A-Z])(?![A-Za-z])")
NUMBER = re.compile(r"\d+(?:\.\d+)?")

ModelFn = Callable[[list[dict]], str]


def pct(x: float) -> int:
    """Share 0..1 -> whole percent, half up (no banker's rounding)."""
    return int(math.floor(100 * x + 0.5))


def norm(text: str) -> str:
    """NFKC (full-width digits/％ -> ASCII), and drop thousands separators."""
    t = unicodedata.normalize("NFKC", text)
    return re.sub(r"(?<=\d),(?=\d)", "", t)


def numbers_in(text: str) -> list[str]:
    return [n.rstrip("0").rstrip(".") if "." in n else n for n in NUMBER.findall(norm(text))]


def letters_in(text: str) -> set[str]:
    return set(LETTER.findall(norm(text)))


@dataclass
class Finding:
    id: str
    text: str
    numbers: list[str] = field(default_factory=list)  # key numbers that must appear
    letters: list[str] = field(default_factory=list)  # key group letters that must appear
    change: int | None = None  # signed change in points (for direction checks)
    phrases: list[tuple[str, ...]] = field(default_factory=list)  # each: one of these must appear
    theme: str = "overall"  # paragraph (THEMES)


# ---------------- fact sheet ----------------

def _weighted(rows, value) -> float:
    w = [max(r.end - r.start, 0.0) for r in rows]
    tot = sum(w)
    vals = [value(r) for r in rows]
    if tot <= 0:
        return sum(vals) / len(vals) if vals else 0.0
    return sum(a * b for a, b in zip(w, vals)) / tot


def time_bins(rows, size: float) -> list[tuple[float, float]]:
    """(bin start, duration-weighted attentive share) per bin of `size` seconds, in time order."""
    acc: dict[int, list[float]] = {}
    for r in rows:
        k = int(math.floor(r.start / size))
        a = acc.setdefault(k, [0.0, 0.0])
        w = max(r.end - r.start, 0.0)
        a[0] += w * r.shares.get(State.ATTENTIVE, 0.0)
        a[1] += w
    return [(k * size, a[0] / a[1]) for k, a in sorted(acc.items()) if a[1] > 0]


def phase_bins(rows, size: float, bounds) -> list[tuple[int, str, float, float, float]]:
    """(phase index, label, bin start, bin end, attentive share) for bins of `size` seconds that
    restart at every phase start, so no bin crosses a phase boundary. Bins shorter than half of
    `size` (the tail of a phase) or without data are dropped."""
    out = []
    for i, (label, ps, pe) in enumerate(bounds):
        b = ps
        while b < pe:
            be = min(b + size, pe)
            num = den = 0.0
            for r in rows:
                w = max(0.0, min(r.end, be) - max(r.start, b))
                num += w * r.shares.get(State.ATTENTIVE, 0.0)
                den += w
            if be - b >= size / 2 and den > 0:
                out.append((i, label, b, be, num / den))
            b = be
    return out


def build_facts(class_rows, events=(), group_rows=(), behaviour_rows=(), history_rows=(),
                lesson: str = "", lesson_date: str | None = None, tuned: bool = False,
                bin_seconds: float = 300.0, thresholds_hash: str | None = None) -> dict:
    """Deterministic fact sheet (all shares as whole percents)."""
    from .report import has_subs, overall_sub, phase_summary

    if not class_rows:
        raise ValueError("no class rows")
    t0 = min(r.start for r in class_rows)
    t1 = max(r.end for r in class_rows)
    att = _weighted(class_rows, lambda r: r.shares.get(State.ATTENTIVE, 0.0))
    unk = _weighted(class_rows, lambda r: r.shares.get(State.UNKNOWN, 0.0))
    hd = _weighted(class_rows, lambda r: r.shares.get(State.HEAD_DOWN, 0.0))
    judged = 1 - unk
    facts: dict = {
        "lesson_id": lesson,
        "date": lesson_date,
        "duration_min": int(round((t1 - t0) / 60)),
        "coverage_pct": pct(judged),
        "shares_pct": {"attentive": pct(att), "head_down": pct(hd), "unknown": pct(unk)},
        "attentive_of_judged_pct": pct(att / judged) if judged > 0 else None,
        "subs_measured": has_subs(class_rows),
        "tuned": tuned,
    }
    if facts["subs_measured"]:
        for x in SUBS:
            facts["shares_pct"][x] = pct(overall_sub(class_rows, x) or 0.0)

    psum = pw = 0.0
    for r in behaviour_rows:
        if r.participation is not None and r.judged:
            psum += r.participation * r.judged
            pw += r.judged
    facts["participation_pct"] = pct(psum / pw) if pw else None

    size = max(bin_seconds, max((r.end - r.start for r in class_rows), default=bin_seconds))
    bin_min = int(round(size / 60))
    facts["bin_min"] = bin_min
    if events:
        from .report import phase_bounds
        # (phase index, phase label, start, end, pct); no bin crosses a phase start
        bins = [(i, lab, s, e, pct(v)) for i, lab, s, e, v in phase_bins(class_rows, size,
                                                                       phase_bounds(class_rows, list(events)))]
    else:
        bins = [(0, None, s, s + size, pct(v)) for s, v in time_bins(class_rows, size)]
    if len(bins) >= 2:
        _, _, s, e, v = max(bins, key=lambda b: (b[4], -b[2]))
        facts["peak"] = {"start_min": int(s // 60), "end_min": int(e // 60), "pct": v}
        drops = [(bins[i][4] - bins[i + 1][4], i) for i in range(len(bins) - 1)
                 if bins[i][0] == bins[i + 1][0]]  # same phase only
        if drops:
            d, i = max(drops, key=lambda x: (x[0], -x[1]))
            if d >= 1:
                a, b = bins[i], bins[i + 1]
                facts["drop"] = {"from_min": int(a[2] // 60), "from_end_min": int(a[3] // 60),
                                 "to_min": int(b[2] // 60), "to_end_min": int(b[3] // 60),
                                 "from_pct": a[4], "to_pct": b[4], "points": d}
                if events:
                    facts["drop"]["phase"] = a[1]

    if events:
        facts["phases"] = [
            {"label": p["phase"], "start_min": int(p["start"] // 60), "attentive_pct": pct(p["attentive"])}
            for p in phase_summary(class_rows, list(events))]

    gsum: dict[str, list[float]] = {}
    for r in group_rows:
        a = gsum.setdefault(r.group, [0.0, 0.0])
        a[0] += r.shares.get("attentive", 0.0) * r.present
        a[1] += r.present
    groups = {g: pct(a[0] / a[1]) for g, a in gsum.items() if a[1] > 0}
    if groups:
        facts["groups_pct"] = dict(sorted(groups.items()))

    prev = [h for h in history_rows if h.get("lesson_id") != lesson and h.get("attentive")
            and (lesson_date is None or h.get("date", "") <= lesson_date)]
    if prev:
        mean = sum(float(h["attentive"]) for h in prev) / len(prev)
        facts["history"] = {"n": len(prev), "mean_pct": pct(mean),
                            "diff_points": pct(att) - pct(mean)}
        if thresholds_hash and any(h.get("thresholds_hash") != thresholds_hash for h in prev):
            facts["history"]["mixed_thresholds"] = True
    return facts


# ---------------- template ----------------

def findings_from(facts: dict) -> list[Finding]:
    f: list[Finding] = []
    s = facts["shares_pct"]
    D, C = facts["duration_min"], facts["coverage_pct"]
    f.append(Finding("overview", f"授業時間は約{D}分で、生徒の様子を判定できた割合は{C}%でした。", [str(D), str(C)]))
    A, J = s["attentive"], facts["attentive_of_judged_pct"]
    if J is not None:
        f.append(Finding("attention", f"前（先生・黒板）を向いていた割合は平均{A}%で、判定できた時間に限ると{J}%でした。",
                         [str(A), str(J)]))
    else:
        f.append(Finding("attention", f"前（先生・黒板）を向いていた割合は平均{A}%でした。", [str(A)]))
    H, U = s["head_down"], s["unknown"]
    if facts["subs_measured"]:
        W, R, LA, LP = s["writing"], s["resting"], s["laptop_active"], s["laptop_passive"]
        f.append(Finding("head_down", f"下を向いていた割合は{H}%で、そのうち筆記が{W}%、休息が{R}%でした。",
                         [str(H), str(W), str(R)]))
        f.append(Finding("unknown", f"判定できなかった割合は{U}%で、そのうちPCを操作していた割合が{LA}%、"
                                    f"手を止めてPCを見ていた割合が{LP}%でした。", [str(U), str(LA), str(LP)]))
    else:
        f.append(Finding("head_down", f"下を向いていた割合は{H}%でした。", [str(H)]))
        f.append(Finding("unknown", f"判定できなかった割合（自分のPCを見ているなど）は{U}%でした。", [str(U)]))
    if facts.get("participation_pct") is not None:
        P = facts["participation_pct"]
        f.append(Finding("participation", f"参加していた割合は{P}%でした。", [str(P)]))
    b = facts.get("bin_min", 5)
    if "peak" in facts:
        m, v = facts["peak"]["start_min"], facts["peak"]["pct"]
        e = facts["peak"].get("end_min", m + b)
        f.append(Finding("peak", f"前を向いていた割合が最も高かったのは開始{m}〜{e}分で、{v}%でした。",
                         [str(m), str(v)], theme="time"))
    if "drop" in facts:
        d = facts["drop"]
        fe, te = d.get("from_end_min", d["from_min"] + b), d.get("to_end_min", d["to_min"] + b)
        where = f"「{phase_name(d['phase'])}」の中で" if d.get("phase") else ""
        f.append(Finding(
            "drop",
            f"{where}最も大きく下がったのは開始{d['from_min']}〜{fe}分から{d['to_min']}〜{te}分"
            f"にかけてで、{d['from_pct']}%から{d['to_pct']}%へ{d['points']}ポイント低下しました。",
            [str(d["from_min"]), str(d["to_min"]), str(d["from_pct"]), str(d["to_pct"]), str(d["points"])],
            change=-d["points"], phrases=[(phase_name(d["phase"]),)] if d.get("phase") else [], theme="time"))
    for i, p in enumerate(facts.get("phases", [])[:8]):
        name = phase_name(p["label"])
        f.append(Finding(f"phase{i}", f"「{name}」（開始{p['start_min']}分〜）では、前を向いていた割合は"
                                      f"{p['attentive_pct']}%でした。", [str(p["start_min"]), str(p["attentive_pct"])],
                         phrases=[(name,)], theme="time"))
    g = facts.get("groups_pct", {})
    if len(g) >= 2:
        hi = max(g, key=lambda k: (g[k], k))
        lo = min(g, key=lambda k: (g[k], k))
        if g[hi] != g[lo]:
            f.append(Finding("groups", f"グループ別では、前を向いていた割合が最も高かったのはグループ{hi}（{g[hi]}%）、"
                                       f"最も低かったのはグループ{lo}（{g[lo]}%）でした。",
                             [str(g[hi]), str(g[lo])], [hi, lo], theme="groups"))
    h = facts.get("history")
    if h:
        n, m, d = h["n"], h["mean_pct"], h["diff_points"]
        if abs(d) >= 1:
            word = "上昇" if d > 0 else "低下"
            f.append(Finding("history", f"前を向いていた割合は、過去{n}回の授業の平均（{m}%）と比べて{abs(d)}ポイント"
                                        f"{word}しました。", [str(n), str(m), str(abs(d))], change=d,
                             theme="time"))
        else:
            f.append(Finding("history", f"前を向いていた割合は、過去{n}回の授業の平均（{m}%）とほぼ同じでした。",
                             [str(n), str(m)], theme="time"))
    lim, phrases = [], []
    if not facts.get("tuned"):
        lim.append("判定のしきい値はまだ調整前です。数値は目安として扱ってください。")
        phrases += [("しきい値", "閾値"), ("調整前", "未調整", "調整されていない", "まだ調整")]
    if C < 50:
        lim.append(f"判定できた割合は{C}%にとどまり、数値の信頼性は低めです。")
    if facts["subs_measured"]:
        lim.append("PCを操作していた時間には、課題以外の操作が含まれている可能性があります。")
        phrases += [("課題以外",)]
    if h and h.get("mixed_thresholds"):
        lim.append("過去の授業の一部は別のしきい値で計算されています。")
        phrases += [("別のしきい値", "異なるしきい値", "別の閾値", "異なる閾値")]
    if lim:
        f.append(Finding("limitations", "".join(lim), [str(C)] if C < 50 else [], phrases=phrases, theme="caveat"))
    return f


def phase_name(label: str) -> str:
    """Display name of a phase; the time before the first event is "start"."""
    return "最初の区切りまで" if label == "start" else label


def template_text(findings: list[Finding]) -> str:
    """All finding sentences in one run (the reference set of numbers, letters and words)."""
    return "".join(x.text for x in findings)


def headline_text(facts: dict) -> str:
    """Deterministic one-sentence headline: the class's attention, compared with past lessons
    when there is a history, otherwise with the judged-time share. Uses only fact-sheet numbers."""
    A, J, h = facts["shares_pct"]["attentive"], facts["attentive_of_judged_pct"], facts.get("history")
    if h and abs(h["diff_points"]) >= 1:
        word = "上昇" if h["diff_points"] > 0 else "低下"
        return (f"前を向いていた割合は平均{A}%で、過去{h['n']}回の授業の平均より"
                f"{abs(h['diff_points'])}ポイント{word}しました。")
    if J is not None:
        return f"前を向いていた割合は平均{A}%（判定できた時間では{J}%）でした。"
    return f"前を向いていた割合は平均{A}%でした。"


def default_headline(findings: list[Finding]) -> str:
    att = next((x for x in findings if x.id == "attention"), findings[0])
    return att.text


def template_body(findings: list[Finding]) -> str:
    """Finding sentences grouped into short paragraphs by theme."""
    paras = ["".join(x.text for x in findings if x.theme == t) for t in THEMES]
    return "\n\n".join(p for p in paras if p)


def template_document(findings: list[Finding], headline: str | None = None) -> str:
    return (headline or default_headline(findings)) + "\n\n" + template_body(findings)


def split_headline(text: str) -> tuple[str, str]:
    """(headline, body) of a model reply: the first non-empty line, without markdown or a
    見出し label, is the headline; the rest is the body."""
    lines = [ln.strip() for ln in text.strip().splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    if not lines:
        return "", ""
    head = re.sub(r"^(#+\s*|\*\*)", "", lines[0])
    head = re.sub(r"^(見出し|タイトル)\s*[:：]\s*", "", head)
    head = re.sub(r"\*\*$", "", head).strip()
    body = "\n".join(lines[1:]).strip()
    body = re.sub(r"\n{3,}", "\n\n", body)
    return head, body


# ---------------- checks ----------------

def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[。！？!?])|\n", norm(text)) if s.strip()]


def _has_number(text: str, n: str) -> bool:
    return re.search(rf"(?<![\d.]){re.escape(n)}(?![\d.])", norm(text)) is not None


def check(text: str, findings: list[Finding], require_headline: bool = False) -> list[str]:
    """Reasons the AI text is not acceptable (empty list = accepted). With `require_headline`,
    the first line must be a one-sentence headline followed by a body."""
    failures = []
    if require_headline:
        head, body = split_headline(text)
        if not head or not body:
            failures.append("1行目に見出し（1文）、その後に本文を書いてください")
        elif len(head) > HEADLINE_MAX or norm(head).rstrip("。").count("。") > 0:
            failures.append(f"見出しは{HEADLINE_MAX}字以内の1文にしてください")
    tmpl = template_text(findings)
    allowed = set(numbers_in(tmpl))
    extra = sorted(set(numbers_in(text)) - allowed, key=lambda x: float(x))
    if extra:
        failures.append(f"元の文章にない数値: {', '.join(extra)}")
    bad_letters = sorted(letters_in(text) - letters_in(tmpl))
    if bad_letters:
        failures.append(f"存在しないグループ名: {', '.join(bad_letters)}")
    t = norm(text)
    causal = [w for w in CAUSAL if w in t]
    if causal:
        failures.append(f"因果表現は使えません: {', '.join(causal)}")
    evaluative = [w for w in EVALUATIVE if w in t and w not in norm(tmpl)]
    if evaluative:
        failures.append(f"評価の言葉は使えません: {', '.join(evaluative)}")
    for fd in findings:
        missing = [n for n in fd.numbers if not _has_number(text, n)]
        missing += [g for g in fd.letters if g not in letters_in(text)]
        missing += [alts[0] for alts in fd.phrases if not any(norm(a) in t for a in alts)]
        if missing:
            failures.append(f"欠けている内容（{fd.id}）: {', '.join(missing)}")
        if fd.change:
            n = str(abs(fd.change))
            sents = [s for s in _sentences(text)
                     if re.search(rf"(?<![\d.]){n}\s*ポイント", s)]
            if not sents:
                failures.append(f"{n}ポイントの変化が書かれていません")
            for s in sents:
                up = any(w in s for w in UP_WORDS)
                down = any(w in s for w in DOWN_WORDS)
                if fd.change < 0 and (up or not down):
                    failures.append(f"{n}ポイントは低下です（向きが違います）")
                if fd.change > 0 and (down or not up):
                    failures.append(f"{n}ポイントは上昇です（向きが違います）")
    return failures


# ---------------- model ----------------

SYSTEM = ("あなたは授業記録の文章を整える編集者です。『元の文章』を、教師が短時間で読める自然な日本語に再構成してください。"
          "出力形式: 1行目は、最も重要な事実を1文で述べる見出し（記号や「見出し:」は付けない）。空行のあと、"
          "本文を2〜4つの短い段落で書く（全体の様子／時間の流れと各段階／グループ／注意点の順）。"
          "文をまとめたり順序を入れ替えたり、重複する言い回しを省いたりしてよい。"
          "規則: 1) 数値・時刻・グループ名・「」内の段階名は元の文章のとおりに使い、新しい数値を加えない。"
          "2) 新しい事実・原因・理由・推測・助言・評価を加えない。「ので」「ため」「原因」「影響」「によって」などの因果表現や、"
          "「良好」「悪い」「問題」などの評価の言葉は使わない。"
          "3) すべての事実と注意点（しきい値が調整前であること、PC操作に課題以外が含まれうることなど）を残す。"
          "4) 上昇・低下などの向きを変えない。5) 見出しと本文だけを出力する。")


def messages_for(template: str, findings: list[Finding], failures: list[str] | None = None) -> list[dict]:
    keys = sorted({n for f in findings for n in f.numbers}, key=float)
    user = f"元の文章:\n{template}\n\n必ず含める数値: {', '.join(keys)}"
    labels = [alts[0] for f in findings if f.id.startswith("phase") for alts in f.phrases]
    if labels:
        user += f"\n必ず含める段階名: {'、'.join('「' + x + '」' for x in labels)}"
    if failures:
        user += "\n\n前回の出力には次の問題がありました: " + " / ".join(failures) + "。規則を守って書き直してください。"
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def is_loopback(host: str) -> bool:
    u = urllib.parse.urlsplit(host)
    return u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1")


def open_ollama(req, timeout: float):
    """urlopen, but a local server is reached directly: a system proxy never sees the request."""
    url = req if isinstance(req, str) else req.full_url
    if is_loopback(url):
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def ollama_chat(model: str = DEFAULT_MODEL, host: str = DEFAULT_HOST, timeout: float = 600) -> ModelFn:
    """A model function that calls the local Ollama server (stdlib only, no data leaves the laptop)."""
    def call(messages: list[dict]) -> str:
        payload = {"model": model, "messages": messages, "stream": False, "think": False,
                   "options": {"temperature": 0.2}}
        for attempt in range(2):
            req = urllib.request.Request(f"{host.rstrip('/')}/api/chat", data=json.dumps(payload).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
            try:
                with open_ollama(req, timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as e:
                if e.code == 400 and attempt == 0 and "think" in payload:
                    payload.pop("think")  # model without a thinking switch
                    continue
                raise
        text = data.get("message", {}).get("content", "")
        return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    return call


def summarise(findings: list[Finding], model_fn: ModelFn | None = None, headline: str | None = None) -> dict:
    """Template, or the model's rewrite if it passes the checks (one retry), else the template.
    `text` is the whole summary (headline line, blank line, body); `headline`/`body` split it."""
    head = headline or default_headline(findings)
    tmpl = template_document(findings, head)
    result = {"text": tmpl, "headline": head, "body": template_body(findings), "source": "template",
              "attempts": [], "note": ""}
    if model_fn is None:
        return result
    failures: list[str] | None = None
    for _ in range(2):
        try:
            text = model_fn(messages_for(tmpl, findings, failures)).strip()
        except (urllib.error.URLError, OSError, TimeoutError, ValueError) as e:
            result["note"] = f"local model not reachable ({e}); template used"
            return result
        failures = check(text, findings, require_headline=True) if text else ["空の出力"]
        result["attempts"].append({"text": text, "failures": failures})
        if not failures:
            h, b = split_headline(text)
            result.update(text=f"{h}\n\n{b}", headline=h, body=b, source="ai")
            return result
    result["note"] = "AI rewrite failed the checks twice; template used"
    return result


# ---------------- short summary (GUI button) ----------------
# Three sentences: overall share, one time fact, and always how much could not be judged. The share
# "among judged time" is left out on purpose: alone it reads much better than the data supports.

SHORT_VERSION = "1"  # part of the saved summary's input hash: bump when the rules or template change
SHORT_MAX = 220  # characters
# Readings the camera numbers do not support, and guesses.
SHORT_BANNED = ("集中", "注意力", "意欲", "理解", "興味", "関心", "退屈", "眠", "参加", "活発", "真剣",
                "可能性", "思われ", "考えられ", "でしょう", "かもしれ", "おそらく", "判定できた")
NOT_JUDGED = r"判定(?:でき(?:な|ず|ませ)|不能|不可)"

SHORT_SYSTEM = ("あなたは授業記録の文章を整える編集者です。『元の文章』を、教師が一目で読める自然な日本語の"
                "2〜3文にまとめてください。改行・見出し・記号は使わない。"
                "規則: 1) 数値と時刻は元の文章のとおりに使い、何の数値かを変えない。新しい数値を加えない。"
                "2) 原因・理由・推測・助言・評価を加えない。「集中」「参加」「理解」など、元の文章にない解釈の言葉を使わない。"
                "3) 判定できなかった割合と、数値が目安であることを必ず残す。"
                "4) 上昇・低下などの向きを変えない。5) まとめた文章だけを出力する。")


def short_findings(facts: dict) -> list[Finding]:
    s = facts["shares_pct"]
    A, U = s["attentive"], s["unknown"]
    out = [Finding("attention", f"前（先生・黒板）を向いていた割合は平均{A}%でした。", [str(A)])]
    if "drop" in facts:
        d = facts["drop"]
        name = phase_name(d["phase"]) if d.get("phase") else None
        where = f"「{name}」の中の" if name else ""
        out.append(Finding(
            "drop", f"その割合が最も大きく下がったのは{where}開始{d['from_min']}〜{d['from_end_min']}分から"
                    f"{d['to_min']}〜{d['to_end_min']}分にかけてで、{d['from_pct']}%から{d['to_pct']}%へ"
                    f"{d['points']}ポイント低下しました。",
            [str(d[k]) for k in ("from_min", "from_end_min", "to_min", "to_end_min",
                                 "from_pct", "to_pct", "points")],
            change=-d["points"], phrases=[(name,)] if name else [], theme="time"))
    elif "peak" in facts:
        p = facts["peak"]
        out.append(Finding("peak", f"その割合が最も高かったのは開始{p['start_min']}〜{p['end_min']}分で、"
                                   f"{p['pct']}%でした。",
                           [str(p["start_min"]), str(p["end_min"]), str(p["pct"])], theme="time"))
    out.append(Finding("unknown", f"判定できなかった割合は{U}%で、数値は目安です。", [str(U)],
                       phrases=[("目安",)], theme="caveat"))
    return out


def check_short(text: str, findings: list[Finding]) -> list[str]:
    """`check`, plus: 2-3 sentences on one line, and each percentage still says what it measures."""
    failures = check(text, findings)
    t = norm(text)
    tmpl = norm(template_text(findings))
    n_sent = len(_sentences(text))
    if not 2 <= n_sent <= 3 or len(t) > SHORT_MAX or "\n" in t.strip() or re.search(r"[#*`]", t):
        failures.append(f"改行や記号のない2〜3文、{SHORT_MAX}字以内にしてください")
    banned = [w for w in SHORT_BANNED if w in t and w not in tmpl]
    if banned:
        failures.append(f"使えない言葉: {', '.join(banned)}")
    by_id = {f.id: f for f in findings}
    words = DOWN_WORDS + UP_WORDS if "drop" not in by_id else UP_WORDS
    wrong = [w for w in words if w in t and w not in tmpl]
    if wrong:
        failures.append(f"元の文章にない変化: {', '.join(wrong)}")
    # what each percentage may be said about, checked within its clause (、 or 。)
    meaning: dict[str, list[str]] = {}
    meaning.setdefault(by_id["attention"].numbers[0], []).append("前")
    meaning.setdefault(by_id["unknown"].numbers[0], []).append(NOT_JUDGED)
    if "peak" in by_id:
        meaning.setdefault(by_id["peak"].numbers[2], []).append(r"最も高|最高|開始|^\d+%で")
        a, b, v = by_id["peak"].numbers
        if not re.search(rf"(?<!\d){a}分?\D{{1,3}}{b}分[^。]*?(?<!\d){v}%", t):
            failures.append("最も高かった時間帯と割合の組み合わせが違います")
    if "drop" in by_id:
        fm, fe, tm, te, fp, tp, _ = by_id["drop"].numbers
        for n in (fp, tp):
            meaning.setdefault(n, []).append(r"%から.*%")
        if not re.search(rf"(?<!\d){fp}%から[^。]*?(?<!\d){tp}%", t):
            failures.append(f"「{fp}%から{tp}%へ」の順で書いてください")
        if not re.search(rf"(?<!\d){fm}分?\D{{1,3}}{fe}分[^。]*?(?<!\d){tm}分?\D{{1,3}}{te}分", t):
            failures.append("低下した時間帯は元の文章のとおりに書いてください")
    clauses = [c for c in re.split(r"[、。,\n]", t) if c]
    for n, terms in meaning.items():
        hits = [c for c in clauses if re.search(rf"(?<![\d.]){n}%", c)]
        if any(not any(re.search(x, c) for x in terms) for c in hits) or any(
                not any(re.search(x, c) for c in hits) for x in terms):
            failures.append(f"{n}%が何の割合か、同じ句の中に元の文章のとおりに書いてください")
    return failures


def summarise_short(facts: dict, model_fn: ModelFn | None = None) -> dict:
    """{"text", "source": "ai"|"template", "note", "attempts"}. Unlike `summarise`, an unreachable
    model raises, so the caller can report it instead of saving a template as the result."""
    findings = short_findings(facts)
    tmpl = template_text(findings)
    result = {"text": tmpl, "source": "template", "note": "", "attempts": []}
    if model_fn is None:
        return result
    failures: list[str] = []
    for _ in range(2):
        user = f"元の文章:\n{tmpl}"
        if failures:
            user += "\n\n前回の出力には次の問題がありました: " + " / ".join(failures) + "。規則を守って書き直してください。"
        text = model_fn([{"role": "system", "content": SHORT_SYSTEM}, {"role": "user", "content": user}]).strip()
        failures = check_short(text, findings) if text else ["空の出力"]
        result["attempts"].append({"text": text, "failures": failures})
        if not failures:
            result.update(text=text, source="ai")
            return result
    result["note"] = "AI text failed the checks twice; fixed text used"
    return result


# ---------------- output ----------------

def numbers_table(facts: dict) -> list[tuple[str, str]]:
    s = facts["shares_pct"]
    rows = [("授業時間", f"約{facts['duration_min']}分"), ("判定できた割合", f"{facts['coverage_pct']}%"),
            ("前を向いていた", f"{s['attentive']}%")]
    if facts["attentive_of_judged_pct"] is not None:
        rows.append(("前を向いていた（判定できた時間のみ）", f"{facts['attentive_of_judged_pct']}%"))
    rows.append(("下を向いていた", f"{s['head_down']}%"))
    if facts["subs_measured"]:
        rows += [("　うち筆記", f"{s['writing']}%"), ("　うち休息", f"{s['resting']}%")]
    rows.append(("判定できなかった", f"{s['unknown']}%"))
    if facts["subs_measured"]:
        rows += [("　うちPC操作中", f"{s['laptop_active']}%"), ("　うち手を止めてPCを見ている", f"{s['laptop_passive']}%")]
    if facts.get("participation_pct") is not None:
        rows.append(("参加していた", f"{facts['participation_pct']}%"))
    b = facts.get("bin_min", 5)
    if "peak" in facts:
        p = facts["peak"]
        rows.append(("最も高かった時間帯", f"開始{p['start_min']}〜{p['start_min'] + b}分: {p['pct']}%"))
    if "drop" in facts:
        d = facts["drop"]
        where = f"「{phase_name(d['phase'])}」の中、" if d.get("phase") else ""
        rows.append(("最も大きな低下", f"{d['from_pct']}% → {d['to_pct']}%（{d['points']}ポイント、{where}開始{d['to_min']}分〜）"))
    for p in facts.get("phases", []):
        rows.append((f"「{phase_name(p['label'])}」", f"{p['attentive_pct']}%"))
    for g, v in facts.get("groups_pct", {}).items():
        rows.append((f"グループ{g}", f"{v}%"))
    h = facts.get("history")
    if h:
        rows.append((f"過去{h['n']}回の平均", f"{h['mean_pct']}%（差 {h['diff_points']:+d}ポイント）"))
    return rows


def _md_cell(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def write_outputs(class_csv: Path, facts: dict, findings: list[Finding], result: dict, backend: str,
                  model: str | None) -> tuple[Path, Path]:
    md_path = class_csv.with_suffix(".summary.md")
    js_path = class_csv.with_suffix(".summary.json")
    label = "AI-written, numbers verified" if result["source"] == "ai" else "template"
    lines = [f"# 授業のまとめ: {facts['lesson_id']}", "", f"_{label}_" + (f" ({result['note']})" if result["note"] else ""),
             "", f"**{result['headline']}**", "", result["body"], "", "## 数値", "", "| 項目 | 値 |", "|---|---|"]
    lines += [f"| {_md_cell(k)} | {_md_cell(v)} |" for k, v in numbers_table(facts)]
    lines += ["", "数値はカメラの姿勢判定から自動で計算しています。映像・名前・性格データは使っていません。", ""]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    js_path.write_text(json.dumps({
        "facts": facts, "findings": [asdict(f) for f in findings], "backend": backend,
        "model": model if backend == "local" else None, "source": result["source"],
        "fallback": backend == "local" and result["source"] != "ai", "note": result["note"],
        "headline": result["headline"], "summary": result["text"],
        "checks": result["attempts"], "template": template_text(findings),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return md_path, js_path


def utf8_console() -> None:
    """Print Japanese correctly in Git Bash and PowerShell (Windows consoles default to cp932)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv=None, model_fn: ModelFn | None = None) -> int:
    from .history import DEFAULT_HISTORY, lesson_id, read_history, set_summary_path

    utf8_console()
    from .report import load_events

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("class_csv", type=Path)
    p.add_argument("--events", type=Path, help="default: <lesson>.class.events.csv if present")
    p.add_argument("--groups-csv", type=Path, help="default: <lesson>.class.groups.csv if present")
    p.add_argument("--behaviour-csv", type=Path, help="default: <lesson>.class.behaviour.csv if present")
    p.add_argument("--history", type=Path, default=DEFAULT_HISTORY)
    p.add_argument("--backend", choices=("template", "local"), default="template")
    p.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model name (local backend)")
    p.add_argument("--host", default=DEFAULT_HOST)
    p.add_argument("--tuned", action="store_true", help="thresholds were tuned on recordings")
    p.add_argument("--bin", type=float, default=300.0, help="seconds per time bin for peak/drop")
    args = p.parse_args(argv)

    csv_path = args.class_csv
    rows = read_csv(csv_path)
    if not rows:
        print("CSV has no rows.")
        return 1

    def sibling(given, suffix):
        if given:
            return given
        q = csv_path.with_suffix(suffix)
        return q if q.exists() else None

    ev = sibling(args.events, ".events.csv")
    gr = sibling(args.groups_csv, ".groups.csv")
    be = sibling(args.behaviour_csv, ".behaviour.csv")
    lesson = lesson_id(csv_path)
    history = read_history(args.history)
    mine = next((h for h in history if h["lesson_id"] == lesson), None)
    date = mine["date"] if mine else dt.date.fromtimestamp(csv_path.stat().st_mtime).isoformat()
    facts = build_facts(rows, load_events(ev) if ev else (), read_group_csv(gr) if gr else (),
                        read_behaviour_csv(be) if be else (), history, lesson, date, args.tuned,
                        args.bin, mine.get("thresholds_hash") if mine else None)
    findings = findings_from(facts)
    fn = model_fn if model_fn is not None else (ollama_chat(args.model, args.host) if args.backend == "local" else None)
    result = summarise(findings, fn if args.backend == "local" else None, headline_text(facts))
    md, js = write_outputs(csv_path, facts, findings, result, args.backend, args.model)
    if mine:
        set_summary_path(lesson, md, args.history)
    print(result["text"])
    print(f"[{result['source']}] {result['note']}".rstrip())
    print(f"Saved {md} and {js}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
