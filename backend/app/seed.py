"""Demo data for an empty database: the same as frontend_web/src/lib/sampleData.js (fictional names).

Set TIPI_SEED=0 to start with an empty database instead.
"""

from __future__ import annotations

import math
import sqlite3
from typing import Any

SAMPLE_NAMES = [
    "佐藤 陽向", "鈴木 結衣", "高橋 蓮", "田中 芽依", "伊藤 湊",
    "渡辺 葵", "山本 朔", "中村 凛", "小林 悠真", "加藤 陽菜",
    "吉田 颯太", "山田 澪", "佐々木 陸", "山口 心春", "松本 朝陽",
    "井上 莉子", "木村 律", "林 栞", "斎藤 晴", "清水 杏",
    "山崎 瑛太", "森 紬", "池田 碧", "橋本 結菜", "阿部 樹",
    "石川 彩花", "山下 昊", "中島 美咲", "前田 蒼", "藤田 優奈",
    "後藤 暖", "岡田 詩", "長谷川 奏太", "村上 琴音", "近藤 煌",
    "坂本 穂乃香", "遠藤 壮真", "青木 乃愛", "藤井 蒼空", "西村 千尋",
]
REGISTERED_COUNT = 16


def _round1(x: float) -> float:
    """JS Math.round(x * 10) / 10 (half rounds up)."""
    return math.floor(x * 10 + 0.5) / 10


def demo_students() -> list[dict[str, Any]]:
    out = []
    for i, name in enumerate(SAMPLE_NAMES):
        registered = i < REGISTERED_COUNT
        scores = {
            "E": _round1(2.5 + ((i * 1.3) % 4.5)),
            "A": _round1(3.0 + ((i * 1.7) % 4.0)),
            "C": _round1(2.5 + ((i * 1.1) % 4.5)),
            "N": _round1(2.0 + ((i * 1.9) % 4.5)),
            "O": _round1(3.0 + ((i * 1.5) % 4.0)),
        } if registered else None
        out.append({"id": str(251001 + i), "name": name, "registered": registered, "scores": scores})
    return out


def demo_history(students: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The sample's one history record (made by the old JS grouping: no tiers and no groups.json)."""
    def pick(start: int, stop: int) -> list[dict[str, Any]]:
        return [{"id": s["id"], "name": s["name"], "scores": dict(s["scores"])} for s in students[start:stop]]

    return [{
        "id": "hist-init-1",
        "createdAt": "2026/12/01 14:30",
        "groupSize": 5,
        "memberCount": 15,
        "layoutId": None,
        "groups": [
            {"name": "第1グループ", "members": pick(0, 5)},
            {"name": "第2グループ", "members": pick(5, 10)},
            {"name": "第3グループ", "members": pick(10, 15)},
        ],
    }]


def insert_demo_data(conn: sqlite3.Connection) -> None:
    """Insert the demo students and history (call inside a transaction on an empty database)."""
    from . import db

    students = demo_students()
    for s in students:
        db.insert_student(conn, s["id"], s["name"], s["registered"], s["scores"])
    for record in demo_history(students):
        db.insert_grouping(conn, record, None)
    db.set_group_size(conn, 5)
