import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root: `backend` and `attention`

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import auth  # noqa: E402
from backend.app.main import create_app  # noqa: E402

SCORES = {"E": 4.0, "A": 4.5, "C": 3.5, "N": 2.0, "O": 5.5}
TEACHER = {"name": "テスト 先生", "email": "test-teacher@example.com", "password": "test-password"}


@pytest.fixture(autouse=True)
def fast_password_hashing(monkeypatch):
    """PBKDF2 with 600,000 rounds is slow on purpose; the tests use 1,000."""
    monkeypatch.setattr(auth, "ITERATIONS", 1000)


@contextmanager
def logged_in(app):
    """TestClient for `app` that has signed up (or logged in) as TEACHER, so the /api routes answer."""
    with TestClient(app) as c:
        res = c.post("/api/auth/signup", json=TEACHER)
        if res.status_code == 409:  # same database opened again
            res = c.post("/api/auth/login", json={"email": TEACHER["email"], "password": TEACHER["password"]})
        assert res.status_code in (200, 201), res.text
        yield c


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "tipi.db"


@pytest.fixture
def client(db_path):
    """Empty database (no demo data), a fresh file per test."""
    with logged_in(create_app(db_path=db_path, seed=False, serve_frontend=False)) as c:
        yield c


@pytest.fixture
def seeded_client(db_path):
    """Database with the demo data of frontend_web/src/lib/sampleData.js."""
    with logged_in(create_app(db_path=db_path, seed=True, serve_frontend=False)) as c:
        yield c


def add_student(client, sid, name=None, scores=None, registered=None):
    body = {"id": sid, "name": name or f"生徒{sid}",
            "registered": scores is not None if registered is None else registered, "scores": scores}
    return client.post("/api/students", json=body)


def pseudo_id(db_path, sid):
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute("SELECT pseudo_id FROM students WHERE id = ?", (sid,)).fetchone()
    finally:
        conn.close()
    return None if row is None else row[0]
