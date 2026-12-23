"""Presentation GUI on this laptop only (127.0.0.1, standard library HTTP server).

    python -m attention.gui                                            # replay saved lessons
    python -m attention.gui --source 0                                 # + live, webcam
    python -m attention.gui --seats runs/seats.json --view back        # source from ATTENTION_SOURCE

The camera address can only be given here or in the environment variable ATTENTION_SOURCE; the page
never sees it. Nothing is uploaded and no video is stored.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .ai import SummaryConflict, SummaryRunner, load_saved
from .live import LiveConfig, LiveConflict, LiveRunner, NotConfigured, window_dict

STATIC = Path(__file__).with_name("static")
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
CLASS_COLUMNS = {"start", "end", "frames", "mean_persons", "attentive", "head_down", "distracted", "unknown"}
OTHER_KEYS = {"seat", "group", "phase"}  # per-seat, per-group and per-phase CSVs


# ---------------- saved lessons ----------------

def _finite(rows: list[dict]) -> bool:
    return all(math.isfinite(v) for r in rows for v in r.values() if isinstance(v, float))


def read_lesson_rows(path: Path):
    """Class windows of `path`, or None if it is not a readable class CSV."""
    from ..classlevel.aggregate import read_csv

    try:
        with path.open(encoding="utf-8") as fh:
            header = set(fh.readline().strip().split(","))
        if not CLASS_COLUMNS <= header or header & OTHER_KEYS:
            return None
        rows = read_csv(path)
        return rows if rows and _finite([window_dict(r) for r in rows]) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def lesson_date(path: Path) -> str:
    """From a YYYYMMDD in the file name, else the modification date."""
    for digits in re.findall(r"(?<!\d)(\d{8})(?!\d)", path.name):
        try:
            return datetime.strptime(digits, "%Y%m%d").date().isoformat()
        except ValueError:
            pass
    return datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()


def _meta(path: Path, rows) -> dict:
    from ..classlevel.history import lesson_id

    return {"id": path.name[:-4], "title": lesson_id(path), "date": lesson_date(path),
            "duration_s": max(r.end for r in rows) - min(r.start for r in rows)}


def find_lessons(runs: Path) -> dict[str, tuple[Path, list]]:
    """{lesson id: (path, class rows)}, newest first."""
    found = []
    for path in runs.glob("*.csv"):
        rows = read_lesson_rows(path)
        if rows:
            found.append(((lesson_date(path), path.stat().st_mtime), path, rows))
    found.sort(key=lambda x: x[0], reverse=True)
    return {p.name[:-4]: (p, rows) for _, p, rows in found}


def list_lessons(runs: Path) -> list[dict]:
    return [{**_meta(p, rows), "windows": len(rows),
             "has_seats": p.with_suffix(".seats.csv").exists(),
             "has_events": p.with_suffix(".events.csv").exists()}
            for p, rows in find_lessons(runs).values()]


def _sibling(path: Path, suffix: str, reader) -> list:
    """Rows of an optional companion file; missing or unreadable -> []."""
    q = path.with_suffix(suffix)
    if not q.exists():
        return []
    try:
        return list(reader(q))
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"warning: skipped {q.name} ({type(e).__name__})")
        return []


def lesson_summary(path: Path, rows, events, groups, behaviour, runs: Path) -> dict | None:
    """The deterministic template text; computed in memory, nothing is written."""
    try:
        from ..classlevel import summary as sm
        from ..classlevel.history import lesson_id, read_history

        history_csv = runs / "history" / "history.csv"
        history = read_history(history_csv) if history_csv.exists() else []
        facts = sm.build_facts(rows, events, groups, behaviour, history,
                               lesson_id(path), lesson_date(path))
        result = sm.summarise(sm.findings_from(facts), None, sm.headline_text(facts))
        return {"headline": result["headline"], "body": result["body"]}
    except Exception as e:  # noqa: BLE001 - the charts still work without the text
        print(f"warning: no summary for {path.name} ({type(e).__name__}: {e})")
        return None


def lesson_detail(runs: Path, lesson: str) -> dict | None:
    from ..classlevel.aggregate import read_behaviour_csv, read_group_csv, read_seat_csv
    from ..classlevel.report import load_events

    hit = find_lessons(runs).get(lesson)  # match the listing; never build a path from user input
    if hit is None:
        return None
    path, rows = hit
    groups = _sibling(path, ".groups.csv", read_group_csv)
    seats = _sibling(path, ".seats.csv", read_seat_csv)
    behaviour = _sibling(path, ".behaviour.csv", read_behaviour_csv)
    events = _sibling(path, ".events.csv", load_events)
    group_rows = [{"start": r.start, "end": r.end, "group": r.group,
                   **{k: r.shares.get(k) for k in ("attentive", "head_down", "unknown")},
                   "participation": r.participation} for r in groups]
    seat_rows = []
    for r in seats:
        s = {k.value: v for k, v in r.shares.items()}
        seat_rows.append({"start": r.start, "end": r.end, "seat": r.seat, "present": r.present,
                          "frames": r.frames,
                          **{k: s[k] for k in ("attentive", "head_down", "unknown")}})
    return {**_meta(path, rows), "windows": [window_dict(r) for r in rows],
            "groups": group_rows if _finite(group_rows) else [],
            "seats": seat_rows if _finite(seat_rows) else [],
            "events": [{"t": t, "label": label} for t, label in events if math.isfinite(t)],
            "summary": lesson_summary(path, rows, events, groups, behaviour, runs),
            "ai_summary": load_saved(path)}


def summary_facts(path: Path) -> dict:
    """Class-level facts for the short AI summary: no seats, groups or history."""
    from ..classlevel import summary as sm
    from ..classlevel.report import load_events

    rows = read_lesson_rows(path)
    if not rows:
        raise ValueError("the lesson file can no longer be read")
    return sm.build_facts(rows, _sibling(path, ".events.csv", load_events))


# ---------------- HTTP ----------------

class GuiServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets two programs share a port; fail clearly instead.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port: int, runs: Path, live: LiveRunner, ai: SummaryRunner | None = None):
        self.runs = runs
        self.live = live
        self.ai = ai or SummaryRunner(summary_facts)
        self._gate = threading.Lock()  # a live run and an AI summary never start together
        super().__init__(("127.0.0.1", port), Handler)

    def start_live(self) -> dict:
        with self._gate:
            if self.ai.active:
                raise LiveConflict("An AI summary is being made. Wait until it is done.")
            return self.live.start()

    def start_summary(self, lesson: str) -> dict | None:
        """None if the lesson does not exist."""
        hit = find_lessons(self.runs).get(lesson)
        if hit is None:
            return None
        with self._gate:
            if self.live.active:
                raise SummaryConflict("A live run is active. Stop it first.")
            return self.ai.start(lesson, hit[0])

    @property
    def hosts(self) -> set[str]:
        return {f"{h}:{self.server_port}" for h in ("127.0.0.1", "localhost")}


class Handler(BaseHTTPRequestHandler):
    server: GuiServer
    server_version = "attention-gui"
    timeout = 30

    def log_message(self, *args) -> None:  # the page polls; keep the console readable
        pass

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json({"error": message}, status)

    def _allowed(self, post: bool = False) -> bool:
        """Block DNS rebinding (Host) and other sites pressing our buttons (Origin)."""
        if self.headers.get("Host", "").lower() not in self.server.hosts:
            self._error(403, "Forbidden host.")
            return False
        origin = self.headers.get("Origin")
        if post and origin is not None and origin.lower() not in {f"http://{h}" for h in self.server.hosts}:
            self._error(403, "Forbidden origin.")
            return False
        return True

    def _guard(self, fn) -> None:
        try:
            fn()
        except (ConnectionError, TimeoutError):
            pass  # the browser went away
        except Exception as e:  # noqa: BLE001
            print(f"error: {self.command} failed ({type(e).__name__})")
            try:
                self._error(500, "Internal error.")
            except OSError:
                pass

    def do_GET(self) -> None:
        self._guard(self._get)

    def do_POST(self) -> None:
        self._guard(self._post)

    def _get(self) -> None:
        if not self._allowed():
            return
        path = urlsplit(self.path).path
        if path in STATIC_FILES:
            name, ctype = STATIC_FILES[path]
            file = STATIC / name
            if file.is_file():
                return self._send(200, file.read_bytes(), ctype)
        elif path == "/api/lessons":
            return self._json({"lessons": list_lessons(self.server.runs)})
        elif path == "/api/live":
            return self._json(self.server.live.snapshot())
        elif path == "/api/ai":
            return self._json(self.server.ai.snapshot())
        elif path.startswith("/api/lessons/"):
            detail = lesson_detail(self.server.runs, unquote(path[len("/api/lessons/"):]))
            if detail is not None:
                return self._json(detail)
            return self._error(404, "Lesson not found.")
        self._error(404, "Not found.")

    def _post(self) -> None:
        length = self.headers.get("Content-Length", "0")
        if not length.isdigit() or int(length) > 65536:
            return self._error(413, "Request too large.")
        self.rfile.read(int(length))  # no endpoint takes a body
        if not self._allowed(post=True):
            return
        path = urlsplit(self.path).path
        prefix, suffix = "/api/lessons/", "/ai-summary"
        if path.startswith(prefix) and path.endswith(suffix):
            try:
                started = self.server.start_summary(unquote(path[len(prefix):-len(suffix)]))
            except SummaryConflict as e:
                return self._error(409, str(e))
            if started is None:
                return self._error(404, "Lesson not found.")
            return self._json(started, 202)
        actions = {"/api/live/start": self.server.start_live, "/api/live/stop": self.server.live.stop}
        action = actions.get(path)
        if action is None:
            return self._error(404, "Not found.")
        try:
            self._json(action())
        except NotConfigured as e:
            self._error(400, str(e))
        except LiveConflict as e:
            self._error(409, str(e))


def parse_config(argv=None) -> tuple[argparse.Namespace, LiveConfig]:
    p = argparse.ArgumentParser(prog="python -m attention.gui", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--runs", type=Path, default=Path("runs"), help="folder with the lesson CSVs")
    p.add_argument("--source", help="live source: webcam index, video file or rtsp:// URL "
                                    "(default: environment variable ATTENTION_SOURCE)")
    p.add_argument("--seats", type=Path, help="seat map JSON for live runs")
    p.add_argument("--thresholds", type=Path, help="ClassThresholds JSON for live runs")
    p.add_argument("--view", choices=("front", "back"), help="camera position for live runs")
    p.add_argument("--window", type=float, default=10.0, help="aggregation window in seconds")
    p.add_argument("--fps", type=float, default=2.0, help="frames processed per second (0 = all)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = p.parse_args(argv)
    source = (args.source or os.environ.get("ATTENTION_SOURCE") or "").strip() or None
    if not args.window > 0:
        p.error("--window must be positive")
    for name in ("seats", "thresholds"):
        path = getattr(args, name)
        if path and not path.is_file():
            p.error(f"--{name}: file not found: {path}")
    if source and not source.isdigit() and "://" not in source and not Path(source).is_file():
        p.error("the live source is not a webcam index, a stream URL or an existing video file")
    return args, LiveConfig(source, args.runs, args.seats, args.thresholds, args.view,
                            args.window, args.fps)


def main(argv=None) -> int:
    args, config = parse_config(argv)
    live = LiveRunner(config)
    try:
        server = GuiServer(args.port, args.runs, live)
    except OSError as e:
        print(f"Could not open port {args.port} ({e.strerror}). Try another one with --port.")
        return 1
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"GUI: {url}  (Ctrl+C to quit)")
    if not args.no_browser:
        threading.Timer(0.3, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Closing; saving an active live run first...")
    finally:
        server.server_close()
        if not live.close():
            print("The camera did not respond; the active run was not saved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
