"""Short AI summary of a saved lesson: one job at a time, in a background thread.

Only class-level numbers go to Ollama on this laptop (loopback addresses only). The text is checked
in `classlevel.summary.summarise_short`; the result is saved as `<lesson id>.ai_summary.json`.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

IDLE, RUNNING, DONE, ERROR = "idle", "running", "done", "error"
PUBLIC = ("text", "source", "model", "created", "note")
PROBE_TIMEOUT = 1.5  # seconds
PROBE_CACHE = 5.0


class SummaryConflict(Exception):
    """Another summary or a live run is active."""


def saved_path(lesson_csv: Path) -> Path:
    return lesson_csv.with_name(lesson_csv.name[:-4] + ".ai_summary.json")


def input_hash(lesson_csv: Path) -> str:
    """Changes with the lesson's class or event data, or with the summary rules."""
    from ..classlevel.summary import SHORT_VERSION

    h = hashlib.sha256(SHORT_VERSION.encode())
    for p in (lesson_csv, lesson_csv.with_suffix(".events.csv")):
        h.update(hashlib.sha256(p.read_bytes()).digest() if p.exists() else b"-")
    return h.hexdigest()


def load_saved(lesson_csv: Path) -> dict | None:
    """The saved summary, or None if there is none, it is unreadable or the lesson has changed."""
    try:
        data = json.loads(saved_path(lesson_csv).read_text(encoding="utf-8"))
        if (data["input_hash"] != input_hash(lesson_csv) or data["source"] not in ("ai", "template")
                or not all(isinstance(data[k], str) for k in PUBLIC)):
            return None
        return {k: data[k] for k in PUBLIC}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(lesson_csv: Path, data: dict) -> None:
    """Write next to the target, then swap it in, so a reader never sees half a file."""
    target = saved_path(lesson_csv)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".ai_summary_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        for attempt in range(5):
            try:
                os.replace(tmp, target)
                return
            except PermissionError:  # Windows: the page is reading the old file right now
                if attempt == 4:
                    raise
                time.sleep(0.1)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class SummaryRunner:
    """`facts_fn(lesson_csv) -> facts`; `model_fn` and `probe` are injectable for tests."""

    def __init__(self, facts_fn, model: str | None = None, host: str | None = None,
                 model_fn=None, probe=None):
        from ..classlevel import summary as sm

        self.model = model or sm.DEFAULT_MODEL
        self.host = host or sm.DEFAULT_HOST
        if not sm.is_loopback(self.host):
            raise ValueError("The AI summary only uses Ollama on this computer.")
        self._facts = facts_fn
        self._model_fn = model_fn or sm.ollama_chat(self.model, self.host)
        self._probe = probe or self._ask_ollama
        self._lock = threading.Lock()
        self._probe_lock = threading.Lock()
        self._probed: tuple[float, str | None] | None = None  # (time, problem or None)
        self._state = IDLE
        self._lesson: str | None = None
        self._error: str | None = None
        self._started = 0.0
        self._ended = 0.0

    # ---- availability ----

    def _ask_ollama(self) -> str | None:
        """None if Ollama answers and has the model, else what is wrong."""
        from ..classlevel.summary import open_ollama

        try:
            with open_ollama(f"{self.host.rstrip('/')}/api/tags", PROBE_TIMEOUT) as resp:
                models = {m.get("name") for m in json.load(resp).get("models", [])}
        except (OSError, ValueError, AttributeError):
            return "Ollama is not running on this laptop. Start it and try again."
        if self.model not in models:
            return f"The model {self.model} is not installed. Run: ollama pull {self.model}"
        return None

    def _problem(self, fresh: bool = False) -> str | None:
        with self._probe_lock:
            if fresh or self._probed is None or time.monotonic() - self._probed[0] > PROBE_CACHE:
                self._probed = (time.monotonic(), self._probe())
                # stamped before the call on purpose: a slow probe is repeated sooner
            return self._probed[1]

    # ---- job ----

    @property
    def active(self) -> bool:
        with self._lock:
            return self._state == RUNNING

    def start(self, lesson: str, lesson_csv: Path) -> dict:
        with self._lock:
            if self._state == RUNNING:
                raise SummaryConflict("An AI summary is already being made.")
            self._state, self._lesson, self._error = RUNNING, lesson, None
            self._started = time.monotonic()
            threading.Thread(target=self._work, args=(lesson_csv,), daemon=True).start()
        return self.snapshot()

    def _work(self, lesson_csv: Path) -> None:
        error = None
        try:
            error = self._problem(fresh=True)
            if error is None:
                self._make(lesson_csv)
        except OSError as e:
            error = f"The AI summary failed ({type(e).__name__}). Check that Ollama is running."
            print(f"error: AI summary: {type(e).__name__}: {e}")
        except Exception as e:  # noqa: BLE001 - shown in the page
            error = f"The AI summary failed ({type(e).__name__})."
            traceback.print_exc()
        with self._lock:
            self._ended = time.monotonic()
            self._error = error
            self._state = ERROR if error else DONE

    def _make(self, lesson_csv: Path) -> None:
        from ..classlevel.summary import summarise_short

        digest = input_hash(lesson_csv)  # before reading: a change during the run makes it stale
        result = summarise_short(self._facts(lesson_csv), self._model_fn)
        save(lesson_csv, {"text": result["text"], "source": result["source"], "model": self.model,
                          "created": datetime.now().astimezone().isoformat(timespec="seconds"),
                          "note": result["note"], "input_hash": digest,
                          "attempts": result["attempts"]})

    def snapshot(self) -> dict:
        available = self._problem() is None
        with self._lock:
            end = time.monotonic() if self._state == RUNNING else self._ended
            return {"state": self._state, "lesson_id": self._lesson,
                    "elapsed_s": round(end - self._started, 1) if self._lesson else 0.0,
                    "model": self.model, "available": available, "error": self._error}
