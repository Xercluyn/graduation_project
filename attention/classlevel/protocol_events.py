"""Turn a recording's protocol timing into a lesson-events CSV for the class-level tools.

    python -m attention.classlevel.protocol_events runs/session_x.protocol.json
    python -m attention.classlevel.protocol_events runs/session_x.protocol.json --out events.csv

Writes one `t_seconds,label` row per protocol step (video time, the clock `classlevel.run` uses
for a video file), labelled with the step's tag (e.g. `writing`) or, for old recordings without
tags, its instruction, plus a final `protocol end` row. Pass the result to `classlevel.run
--events` / `classlevel.report --events` so the graphs show which action was being done.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from ..recording import SessionRecord


def protocol_events(record: SessionRecord) -> list[tuple[float, str]]:
    """(t_seconds, label) at the start of each protocol step, then `protocol end`."""
    if not record.protocol_steps or record.protocol_start is None:
        raise ValueError("recording has no protocol timing (was it recorded with --protocol?)")
    events: list[tuple[float, str]] = []
    t = record.protocol_start
    for i, step in enumerate(record.protocol_steps, start=1):
        events.append((round(t, 2), f"{i} {step.tag or step.instruction}"))
        t += step.seconds
    events.append((round(t, 2), "protocol end"))
    return events


def write_events(events: list[tuple[float, str]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["t_seconds", "label"])
        w.writerows(events)


def default_out(protocol_json: Path) -> Path:
    """runs/session_x.protocol.json -> runs/session_x.events.csv"""
    name = protocol_json.name
    stem = name[: -len(".protocol.json")] if name.endswith(".protocol.json") else protocol_json.stem
    return protocol_json.with_name(stem + ".events.csv")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("protocol_json", type=Path, help="runs/session_x.protocol.json")
    p.add_argument("--out", type=Path, help="events CSV (default <session>.events.csv)")
    args = p.parse_args(argv)
    try:
        events = protocol_events(SessionRecord.load(args.protocol_json))
    except ValueError as e:
        raise SystemExit(f"{args.protocol_json}: {e}")
    out = args.out or default_out(args.protocol_json)
    write_events(events, out)
    print(f"{len(events)} events -> {out}")


if __name__ == "__main__":
    main()
