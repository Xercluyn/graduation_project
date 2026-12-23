"""One live run at a time, in a background thread, for the GUI.

The heavy camera pipeline (cv2, ultralytics) is imported only when a run starts. Numbers shown while
running are provisional: the per-person baselines and time-based sub-labels are computed when the run
ends, so those fields are None until the saved lesson is opened. No frames are kept or written.
"""

from __future__ import annotations

import argparse
import re
import threading
import time
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

IDLE, STARTING, RUNNING, FINISHING, ERROR = "idle", "starting", "running", "finishing", "error"
SUB_FIELDS = ("writing", "resting", "laptop_active", "laptop_passive",
              "peer", "chin_on_hand", "out_of_seat", "leaning_back")
SHARES = ("attentive", "head_down", "unknown")


class LiveConflict(Exception):
    """Start while a run is active, or stop without one."""


class NotConfigured(Exception):
    """No source was given on the command line."""


@dataclass(frozen=True)
class LiveConfig:
    source: str | None = None
    runs: Path = Path("runs")
    seats: Path | None = None
    thresholds: Path | None = None
    view: str | None = None
    window: float = 10.0
    fps: float = 2.0


def source_label(source: str | None) -> str:
    """Display name of the source, never containing the address or credentials."""
    if not source:
        return ""
    if source.isdigit():
        return f"webcam {source}"
    if "://" in source:
        return "camera (RTSP)" if source.strip().lower().startswith("rtsp") else "camera (network)"
    return Path(source).name


def scrub(text: str, source: str | None) -> str:
    """Remove the source URL and its user name / password from a message."""
    if source and "://" in source:
        text = text.replace(source, source_label(source))
        rest = source.split("://", 1)[1]
        if "@" in rest:
            userinfo = rest.rsplit("@", 1)[0]
            secrets = {userinfo, unquote(userinfo)}
            password = userinfo.partition(":")[2]
            secrets |= {password, unquote(password)}
            for s in sorted(filter(None, secrets), key=len, reverse=True):
                text = text.replace(s, "***")
    return re.sub(r"(\w+://)\S*@", r"\1***@", text)


def window_dict(row) -> dict:
    """aggregate.WindowRow -> JSON window."""
    shares = {s.value: v for s, v in row.shares.items()}
    extra = {**row.subs, **row.flags}
    return {"start": row.start, "end": row.end, "persons": row.mean_persons,
            **{k: shares[k] for k in SHARES}, **{k: extra.get(k) for k in SUB_FIELDS}}


def pipeline_runner(args, on_frame, should_stop) -> int:
    from ..classlevel.run import run  # heavy import

    return run(args, on_frame=on_frame, should_stop=should_stop)


class LiveRunner:
    """`runner(args, on_frame, should_stop) -> exit code` is injectable for tests."""

    def __init__(self, config: LiveConfig, runner=pipeline_runner):
        self.config = config
        self._runner = runner
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._state = IDLE
        self._reset()

    def _reset(self) -> None:
        self._error: str | None = None
        self._lesson_id: str | None = None
        self._frames: list = []
        self._seats: dict[str, str] = {}
        self._started = 0.0
        self._ended: float | None = None

    # ---- control ----

    def start(self) -> dict:
        if not self.config.source:
            raise NotConfigured("No camera is configured. Start the program with --source.")
        with self._lock:
            if self._state in (STARTING, RUNNING, FINISHING):
                raise LiveConflict("A live run is already active.")
            self._reset()
            self._stop = threading.Event()
            self._state = STARTING
            self._started = time.monotonic()
            self._thread = threading.Thread(target=self._work, args=(self._stop,), daemon=True)
            self._thread.start()
        return self.snapshot()

    @property
    def active(self) -> bool:
        with self._lock:
            return self._state in (STARTING, RUNNING, FINISHING)

    def stop(self) -> dict:
        """Ask the run to finish. Returns at once, even when a camera read is blocked: the state
        stays "finishing" until the read returns (or times out) and the results are saved."""
        with self._lock:
            if self._state not in (STARTING, RUNNING):
                raise LiveConflict("No live run is active.")
            self._state = FINISHING
            self._stop.set()
        return self.snapshot()

    def close(self, timeout: float = 40.0) -> bool:
        """Finish an active run before the program exits. True if nothing is left running."""
        with self._lock:
            thread = self._thread
            self._stop.set()
            if self._state in (STARTING, RUNNING):
                self._state = FINISHING
        if thread is not None:
            thread.join(timeout)
            return not thread.is_alive()
        return True

    # ---- worker ----

    def _new_out(self) -> Path:
        base = f"class_{datetime.now():%Y%m%d_%H%M%S}"
        self.config.runs.mkdir(parents=True, exist_ok=True)
        name, n = base, 1
        while any(self.config.runs.glob(name + ".*")):
            n += 1
            name = f"{base}_{n}"
        return self.config.runs / f"{name}.csv"

    def _args(self, out: Path) -> argparse.Namespace:
        from ..classlevel.behaviour import BehaviourThresholds

        c = self.config
        return argparse.Namespace(
            source=c.source, fps=c.fps, window=c.window, thresholds=c.thresholds, view=c.view,
            seats=c.seats, out=out, events=None, max_seconds=None, debug_video=None, groups=None,
            imgsz=1280, max_activity=BehaviourThresholds().max_activity,
            no_history=True, history=c.runs / "history" / "history.csv")

    def _on_frame(self, counts, seats) -> None:
        with self._lock:
            if self._state == STARTING:
                self._state = RUNNING
            self._frames.append(counts)
            self._seats = {sid: getattr(s, "value", s) for sid, s in seats.items()}

    def _work(self, stop: threading.Event) -> None:
        error, out = None, None
        try:
            out = self._new_out()
            code = self._runner(self._args(out), self._on_frame, stop.is_set)
            if code and not stop.is_set():
                error = "The source gave no frames."
        except SystemExit as e:  # the pipeline reports bad sources this way
            error = str(e.code)
        except Exception as e:  # noqa: BLE001 - shown in the page
            error = f"{type(e).__name__}: {e}"
            print(scrub(traceback.format_exc(), self.config.source))
        with self._lock:
            self._ended = time.monotonic()
            self._error = scrub(error, self.config.source) if error else None
            self._lesson_id = out.stem if out is not None and out.exists() else None
            self._state = ERROR if error else IDLE

    # ---- state for the page ----

    def snapshot(self) -> dict:
        from ..classlevel.aggregate import aggregate_windows

        with self._lock:
            state, error, lesson = self._state, self._error, self._lesson_id
            frames, seats = list(self._frames), dict(self._seats)
            started, ended = self._started, self._ended
        window = self.config.window
        elapsed = 0.0
        if started:
            elapsed = frames[-1].t if frames else (ended or time.monotonic()) - started
        shares = None
        recent = [f for f in frames if f.t > frames[-1].t - window]
        persons = sum(f.persons for f in recent)
        if persons:
            totals = {s.value: 0 for f in recent for s in f.counts}
            for f in recent:
                for s, n in f.counts.items():
                    totals[s.value] += n
            shares = {k: totals.get(k, 0) / persons for k in SHARES}
        windows = [window_dict(r) for r in aggregate_windows(frames, window)]
        for w in windows:  # decided only after the run (time-based rules, per-person baselines)
            w.update({k: None for k in SUB_FIELDS if k != "chin_on_hand"})
        return {"state": state, "configured": bool(self.config.source),
                "source_label": source_label(self.config.source), "error": error,
                "elapsed_s": round(elapsed, 1), "persons": frames[-1].persons if frames else 0,
                "shares": shares, "windows": windows, "seats": seats, "lesson_id": lesson}
