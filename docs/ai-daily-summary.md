# AI daily class summary (planned for a late phase)

Status: **design only, not implemented.** To be reconsidered in the last phases of the project, after the
camera is set up and the attention/participation thresholds are tuned.

## Goal

After each lesson, produce a short **Japanese** summary of that day's class (atmosphere, attention,
participation, notable moments, per-student highlights) that the teacher can **trust**.

## Core principle: the AI never sees the video

The summary is written from the numbers the pipeline already computes (the class / seat / behaviour CSVs),
never from video frames. Names are never sent to any model: only seat IDs or pseudonymous student IDs.
Names from the consent list are filled in locally afterwards.

## Pipeline

1. **Fact sheet (code, deterministic).** Computed locally from the lesson CSVs:
   - lesson length and how much of it could be judged (coverage)
   - overall attention % and participation %
   - biggest drop and biggest peak (time, size)
   - attention/participation per lesson phase (from the events file, if any)
   - students (seat IDs) who stood out (lowest/highest participation, long absences)
   - limitations to state (e.g. thresholds not tuned yet, low coverage)
2. **Template summary (code, deterministic) — the trusted core.** Each finding becomes a fixed Japanese
   sentence. This version is always 100% faithful to the data and is always available.
3. **AI rewrite (optional).** A model rewrites the template into natural Japanese. It may **not** add
   findings, causes, or advice.
4. **Automatic checks** on the AI version. It is accepted only if:
   - every number and seat ID exactly matches the template / fact sheet;
   - direction words (上昇 / 低下 / 増加 / 減少 …) match the sign of the underlying change;
   - no causal language (〜ので, 〜ため, なぜなら, 原因 …) and no claims outside the findings;
   - no finding is missing.
   On failure: retry once, then **fall back to the template**. An unchecked AI sentence is never shown.
5. **Output.** The report shows the summary next to the findings table, labelled
   "AI-written, numbers verified" (or "template" on fallback). The summary is saved together with the fact
   sheet, the model name and the check result, so every statement can be traced.

## AI backend options

| Option | Cost | Privacy | Quality (Japanese) | Notes |
|---|---|---|---|---|
| **Local model via [Ollama](https://ollama.com)** (default candidate) | Free | Nothing leaves the laptop | Good (14B) / OK (8B) | Qwen or Gemma family, ~8–14B; the laptop (32 GB RAM, Core Ultra 7 258V) runs it on CPU. ~1 min (8B) to ~2–3 min (14B) per summary. Check the newest model versions when installing. |
| **Template only** | Free | Local | Fixed wording | Always works; automatic fallback when no model is available. |
| **Claude API** (optional, if an API key becomes available) | Paid per use | Numbers + seat IDs sent | Best | Same fact sheet and same checks. |
| Free cloud tiers (e.g. Gemini free tier) | Free | Free tiers may use data for training | Good | **Not recommended** for classroom data. |

## How accurate / trustworthy is it?

No model is guaranteed accurate on its own. Typical failure modes, and how the design handles them:

| Risk | Local model | Claude | Handled by |
|---|---|---|---|
| Wrong number | Sometimes | Rare | Number check → retry → template |
| Wrong direction (rose vs fell) | Sometimes | Rare | Direction-word check |
| Invented cause | Fairly common | Less common | Prompt ban + causal-word check |
| Missing key finding | Sometimes | Rare | Completeness check |
| Unnatural Japanese | 14B decent, 8B weaker | Natural | Not a correctness issue |

With the checks, a weaker model can only make the summary **less fluent** or trigger a fallback; it
cannot pass a wrong figure or an invented cause to the teacher.

**The bigger accuracy risk is the measurement itself** (untuned thresholds, detection coverage), not the
summary model. Tune thresholds on the back-cabinet self-test first.

## Evaluation (for the thesis)

Generate ~20–30 synthetic lessons with known facts and compare the local 8B, local 14B and (optionally)
Claude on:
- first-try check pass rate, and fallback rate;
- fact accuracy and completeness (should be 100% after checks);
- Japanese fluency (rated by a native speaker);
- time per summary.

## Planned code (when implemented)

- `attention/classlevel/summary.py`: fact sheet, template sentences, checks, backend selection
  (`--backend local|template|claude`, `--model`), output `<lesson>.summary.md` + `<lesson>.summary.json`.
- `tests/classlevel/test_summary.py`: fact extraction, template wording, each check (numbers, direction,
  causal words, completeness), fallback behaviour (with a fake model).
