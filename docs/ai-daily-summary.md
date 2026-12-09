# AI daily class summary

Status: **being implemented** (`attention/classlevel/summary.py`, 2026-12-09). Everything runs on the
classroom laptop: the template backend always works, the AI rewrite uses a local Ollama model, and no paid or
cloud API is used. Results stay on the laptop; nothing is uploaded.

## Goal

After each lesson, produce a short **Japanese** summary of that day's class (atmosphere, attention,
participation, notable moments, group highlights) that the teacher can **trust**.

## Core principle: the AI never sees the video

The summary is written from the numbers the pipeline already computes (the class / seat / behaviour CSVs),
never from video frames. Only numbers, the lesson-event labels you typed and **group letters** (A, B, ...) are
sent to the model: never names, seat IDs or student IDs.

## Pipeline

1. **Fact sheet (code, deterministic).** Computed locally from the lesson CSVs:
   - lesson length and how much of it could be judged (coverage)
   - overall attention % and participation %
   - biggest drop and biggest peak (time, size); with lesson events the drop is measured only inside a
     phase (5-minute bins restart at each phase start, tails shorter than half a bin are ignored), so a
     planned change of activity is never reported as a drop
   - attention/participation per lesson phase (from the events file, if any)
   - groups (by letter) with the highest and lowest attention
   - change against the mean of earlier lessons (local history)
   - limitations to state (e.g. thresholds not tuned yet, low coverage)
2. **Template summary (code, deterministic) — the trusted core.** A one-sentence headline (attention
   level, and the change against past lessons when there is a history), then each finding as a fixed
   Japanese sentence, grouped into short paragraphs (overall / time course and phases / groups / caveats).
   This version is always 100% faithful to the data and is always available.
3. **AI rewrite (optional).** A model reorganises the template: its own one-sentence headline with the most
   important finding, then 2-4 short paragraphs; it may merge and reorder sentences and drop redundant
   wording. It may **not** add findings, causes, advice or evaluations.
4. **Automatic checks** on the AI version. It is accepted only if:
   - every number and group letter exactly matches the template / fact sheet;
   - direction words (上昇 / 低下 / 増加 / 減少 …) match the sign of the underlying change;
   - no causal language (〜ので, 〜ため, なぜなら, 原因 …) and no claims outside the findings;
   - no evaluative words (良好, 悪い, 問題, 優秀, 不十分, 素晴らしい, 心配);
   - no finding is missing, including every phase label and every caveat (untuned thresholds, laptop time);
   - the first line is a one-sentence headline followed by the body.
   On failure: retry once, then **fall back to the template**. An unchecked AI sentence is never shown.
5. **Output.** The report shows the summary next to the findings table, labelled
   "AI-written, numbers verified" (or "template" on fallback). The summary is saved together with the fact
   sheet, the model name and the check result, so every statement can be traced.

## AI backend

| Option | Cost | Privacy | Notes |
|---|---|---|---|
| **Template** (`--backend template`, default) | Free | Local | Fixed wording; always works; the automatic fallback. |
| **Local model via [Ollama](https://ollama.com)** (`--backend local --model qwen3:8b`) | Free | Nothing leaves the laptop (`127.0.0.1:11434`) | Qwen3 8B to start; compare a 14B or a newer MoE model with the evaluation below. Called with `think: false`. Never use `-cloud` model tags (they run on Ollama's servers). |

A paid API (e.g. Claude) and free cloud tiers are **not used**: the project keeps classroom data on the laptop.

## How accurate / trustworthy is it?

No model is guaranteed accurate on its own. Typical failure modes, and how the design handles them:

| Risk | Local model | Handled by |
|---|---|---|
| Wrong number | Sometimes | Number check → retry → template |
| Wrong direction (rose vs fell) | Sometimes | Direction-word check |
| Invented cause | Fairly common | Prompt ban + causal-word check |
| Missing key finding | Sometimes | Completeness check |
| Unnatural Japanese | 14B decent, 8B weaker | Not a correctness issue |

With the checks, a weaker model can only make the summary **less fluent** or trigger a fallback; it
cannot pass a wrong figure or an invented cause to the teacher.

**The bigger accuracy risk is the measurement itself** (untuned thresholds, detection coverage), not the
summary model. Tune thresholds on the back-cabinet self-test first.

## Evaluation (for the thesis)

Generate ~20–30 synthetic lessons with known facts and compare the local models (e.g. 8B vs 14B) on:
- first-try check pass rate, and fallback rate;
- fact accuracy and completeness (should be 100% after checks);
- Japanese fluency (rated by a native speaker);
- time per summary.

## Code

- `attention/classlevel/summary.py`: fact sheet (`build_facts`), template sentences (`findings_from`),
  checks (`check`), Ollama call (`ollama_chat`, stdlib only), retry + fallback (`summarise`);
  `--backend template|local`, `--model`, `--tuned`; outputs `<lesson>.class.summary.md` +
  `<lesson>.class.summary.json`.
- `tests/classlevel/test_phases_history_summary.py`: facts, template wording, each check (numbers, direction,
  causal words, completeness, group letters), retry and fallback with a fake model (no network).
