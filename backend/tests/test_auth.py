"""Teacher accounts: sign-up (hashed password in SQLite), login, sessions and the login guard on /api."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.app.auth import SESSION_COOKIE, hash_password, token_hash, verify_password
from backend.app.main import create_app
from backend.app.schemas import (MSG_DUPLICATE_EMAIL, MSG_EMAIL, MSG_LOGIN_FAILED, MSG_LOGIN_REQUIRED,
                                 MSG_PASSWORD_LONG, MSG_PASSWORD_REQUIRED, MSG_PASSWORD_SHORT, MSG_TEACHER_NAME)

BODY = {"name": "山田 花子", "email": "Teacher@Example.com", "password": "password123"}


def teacher_row(db_path, email):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM teachers WHERE email = ?", (email,)).fetchone()
    finally:
        conn.close()


def test_signup_saves_the_account_with_a_hashed_password(client, db_path):
    res = client.post("/api/auth/signup", json=BODY)
    assert res.status_code == 201
    data = res.json()
    assert data == {"id": data["id"], "name": "山田 花子", "email": "teacher@example.com"}
    assert "password" not in res.text and "hash" not in res.text

    row = teacher_row(db_path, "teacher@example.com")
    assert row is not None
    assert row["name"] == "山田 花子"
    assert row["password_hash"] != BODY["password"]
    assert BODY["password"] not in row["password_hash"]
    assert row["password_hash"].startswith("pbkdf2_sha256$")
    assert verify_password(BODY["password"], row["password_hash"])
    assert not verify_password("wrong-password", row["password_hash"])


def test_same_email_in_another_case_is_a_duplicate(client):
    assert client.post("/api/auth/signup", json=BODY).status_code == 201
    res = client.post("/api/auth/signup", json={**BODY, "email": "  TEACHER@example.COM "})
    assert res.status_code == 409
    assert res.json() == {"detail": MSG_DUPLICATE_EMAIL}


@pytest.mark.parametrize("change, message", [
    ({"name": "   "}, MSG_TEACHER_NAME),
    ({"name": None}, MSG_TEACHER_NAME),
    ({"email": "not-an-email"}, MSG_EMAIL),
    ({"email": ""}, MSG_EMAIL),
    ({"password": ""}, MSG_PASSWORD_REQUIRED),
    ({"password": 12345678}, MSG_PASSWORD_REQUIRED),
    ({"password": "short"}, MSG_PASSWORD_SHORT),
    ({"password": "x" * 129}, MSG_PASSWORD_LONG),
])
def test_invalid_signup_is_rejected_and_not_saved(client, db_path, change, message):
    res = client.post("/api/auth/signup", json={**BODY, **change})
    assert res.status_code == 400
    assert res.json() == {"detail": message}
    assert teacher_row(db_path, "teacher@example.com") is None


def test_malformed_body_is_a_400(client):
    res = client.post("/api/auth/signup", content="not json", headers={"Content-Type": "application/json"})
    assert res.status_code == 400


def test_hashes_are_salted():
    a, b = hash_password("password123", iterations=1000), hash_password("password123", iterations=1000)
    assert a != b
    assert verify_password("password123", a) and verify_password("password123", b)
    assert not verify_password("password123", "garbage")


# ---------------------------------------------------------------- login and sessions

@pytest.fixture
def anon(db_path):
    """A client with no login (same database as `client` when both are used)."""
    with TestClient(create_app(db_path=db_path, seed=False, serve_frontend=False)) as c:
        yield c


def sessions(db_path):
    conn = sqlite3.connect(str(db_path))
    try:
        return conn.execute("SELECT token_hash, expires_at FROM sessions").fetchall()
    finally:
        conn.close()


@pytest.mark.parametrize("method, path", [
    ("GET", "/api/state"), ("GET", "/api/students/next-id"), ("POST", "/api/students"),
    ("DELETE", "/api/students/251001"), ("PUT", "/api/settings/group-size"), ("POST", "/api/groupings"),
    ("GET", "/api/groupings/hist-1/groups.json"),
])
def test_data_api_needs_a_login(anon, method, path):
    res = anon.request(method, path, json={})
    assert res.status_code == 401
    assert res.json() == {"detail": MSG_LOGIN_REQUIRED}


def test_me_without_login_is_401(anon):
    res = anon.get("/api/auth/me")
    assert res.status_code == 401 and res.json() == {"detail": MSG_LOGIN_REQUIRED}


def test_signup_logs_in(anon):
    res = anon.post("/api/auth/signup", json=BODY)
    assert res.status_code == 201
    cookie = res.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert anon.get("/api/auth/me").json() == res.json()
    assert anon.get("/api/state").status_code == 200


def test_login_with_the_right_password(anon, db_path):
    anon.post("/api/auth/signup", json=BODY)
    anon.cookies.clear()
    assert anon.get("/api/state").status_code == 401

    res = anon.post("/api/auth/login", json={"email": " TEACHER@example.com ", "password": BODY["password"]})
    assert res.status_code == 200
    assert res.json() == {"id": res.json()["id"], "name": "山田 花子", "email": "teacher@example.com"}
    assert "password" not in res.text and "hash" not in res.text
    assert anon.get("/api/state").status_code == 200

    token = anon.cookies.get(SESSION_COOKIE)
    stored = [row[0] for row in sessions(db_path)]
    assert token not in stored  # only the SHA-256 of the cookie is kept
    assert token_hash(token) in stored


@pytest.mark.parametrize("email, password", [
    ("teacher@example.com", "wrong-password"),
    ("nobody@example.com", "password123"),
    ("teacher@example.com", ""),
    ("", ""),
])
def test_login_failures_look_the_same(anon, email, password):
    anon.post("/api/auth/signup", json=BODY)
    anon.cookies.clear()
    res = anon.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 401
    assert res.json() == {"detail": MSG_LOGIN_FAILED}
    assert "set-cookie" not in res.headers
    assert anon.get("/api/state").status_code == 401


def test_logout_ends_the_session(anon, db_path):
    anon.post("/api/auth/signup", json=BODY)
    token = anon.cookies.get(SESSION_COOKIE)
    res = anon.post("/api/auth/logout")
    assert res.status_code == 204
    assert sessions(db_path) == []
    # the old cookie no longer works, even if the browser kept it
    anon.cookies.set(SESSION_COOKIE, token)
    assert anon.get("/api/state").status_code == 401
    assert anon.post("/api/auth/logout").status_code == 204  # logging out twice is fine


def test_expired_session_is_rejected(anon, db_path):
    anon.post("/api/auth/signup", json=BODY)
    assert anon.get("/api/state").status_code == 200
    conn = sqlite3.connect(str(db_path))
    conn.execute("UPDATE sessions SET expires_at = 0")
    conn.commit()
    conn.close()
    assert anon.get("/api/state").status_code == 401
    assert anon.get("/api/auth/me").status_code == 401


def test_made_up_cookie_is_rejected(anon):
    anon.cookies.set(SESSION_COOKIE, "made-up-token")
    assert anon.get("/api/state").status_code == 401
