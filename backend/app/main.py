"""FastAPI app for the TIPI-J web front end (frontend_web/).

    uvicorn backend.app.main:app --reload --port 8000      # from the repo root

API contract: see backend/README.md. Errors are {"detail": "<Japanese message>"} with 400 / 401 / 404 / 409,
using the same messages as frontend_web/src/store.js.

Every /api route except /api/auth/* needs a login (session cookie); without one the answer is 401.
Teachers (email + password) use every route except /api/student/*; students (学籍番号 + password) use only
/api/student/* (their own TIPI-J result). The other role gets 403.
"""

import json
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional, Union

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from attention.classlevel import seating

from . import auth, db, grouping, schemas
from .schemas import (MSG_DIAGNOSIS, MSG_DUPLICATE_EMAIL, MSG_DUPLICATE_ID, MSG_GROUP_SIZE, MSG_GROUPING_NOT_FOUND,
                      MSG_LOGIN_FAILED, MSG_LOGIN_REQUIRED, MSG_NO_EXPORT, MSG_NOT_FOUND,
                      MSG_STUDENT_ACCOUNT_EXISTS, MSG_STUDENT_LOGIN_FAILED, MSG_STUDENT_NOT_IN_ROSTER,
                      MSG_STUDENT_ONLY, MSG_TEACHER_ONLY, MSG_TOO_FEW, bad_request)

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = REPO_ROOT / "frontend_web" / "dist"
CORS_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


def get_conn(request: Request) -> Iterator[sqlite3.Connection]:
    """One SQLite connection per request (tables / demo data are created on the first one)."""
    conn = db.open_db(request.app.state.db_path, request.app.state.seed)
    try:
        yield conn
    finally:
        conn.close()


def current_teacher(request: Request, conn: sqlite3.Connection) -> Optional[dict]:
    """{id, name, email} of the logged-in teacher (from the session cookie), or None."""
    token = request.cookies.get(auth.SESSION_COOKIE)
    if not token:
        return None
    return db.session_teacher(conn, auth.token_hash(token), int(time.time()))


def current_student(request: Request, conn: sqlite3.Connection) -> Optional[dict]:
    """{id, name, registered, scores} of the logged-in student, or None."""
    token = request.cookies.get(auth.SESSION_COOKIE)
    if not token:
        return None
    return db.session_student(conn, auth.token_hash(token), int(time.time()))


def student_user(student: dict) -> dict:
    """What the front end gets for a logged-in student (teachers have no `role`: {id, name, email})."""
    return {"role": "student", **student}


def require_login(request: Request, conn: sqlite3.Connection = Depends(get_conn)) -> None:
    """App-wide dependency: every /api route except /api/auth/* answers 401 without a live session,
    and 403 when the session is the other role's (students: /api/student/* only)."""
    path = request.url.path
    if path.startswith("/api/auth/"):
        return
    teacher = current_teacher(request, conn)
    student = None if teacher else current_student(request, conn)
    if teacher is None and student is None:
        raise bad_request(MSG_LOGIN_REQUIRED, 401)
    if path.startswith("/api/student/"):
        if student is None:
            raise bad_request(MSG_STUDENT_ONLY, 403)
        request.state.student = student
    else:
        if teacher is None:
            raise bad_request(MSG_TEACHER_ONLY, 403)
        request.state.teacher = teacher


def start_session(conn: sqlite3.Connection, response: Response, teacher_id: Optional[int] = None,
                  student_id: Optional[str] = None) -> None:
    """Create a teacher or student session row (inside a transaction) and send its token as an HttpOnly cookie."""
    token = auth.new_session_token()
    now = int(time.time())
    created_at = datetime.now().astimezone().isoformat(timespec="seconds")
    if student_id is not None:
        db.create_student_session(conn, auth.token_hash(token), student_id, now, now + auth.SESSION_SECONDS,
                                  created_at)
    else:
        db.create_session(conn, auth.token_hash(token), teacher_id, now, now + auth.SESSION_SECONDS, created_at)
    # secure=False so it works on http://localhost; set it to True when the app is served over HTTPS.
    response.set_cookie(auth.SESSION_COOKIE, token, max_age=auth.SESSION_SECONDS, httponly=True,
                        samesite="lax", path="/", secure=False)


def create_app(db_path: Union[str, Path, None] = None, seed: Optional[bool] = None,
               serve_frontend: bool = True) -> FastAPI:
    """db_path: default $TIPI_DB_PATH or backend/data/tipi.db; seed: default TIPI_SEED != "0"."""
    app = FastAPI(title="TIPI-J グループ分け API", version="1.0", dependencies=[Depends(require_login)])
    app.state.db_path = db.resolve_db_path(db_path)
    app.state.seed = db.seed_enabled(seed)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": schemas.validation_message(request.url.path, exc.errors())},
                            status_code=400)

    # ------------------------------------------------------------ state

    @app.get("/api/state")
    def get_state(conn: sqlite3.Connection = Depends(get_conn)):
        return {
            "groupSize": db.get_group_size(conn),
            "students": db.list_students(conn),
            "history": db.list_history(conn),
        }

    # ------------------------------------------------------------ students

    @app.get("/api/students/next-id")
    def next_id(conn: sqlite3.Connection = Depends(get_conn)):
        return {"id": db.next_student_id(conn)}

    @app.post("/api/students")
    def create_student(body: schemas.StudentIn, conn: sqlite3.Connection = Depends(get_conn)):
        with db.transaction(conn):
            sid, name = schemas.check_id_and_name(body)
            if db.student_exists(conn, sid):
                raise bad_request(MSG_DUPLICATE_ID, 409)
            registered, scores = schemas.check_registration(body)
            return db.insert_student(conn, sid, name, registered, scores)

    @app.put("/api/students/{student_id}")
    def update_student(student_id: str, body: schemas.StudentIn, conn: sqlite3.Connection = Depends(get_conn)):
        with db.transaction(conn):
            sid, name = schemas.check_id_and_name(body)
            if sid != student_id and db.student_exists(conn, sid):
                raise bad_request(MSG_DUPLICATE_ID, 409)
            registered, scores = schemas.check_registration(body)
            student = db.update_student(conn, student_id, sid, name, registered, scores)
            if student is None:
                raise bad_request(MSG_NOT_FOUND, 404)
            return student

    @app.delete("/api/students/{student_id}", status_code=204)
    def delete_student(student_id: str, conn: sqlite3.Connection = Depends(get_conn)):
        with db.transaction(conn):
            if not db.delete_student(conn, student_id):
                raise bad_request(MSG_NOT_FOUND, 404)
        return Response(status_code=204)

    @app.put("/api/students/{student_id}/scores")
    def set_scores(student_id: str, body: schemas.ScoresIn, conn: sqlite3.Connection = Depends(get_conn)):
        with db.transaction(conn):
            if not db.student_exists(conn, student_id):
                raise bad_request(MSG_NOT_FOUND, 404)
            scores = schemas.clean_scores(body.scores)
            if scores is None:
                raise bad_request(MSG_DIAGNOSIS)
            return db.set_scores(conn, student_id, scores)

    # ------------------------------------------------------------ teacher accounts

    @app.post("/api/auth/signup", status_code=201)
    def signup(body: schemas.SignupIn, response: Response, conn: sqlite3.Connection = Depends(get_conn)):
        """Create a teacher account and log it in. Only a salted hash of the password is stored."""
        name, email, password = schemas.check_signup(body)
        password_hash = auth.hash_password(password)  # slow on purpose: done before the write lock
        created_at = datetime.now().astimezone().isoformat(timespec="seconds")
        try:
            with db.transaction(conn):
                if db.teacher_email_exists(conn, email):
                    raise bad_request(MSG_DUPLICATE_EMAIL, 409)
                teacher = db.insert_teacher(conn, name, email, password_hash, created_at)
                start_session(conn, response, teacher["id"])
                return teacher
        except sqlite3.IntegrityError:  # the same email inserted by a concurrent request
            raise bad_request(MSG_DUPLICATE_EMAIL, 409)

    @app.post("/api/auth/login")
    def login(body: schemas.LoginIn, response: Response, conn: sqlite3.Connection = Depends(get_conn)):
        """Check the email and password; on success start a session (cookie) and return {id, name, email}."""
        email, password = schemas.login_values(body)
        teacher = db.get_teacher_by_email(conn, email) if email else None
        if teacher is None:
            auth.hash_password(password)  # same work as a real check, so timing does not reveal unknown emails
            raise bad_request(MSG_LOGIN_FAILED, 401)
        if not password or not auth.verify_password(password, teacher["password_hash"]):
            raise bad_request(MSG_LOGIN_FAILED, 401)
        with db.transaction(conn):
            start_session(conn, response, teacher["id"])
        return {"id": teacher["id"], "name": teacher["name"], "email": teacher["email"]}

    @app.get("/api/auth/me")
    def me(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
        """The logged-in teacher {id, name, email} or student {role: "student", id, name, registered, scores}, or 401."""
        teacher = current_teacher(request, conn)
        if teacher is not None:
            return teacher
        student = current_student(request, conn)
        if student is not None:
            return student_user(student)
        raise bad_request(MSG_LOGIN_REQUIRED, 401)

    # ------------------------------------------------------------ student accounts

    @app.post("/api/auth/student/signup", status_code=201)
    def student_signup(body: schemas.StudentAuthIn, response: Response,
                       conn: sqlite3.Connection = Depends(get_conn)):
        """A student on the teacher's roster sets a password for their 学籍番号, and is logged in."""
        sid, password = schemas.check_student_signup(body)
        password_hash = auth.hash_password(password)  # slow on purpose: done before the write lock
        created_at = datetime.now().astimezone().isoformat(timespec="seconds")
        try:
            with db.transaction(conn):
                if not db.student_exists(conn, sid):
                    raise bad_request(MSG_STUDENT_NOT_IN_ROSTER, 404)
                if db.student_account_exists(conn, sid):
                    raise bad_request(MSG_STUDENT_ACCOUNT_EXISTS, 409)
                db.insert_student_account(conn, sid, password_hash, created_at)
                start_session(conn, response, student_id=sid)
                return student_user(db.get_student(conn, sid))
        except sqlite3.IntegrityError:  # the same id signed up by a concurrent request
            raise bad_request(MSG_STUDENT_ACCOUNT_EXISTS, 409)

    @app.post("/api/auth/student/login")
    def student_login(body: schemas.StudentAuthIn, response: Response,
                      conn: sqlite3.Connection = Depends(get_conn)):
        """Check the 学籍番号 and password; on success start a student session (cookie)."""
        sid, password = schemas.student_login_values(body)
        stored = db.get_student_password_hash(conn, sid) if sid else None
        if stored is None:
            auth.hash_password(password)  # same work as a real check, so timing does not reveal accounts
            raise bad_request(MSG_STUDENT_LOGIN_FAILED, 401)
        if not password or not auth.verify_password(password, stored):
            raise bad_request(MSG_STUDENT_LOGIN_FAILED, 401)
        with db.transaction(conn):
            start_session(conn, response, student_id=sid)
            return student_user(db.get_student(conn, sid))

    # ------------------------------------------------------------ the logged-in student's own diagnosis

    @app.put("/api/student/scores")
    def set_own_scores(request: Request, body: schemas.ScoresIn, conn: sqlite3.Connection = Depends(get_conn)):
        """Save the TIPI-J result of the logged-in student (only their own record) → {role, id, name, ...}."""
        scores = schemas.clean_scores(body.scores)
        if scores is None:
            raise bad_request(MSG_DIAGNOSIS)
        with db.transaction(conn):
            student = db.set_scores(conn, request.state.student["id"], scores)
            if student is None:
                raise bad_request(MSG_NOT_FOUND, 404)
            return student_user(student)

    @app.post("/api/auth/logout", status_code=204)
    def logout(request: Request, conn: sqlite3.Connection = Depends(get_conn)):
        """End the session (also when it was already gone) and clear the cookie."""
        token = request.cookies.get(auth.SESSION_COOKIE)
        if token:
            with db.transaction(conn):
                db.delete_session(conn, auth.token_hash(token))
        res = Response(status_code=204)
        res.delete_cookie(auth.SESSION_COOKIE, path="/", httponly=True, samesite="lax")
        return res

    # ------------------------------------------------------------ settings

    @app.put("/api/settings/group-size")
    def set_group_size(body: schemas.GroupSizeIn, conn: sqlite3.Connection = Depends(get_conn)):
        size = schemas.parse_group_size(body.groupSize)
        if size is None:
            raise bad_request(MSG_GROUP_SIZE)
        with db.transaction(conn):
            db.set_group_size(conn, size)
        return {"groupSize": size}

    # ------------------------------------------------------------ groupings

    @app.post("/api/groupings")
    def create_grouping(body: Optional[schemas.GroupSizeIn] = None,
                        conn: sqlite3.Connection = Depends(get_conn)):
        with db.transaction(conn):
            raw = body.groupSize if body is not None else None
            size = schemas.parse_group_size(db.get_group_size(conn) if raw is None else raw)
            if size is None:
                raise bad_request(MSG_GROUP_SIZE)
            pool = db.registered_pool(conn)
            if len(pool) < 2:
                raise bad_request(MSG_TOO_FEW)

            now = datetime.now().astimezone()
            ms = int(now.timestamp() * 1000)
            while db.grouping_id_taken(conn, f"hist-{ms}"):
                ms += 1
            layout_id = base = now.strftime("layout-%Y%m%d-%H%M%S")
            n = 2
            while db.layout_id_taken(conn, layout_id):
                layout_id, n = f"{base}-{n}", n + 1

            record, export = grouping.build_grouping(pool, size, now=now, record_id=f"hist-{ms}",
                                                     layout_id=layout_id, seed=ms)
            db.set_group_size(conn, size)
            db.insert_grouping(conn, record, export)
            return record

    @app.get("/api/groupings/{record_id}")
    def get_grouping(record_id: str, conn: sqlite3.Connection = Depends(get_conn)):
        record = db.get_grouping(conn, record_id)
        if record is None:
            raise bad_request(MSG_GROUPING_NOT_FOUND, 404)
        return record

    @app.get("/api/groupings/{record_id}/groups.json")
    def get_groups_json(record_id: str, conn: sqlite3.Connection = Depends(get_conn)):
        found, export = db.get_grouping_export(conn, record_id)
        if not found:
            raise bad_request(MSG_GROUPING_NOT_FOUND, 404)
        if export is None:
            raise bad_request(MSG_NO_EXPORT, 404)
        seating.validate_groups(export)  # only seats and pseudonymous ids may leave
        body = json.dumps(export, ensure_ascii=False, indent=2)
        filename = f"groups-{export['layout_id']}.json"
        return Response(content=body, media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    # ------------------------------------------------------------ built front end (after the API routes)

    if serve_frontend and FRONTEND_DIST.is_dir():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")

    return app


app = create_app()
