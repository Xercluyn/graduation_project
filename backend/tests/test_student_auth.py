"""Student accounts (学籍番号 + password): sign-up only for students on the roster, login, and the role guard."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.app.auth import verify_password
from backend.app.main import create_app
from backend.app.schemas import (MSG_DIAGNOSIS, MSG_LOGIN_REQUIRED, MSG_PASSWORD_SHORT, MSG_STUDENT_ACCOUNT_EXISTS,
                                 MSG_STUDENT_ID, MSG_STUDENT_LOGIN_FAILED, MSG_STUDENT_NOT_IN_ROSTER,
                                 MSG_STUDENT_ONLY, MSG_TEACHER_ONLY)

from .conftest import SCORES, add_student, logged_in

SID = "251001"
STUDENT = {"id": SID, "password": "student-pass"}


@pytest.fixture
def app(db_path):
    return create_app(db_path=db_path, seed=False, serve_frontend=False)


@pytest.fixture
def teacher(app):
    """Teacher client with one student (251001, no scores yet) on the roster."""
    with logged_in(app) as c:
        assert add_student(c, SID, name="佐藤 陽向").status_code == 200
        yield c


@pytest.fixture
def student(app, teacher):
    """A separate browser that signed up as the student 251001."""
    with TestClient(app) as c:
        res = c.post("/api/auth/student/signup", json=STUDENT)
        assert res.status_code == 201, res.text
        yield c


def account_row(db_path, sid):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM student_accounts WHERE student_id = ?", (sid,)).fetchone()
    finally:
        conn.close()


def test_signup_stores_a_hashed_password_and_logs_in(app, teacher, db_path):
    with TestClient(app) as c:
        res = c.post("/api/auth/student/signup", json=STUDENT)
        assert res.status_code == 201
        assert res.json() == {"role": "student", "id": SID, "name": "佐藤 陽向", "registered": False, "scores": None}
        assert "password" not in res.text
        row = account_row(db_path, SID)
        assert row["password_hash"] != STUDENT["password"]
        assert verify_password(STUDENT["password"], row["password_hash"])
        assert c.get("/api/auth/me").json()["role"] == "student"


@pytest.mark.parametrize("body, status, message", [
    ({"id": "999999", "password": "student-pass"}, 404, MSG_STUDENT_NOT_IN_ROSTER),
    ({"id": "25100", "password": "student-pass"}, 400, MSG_STUDENT_ID),
    ({"id": SID, "password": "short"}, 400, MSG_PASSWORD_SHORT),
])
def test_signup_is_rejected(app, teacher, db_path, body, status, message):
    with TestClient(app) as c:
        res = c.post("/api/auth/student/signup", json=body)
        assert res.status_code == status
        assert res.json() == {"detail": message}
    assert account_row(db_path, SID) is None


def test_second_signup_for_the_same_id_is_a_conflict(app, student):
    with TestClient(app) as c:
        res = c.post("/api/auth/student/signup", json={"id": SID, "password": "another-pass"})
        assert res.status_code == 409
        assert res.json() == {"detail": MSG_STUDENT_ACCOUNT_EXISTS}


def test_login_checks_the_password(app, student):
    with TestClient(app) as c:
        for body in ({"id": SID, "password": "wrong-pass"}, {"id": "251002", "password": "student-pass"}):
            res = c.post("/api/auth/student/login", json=body)
            assert res.status_code == 401
            assert res.json() == {"detail": MSG_STUDENT_LOGIN_FAILED}
        res = c.post("/api/auth/student/login", json=STUDENT)
        assert res.status_code == 200
        assert res.json()["id"] == SID


def test_student_saves_only_their_own_scores(student, teacher):
    res = student.put("/api/student/scores", json={"scores": SCORES})
    assert res.status_code == 200
    assert res.json() == {"role": "student", "id": SID, "name": "佐藤 陽向", "registered": True, "scores": SCORES}
    assert student.get("/api/auth/me").json()["scores"] == SCORES
    saved = next(s for s in teacher.get("/api/state").json()["students"] if s["id"] == SID)
    assert saved["registered"] is True and saved["scores"] == SCORES

    res = student.put("/api/student/scores", json={"scores": {**SCORES, "E": 9}})
    assert res.status_code == 400
    assert res.json() == {"detail": MSG_DIAGNOSIS}


@pytest.mark.parametrize("method, path", [
    ("GET", "/api/state"),
    ("GET", "/api/students/next-id"),
    ("PUT", f"/api/students/{SID}/scores"),
    ("POST", "/api/groupings"),
])
def test_student_cannot_use_the_teacher_api(student, method, path):
    res = student.request(method, path, json={"scores": SCORES})
    assert res.status_code == 403
    assert res.json() == {"detail": MSG_TEACHER_ONLY}


def test_teacher_cannot_use_the_student_api(teacher):
    res = teacher.put("/api/student/scores", json={"scores": SCORES})
    assert res.status_code == 403
    assert res.json() == {"detail": MSG_STUDENT_ONLY}


def test_student_api_needs_a_login(app):
    with TestClient(app) as c:
        res = c.put("/api/student/scores", json={"scores": SCORES})
        assert res.status_code == 401
        assert res.json() == {"detail": MSG_LOGIN_REQUIRED}


def test_account_follows_an_id_change_and_goes_with_the_student(student, teacher, db_path):
    res = teacher.put(f"/api/students/{SID}", json={"id": "251050", "name": "佐藤 陽向", "registered": False})
    assert res.status_code == 200
    assert account_row(db_path, "251050") is not None
    assert student.get("/api/auth/me").json()["id"] == "251050"

    assert teacher.delete("/api/students/251050").status_code == 204
    assert account_row(db_path, "251050") is None
    assert student.get("/api/auth/me").status_code == 401


def test_logout_ends_the_student_session(student):
    assert student.post("/api/auth/logout").status_code == 204
    assert student.get("/api/auth/me").status_code == 401
