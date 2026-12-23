"""Click seat positions on a reference frame from the fixed classroom camera.

    python -m attention.classlevel.seatmap runs/empty_room.jpg --out runs/seats.json
    python -m attention.classlevel.seatmap lesson.mp4 --frame-at 60 --auto --out runs/seats.json

Click where the HEAD of whoever sits in each seat appears (seated height).
  left click   add a seat (ids A1, A2, ... ; press `n` to start the next group: B1, B2, ...)
  ctrl+click   move the nearest seat into the current group (e.g. to split `--auto` seats into groups)
  right click  remove the nearest seat
  n / p        next / previous group letter
A "table" in the analysis is one group letter. Make groups of 4-6 students who sit together (both sides
of a long table count), so a long table of 10 becomes two groups.
  + / -        grow / shrink the minimum match radius (max_dist, shown as circles); at run time
               the radius also grows with each person's box width (`--radius-widths`, default 0.6)
  s            save        q / Esc   quit (asks nothing; save first)

`--auto` pre-fills seats from heads detected on that frame, so you only correct them.
Seat ids are anonymous; names go in a separate seat_id,name CSV for consenting students only.
"""

from __future__ import annotations

import argparse
import bisect
import math
import re
import sys
from pathlib import Path

import cv2

from ..recording import SessionRecord, protocol_json_path
from .seats import RADIUS_WIDTHS, Seat, SeatMap, person_head_point

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}


# ---------- pure helpers (tested) ----------

def table_letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA, ..."""
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


def next_seat_id(existing: list[str], table: str) -> str:
    """Smallest unused number for this table letter, e.g. A3 after A1, A2."""
    pattern = re.compile(rf"^{re.escape(table)}(\d+)$")
    used = {int(m.group(1)) for sid in existing if (m := pattern.match(sid))}
    n = 1
    while n in used:
        n += 1
    return f"{table}{n}"


def add_seat(seats: list[Seat], x: float, y: float, table: str) -> list[Seat]:
    return seats + [Seat(next_seat_id([s.id for s in seats], table), float(x), float(y))]


def remove_nearest(seats: list[Seat], x: float, y: float, max_dist: float = math.inf) -> list[Seat]:
    if not seats:
        return seats
    i = min(range(len(seats)), key=lambda k: math.hypot(seats[k].x - x, seats[k].y - y))
    if math.hypot(seats[i].x - x, seats[i].y - y) > max_dist:
        return seats
    return seats[:i] + seats[i + 1:]


def relabel_nearest(seats: list[Seat], x: float, y: float, table: str,
                    max_dist: float = math.inf) -> list[Seat]:
    """Move the seat nearest to (x, y) into group `table` (new id there); position unchanged."""
    if not seats:
        return seats
    i = min(range(len(seats)), key=lambda k: math.hypot(seats[k].x - x, seats[k].y - y))
    s = seats[i]
    if math.hypot(s.x - x, s.y - y) > max_dist or re.fullmatch(rf"{re.escape(table)}\d+", s.id):
        return seats
    others = seats[:i] + seats[i + 1:]
    new_id = next_seat_id([o.id for o in others], table)
    return seats[:i] + [Seat(new_id, s.x, s.y)] + seats[i + 1:]


def seats_from_points(points: list[tuple[float, float]], table: str = "A") -> list[Seat]:
    """Auto pre-fill: ids in reading order (top to bottom, then left to right)."""
    seats: list[Seat] = []
    for x, y in sorted(points, key=lambda p: (round(p[1] / 40), p[0])):
        seats = add_seat(seats, x, y, table)
    return seats


# ---------- UI ----------

def sidecar_frame_index(video: Path, frame_at: float) -> int | None:
    """First frame captured at or after `frame_at` real seconds, from `<video>.protocol.json`.

    None when the video has no sidecar (then seek by the container's own timing).
    """
    path = protocol_json_path(video)
    if not path.exists():
        return None
    times = SessionRecord.load(path).frame_times
    if not times:
        return None
    return min(bisect.bisect_left(times, frame_at), len(times) - 1)


def read_reference(path: Path, frame_at: float):
    if path.suffix.lower() in IMAGE_EXTS:
        frame = cv2.imread(str(path))
    else:
        cap = cv2.VideoCapture(str(path))
        index = sidecar_frame_index(path, frame_at)
        if index is None:
            cap.set(cv2.CAP_PROP_POS_MSEC, frame_at * 1000)
        else:  # recorded with a sidecar: the header fps can be wrong, the frame times are not
            for _ in range(index):
                if not cap.grab():
                    break
        ok, frame = cap.read()
        cap.release()
        frame = frame if ok else None
    if frame is None:
        raise SystemExit(f"Cannot read a frame from {path}")
    return frame


def draw(frame, seat_map: SeatMap, table: str, scale: float):
    vis = frame.copy()
    t = max(1, round(2 * scale))
    for s in seat_map.seats:
        c = (int(s.x), int(s.y))
        cv2.circle(vis, c, int(seat_map.max_dist), (0, 200, 255), t)
        cv2.circle(vis, c, max(3, int(5 * scale)), (0, 0, 255), -1)
        cv2.putText(vis, s.id, (c[0] + 6, c[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.7 * scale,
                    (255, 255, 255), t, cv2.LINE_AA)
    cv2.putText(vis, f"table {table} | seats {len(seat_map.seats)} | radius {seat_map.max_dist:.0f}px"
                     " | n=next table s=save q=quit", (10, int(30 * scale)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7 * scale, (0, 255, 0), t, cv2.LINE_AA)
    return vis


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("reference", type=Path, help="image or video from the fixed camera")
    p.add_argument("--out", type=Path, default=Path("runs/seats.json"))
    p.add_argument("--frame-at", type=float, default=0.0, help="seconds into a video")
    p.add_argument("--max-dist", type=float, default=80.0, help="minimum match radius in pixels")
    p.add_argument("--radius-widths", type=float, default=RADIUS_WIDTHS,
                   help="match radius in person box widths, if larger than --max-dist (0 = off)")
    p.add_argument("--auto", action="store_true", help="pre-fill seats from detected heads")
    p.add_argument("--imgsz", type=int, default=1280)
    args = p.parse_args(argv)

    frame = read_reference(args.reference, args.frame_at)
    h, w = frame.shape[:2]
    seats: list[Seat] = []
    if args.out.exists():
        seat_map = SeatMap.load(args.out).scaled((w, h))
        seats = list(seat_map.seats)
        args.max_dist = seat_map.max_dist
        args.radius_widths = seat_map.radius_widths
        print(f"Loaded {len(seats)} seats from {args.out}")
    elif args.auto:
        from ..sideview.detect import SideViewDetector

        det = SideViewDetector(imgsz=args.imgsz).detect(frame)
        seats = seats_from_points([person_head_point(p) for p in det.persons])
        print(f"Auto: {len(seats)} heads detected")

    state = {"seats": seats, "table_idx": 0, "max_dist": args.max_dist}

    def on_mouse(event, x, y, flags, param):
        table = table_letter(state["table_idx"])
        if event == cv2.EVENT_LBUTTONDOWN and flags & cv2.EVENT_FLAG_CTRLKEY:
            state["seats"] = relabel_nearest(state["seats"], x, y, table, state["max_dist"] * 2)
        elif event == cv2.EVENT_LBUTTONDOWN:
            state["seats"] = add_seat(state["seats"], x, y, table)
        elif event == cv2.EVENT_RBUTTONDOWN:
            state["seats"] = remove_nearest(state["seats"], x, y, state["max_dist"] * 2)

    win = "seat map"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(win, on_mouse)
    scale = max(w, h) / 1500
    while True:
        sm = SeatMap(state["seats"], (w, h), state["max_dist"], args.radius_widths)
        cv2.imshow(win, draw(frame, sm, table_letter(state["table_idx"]), scale))
        key = cv2.waitKey(30) & 0xFF
        if key in (ord("q"), 27):
            break
        if key == ord("n"):
            state["table_idx"] += 1
        elif key == ord("p"):
            state["table_idx"] = max(0, state["table_idx"] - 1)
        elif key in (ord("+"), ord("=")):
            state["max_dist"] *= 1.1
        elif key == ord("-"):
            state["max_dist"] /= 1.1
        elif key == ord("s"):
            args.out.parent.mkdir(parents=True, exist_ok=True)
            sm.save(args.out)
            print(f"Saved {len(sm.seats)} seats to {args.out}")
    cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    sys.exit(main())
