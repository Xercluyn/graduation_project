"""SQLite storage (standard library sqlite3), one connection per request.

Tables:
  students(id, name, registered, E, A, C, N, O, pseudo_id, seq)
      pseudo_id = s001, s002, ... assigned on insert from the `next_pseudo` setting and never reused;
      seq is the same counter and gives the insertion order (kept when the student id is edited).
  settings(key, value)   group_size, next_pseudo, initialized
  groupings(seq, id, created_at, group_size, member_count, layout_id, payload, export)
      payload = the teacher-facing record (JSON), export = the pseudonymous groups.json body (JSON or NULL).
  teachers(id, name, email, password_hash, created_at)
      accounts made on the sign-up page. email is stored lower-cased and is unique; password_hash is
      "pbkdf2_sha256$<iterations>$<salt hex>$<hash hex>" (see backend/app/auth.py), never the password.
  sessions(token_hash, teacher_id, created_at, expires_at)
      logins. token_hash = SHA-256 of the cookie value (the raw token is not stored); expires_at = unix seconds.
  student_accounts(student_id, password_hash, created_at)
      a student's own login (学籍番号 + password), made on the student sign-up page. Only a student already in
      `students` can make one; it follows the student when the teacher edits the id and goes when the student
      is deleted (ON UPDATE / DELETE CASCADE).
  student_sessions(token_hash, student_id, created_at, expires_at)
      student logins, like `sessions` (the same cookie; a token is in one table or the other).

The connection runs in autocommit mode; writes go through `transaction()` (BEGIN IMMEDIATE ... COMMIT).
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from .schemas import TRAIT_KEYS

DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "tipi.db"
DEFAULT_GROUP_SIZE = 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    registered INTEGER NOT NULL DEFAULT 0 CHECK (registered IN (0, 1)),
    E REAL, A REAL, C REAL, N REAL, O REAL,
    pseudo_id  TEXT NOT NULL UNIQUE,
    seq        INTEGER NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS groupings (
    seq          INTEGER PRIMARY KEY AUTOINCREMENT,
    id           TEXT NOT NULL UNIQUE,
    created_at   TEXT NOT NULL,
    group_size   INTEGER NOT NULL,
    member_count INTEGER NOT NULL,
    layout_id    TEXT,
    payload      TEXT NOT NULL,
    export       TEXT
);
CREATE TABLE IF NOT EXISTS teachers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    teacher_id INTEGER NOT NULL REFERENCES teachers(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS student_accounts (
    student_id    TEXT PRIMARY KEY REFERENCES students(id) ON UPDATE CASCADE ON DELETE CASCADE,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS student_sessions (
    token_hash TEXT PRIMARY KEY,
    student_id TEXT NOT NULL REFERENCES students(id) ON UPDATE CASCADE ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
"""


def resolve_db_path(path: Optional[os.PathLike | str] = None) -> Path:
    if path:
        return Path(path)
    env = os.environ.get("TIPI_DB_PATH")
    return Path(env) if env else DEFAULT_DB_PATH


def seed_enabled(seed: Optional[bool] = None) -> bool:
    if seed is not None:
        return seed
    return os.environ.get("TIPI_SEED", "1").strip() != "0"


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: FastAPI may run a sync dependency and the route in different worker threads.
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def init_db(conn: sqlite3.Connection, seed: bool) -> None:
    """Create the tables; on the very first start also the settings and (if `seed`) the demo data."""
    conn.executescript(SCHEMA)
    if get_setting(conn, "initialized") is not None:
        return
    with transaction(conn):
        if get_setting(conn, "initialized") is not None:  # another request won the race
            return
        set_setting(conn, "group_size", str(DEFAULT_GROUP_SIZE))
        if get_setting(conn, "next_pseudo") is None:
            set_setting(conn, "next_pseudo", "1")
        if seed:
            from .seed import insert_demo_data
            insert_demo_data(conn)
        set_setting(conn, "initialized", "1")


def open_db(path: Optional[os.PathLike | str] = None, seed: Optional[bool] = None) -> sqlite3.Connection:
    conn = connect(resolve_db_path(path))
    try:
        init_db(conn, seed_enabled(seed))
    except BaseException:
        conn.close()
        raise
    return conn


# ---------------------------------------------------------------- settings

def get_setting(conn: sqlite3.Connection, key: str) -> Optional[str]:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return None if row is None else row["value"]


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def get_group_size(conn: sqlite3.Connection) -> int:
    raw = get_setting(conn, "group_size")
    try:
        return int(raw) if raw is not None else DEFAULT_GROUP_SIZE
    except ValueError:
        return DEFAULT_GROUP_SIZE


def set_group_size(conn: sqlite3.Connection, size: int) -> None:
    set_setting(conn, "group_size", str(int(size)))


# ---------------------------------------------------------------- students

def _student(row: sqlite3.Row) -> dict[str, Any]:
    scores = None
    if row["registered"] and all(row[k] is not None for k in TRAIT_KEYS):
        scores = {k: row[k] for k in TRAIT_KEYS}
    return {"id": row["id"], "name": row["name"], "registered": scores is not None, "scores": scores}


def list_students(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [_student(r) for r in conn.execute("SELECT * FROM students ORDER BY seq")]


def get_student(conn: sqlite3.Connection, student_id: str) -> Optional[dict[str, Any]]:
    row = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
    return None if row is None else _student(row)


def student_exists(conn: sqlite3.Connection, student_id: str) -> bool:
    return conn.execute("SELECT 1 FROM students WHERE id = ?", (student_id,)).fetchone() is not None


def get_pseudo_id(conn: sqlite3.Connection, student_id: str) -> Optional[str]:
    row = conn.execute("SELECT pseudo_id FROM students WHERE id = ?", (student_id,)).fetchone()
    return None if row is None else row["pseudo_id"]


def _score_values(scores: Optional[dict[str, float]]) -> list[Optional[float]]:
    return [None if scores is None else float(scores[k]) for k in TRAIT_KEYS]


def insert_student(conn: sqlite3.Connection, student_id: str, name: str, registered: bool,
                   scores: Optional[dict[str, float]]) -> dict[str, Any]:
    """Insert with the next pseudonymous id (call inside a transaction)."""
    n = int(get_setting(conn, "next_pseudo") or "1")
    set_setting(conn, "next_pseudo", str(n + 1))
    registered = bool(registered and scores is not None)
    conn.execute(
        "INSERT INTO students (id, name, registered, E, A, C, N, O, pseudo_id, seq) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (student_id, name, int(registered), *_score_values(scores if registered else None), f"s{n:03d}", n),
    )
    return get_student(conn, student_id)  # type: ignore[return-value]


def update_student(conn: sqlite3.Connection, original_id: str, student_id: str, name: str,
                   registered: bool, scores: Optional[dict[str, float]]) -> Optional[dict[str, Any]]:
    """Update (the id may change; pseudo_id and order stay). None if `original_id` does not exist."""
    registered = bool(registered and scores is not None)
    cur = conn.execute(
        "UPDATE students SET id = ?, name = ?, registered = ?, E = ?, A = ?, C = ?, N = ?, O = ? WHERE id = ?",
        (student_id, name, int(registered), *_score_values(scores if registered else None), original_id),
    )
    if cur.rowcount == 0:
        return None
    return get_student(conn, student_id)


def delete_student(conn: sqlite3.Connection, student_id: str) -> bool:
    return conn.execute("DELETE FROM students WHERE id = ?", (student_id,)).rowcount > 0


def set_scores(conn: sqlite3.Connection, student_id: str, scores: dict[str, float]) -> Optional[dict[str, Any]]:
    cur = conn.execute(
        "UPDATE students SET registered = 1, E = ?, A = ?, C = ?, N = ?, O = ? WHERE id = ?",
        (*_score_values(scores), student_id),
    )
    if cur.rowcount == 0:
        return None
    return get_student(conn, student_id)


def next_student_id(conn: sqlite3.Connection) -> str:
    nums = []
    for (sid,) in conn.execute("SELECT id FROM students"):
        try:
            nums.append(int(sid))
        except ValueError:
            pass
    return str(max(nums) + 1) if nums else "251001"


def registered_pool(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Registered students with scores, in insertion order: {id, name, pseudo_id, scores}."""
    rows = conn.execute(
        "SELECT * FROM students WHERE registered = 1 AND E IS NOT NULL AND A IS NOT NULL "
        "AND C IS NOT NULL AND N IS NOT NULL AND O IS NOT NULL ORDER BY seq")
    return [{"id": r["id"], "name": r["name"], "pseudo_id": r["pseudo_id"],
             "scores": {k: r[k] for k in TRAIT_KEYS}} for r in rows]


# ---------------------------------------------------------------- groupings

def grouping_id_taken(conn: sqlite3.Connection, record_id: str) -> bool:
    return conn.execute("SELECT 1 FROM groupings WHERE id = ?", (record_id,)).fetchone() is not None


def layout_id_taken(conn: sqlite3.Connection, layout_id: str) -> bool:
    return conn.execute("SELECT 1 FROM groupings WHERE layout_id = ?", (layout_id,)).fetchone() is not None


def insert_grouping(conn: sqlite3.Connection, record: dict[str, Any], export: Optional[dict[str, Any]]) -> None:
    conn.execute(
        "INSERT INTO groupings (id, created_at, group_size, member_count, layout_id, payload, export) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (record["id"], record["createdAt"], record["groupSize"], record["memberCount"], record.get("layoutId"),
         json.dumps(record, ensure_ascii=False),
         None if export is None else json.dumps(export, ensure_ascii=False)),
    )


def list_history(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Teacher-facing records, newest first."""
    return [json.loads(r["payload"]) for r in conn.execute("SELECT payload FROM groupings ORDER BY seq DESC")]


def get_grouping(conn: sqlite3.Connection, record_id: str) -> Optional[dict[str, Any]]:
    row = conn.execute("SELECT payload FROM groupings WHERE id = ?", (record_id,)).fetchone()
    return None if row is None else json.loads(row["payload"])


def get_grouping_export(conn: sqlite3.Connection, record_id: str) -> tuple[bool, Optional[dict[str, Any]]]:
    """(record exists, groups.json body or None)."""
    row = conn.execute("SELECT export FROM groupings WHERE id = ?", (record_id,)).fetchone()
    if row is None:
        return False, None
    return True, (None if row["export"] is None else json.loads(row["export"]))


# ---------------------------------------------------------------- teachers (sign-up)

def teacher_email_exists(conn: sqlite3.Connection, email: str) -> bool:
    """`email` must already be normalized (trimmed, lower-cased)."""
    return conn.execute("SELECT 1 FROM teachers WHERE email = ?", (email,)).fetchone() is not None


def insert_teacher(conn: sqlite3.Connection, name: str, email: str, password_hash: str,
                   created_at: str) -> dict[str, Any]:
    """Insert an account (call inside a transaction). Returns {id, name, email}, never the hash."""
    cur = conn.execute(
        "INSERT INTO teachers (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
        (name, email, password_hash, created_at),
    )
    return {"id": cur.lastrowid, "name": name, "email": email}


def get_teacher_by_email(conn: sqlite3.Connection, email: str) -> Optional[dict[str, Any]]:
    """{id, name, email, password_hash} or None. Only for checking a login; never send the hash out."""
    row = conn.execute("SELECT id, name, email, password_hash FROM teachers WHERE email = ?", (email,)).fetchone()
    return None if row is None else dict(row)


# ---------------------------------------------------------------- sessions (login)

def create_session(conn: sqlite3.Connection, token_hash: str, teacher_id: int, now: int, expires_at: int,
                   created_at: str) -> None:
    """Store a login (also drops expired ones). Call inside a transaction."""
    conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
    conn.execute("INSERT INTO sessions (token_hash, teacher_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                 (token_hash, teacher_id, created_at, expires_at))


def session_teacher(conn: sqlite3.Connection, token_hash: str, now: int) -> Optional[dict[str, Any]]:
    """{id, name, email} of a live session, or None if unknown or expired."""
    row = conn.execute(
        "SELECT t.id, t.name, t.email FROM sessions s JOIN teachers t ON t.id = s.teacher_id "
        "WHERE s.token_hash = ? AND s.expires_at > ?", (token_hash, now)).fetchone()
    return None if row is None else dict(row)


def delete_session(conn: sqlite3.Connection, token_hash: str) -> None:
    """End a teacher or student login."""
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
    conn.execute("DELETE FROM student_sessions WHERE token_hash = ?", (token_hash,))


# ---------------------------------------------------------------- student accounts (学籍番号 + password)

def student_account_exists(conn: sqlite3.Connection, student_id: str) -> bool:
    return conn.execute("SELECT 1 FROM student_accounts WHERE student_id = ?", (student_id,)).fetchone() is not None


def insert_student_account(conn: sqlite3.Connection, student_id: str, password_hash: str, created_at: str) -> None:
    """Call inside a transaction, after checking that the student exists and has no account yet."""
    conn.execute("INSERT INTO student_accounts (student_id, password_hash, created_at) VALUES (?, ?, ?)",
                 (student_id, password_hash, created_at))


def get_student_password_hash(conn: sqlite3.Connection, student_id: str) -> Optional[str]:
    """Only for checking a login; never send the hash out."""
    row = conn.execute("SELECT password_hash FROM student_accounts WHERE student_id = ?", (student_id,)).fetchone()
    return None if row is None else row["password_hash"]


def create_student_session(conn: sqlite3.Connection, token_hash: str, student_id: str, now: int, expires_at: int,
                           created_at: str) -> None:
    """Store a student login (also drops expired ones). Call inside a transaction."""
    conn.execute("DELETE FROM student_sessions WHERE expires_at <= ?", (now,))
    conn.execute("INSERT INTO student_sessions (token_hash, student_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                 (token_hash, student_id, created_at, expires_at))


def session_student(conn: sqlite3.Connection, token_hash: str, now: int) -> Optional[dict[str, Any]]:
    """{id, name, registered, scores} of the student of a live session, or None."""
    row = conn.execute(
        "SELECT st.* FROM student_sessions s JOIN students st ON st.id = s.student_id "
        "WHERE s.token_hash = ? AND s.expires_at > ?", (token_hash, now)).fetchone()
    return None if row is None else _student(row)
