"""Request bodies and their validation.

The models accept any JSON value per field (so FastAPI does not answer with its own 422 errors); the
functions below check the values in the same order as the front end's store.js and raise HTTPException
with the front end's exact Japanese messages.
"""

from __future__ import annotations

import math
import re
from typing import Any, Optional

from fastapi import HTTPException
from pydantic import BaseModel

# Messages shared with frontend_web/src/store.js (keep them identical).
MSG_STUDENT_ID = "学籍番号は6桁の数字で入力してください"
MSG_NAME = "名前を入力してください"
MSG_DUPLICATE_ID = "その学籍番号はすでに使用されています"
MSG_SCORES = "スコアは1〜7の範囲で入力してください"
MSG_NOT_FOUND = "対象の生徒が見つかりません"
MSG_DIAGNOSIS = "診断結果が正しくありません"
MSG_GROUP_SIZE = "グループ人数は2〜10人の整数で入力してください"
MSG_TOO_FEW = "グループ分けにはTIPI-J登録済みの生徒が2名以上必要です"
# Back-end only (no front-end equivalent).
MSG_GROUPING_NOT_FOUND = "対象のグループ分けが見つかりません"
MSG_NO_EXPORT = "このグループ分けには groups.json がありません"
MSG_BAD_REQUEST = "リクエストの形式が正しくありません"
# Sign-up: shared with frontend_web/src/pages/AuthPage.vue (keep them identical).
MSG_TEACHER_NAME = "氏名を入力してください"
MSG_EMAIL = "メールアドレスを正しく入力してください"
MSG_PASSWORD_REQUIRED = "パスワードを入力してください"
MSG_PASSWORD_SHORT = "パスワードは8文字以上にしてください"
MSG_PASSWORD_LONG = "パスワードは128文字以内にしてください"
MSG_DUPLICATE_EMAIL = "そのメールアドレスはすでに登録されています"
# Login: the same message for an unknown email and a wrong password (do not reveal which emails exist).
MSG_LOGIN_FAILED = "メールアドレスまたはパスワードが正しくありません"
MSG_LOGIN_REQUIRED = "ログインしてください"
# Student accounts (学籍番号 + password): shared with frontend_web/src/pages/AuthPage.vue (keep them identical).
MSG_STUDENT_NOT_IN_ROSTER = "この学籍番号は登録されていません。先生に確認してください"
MSG_STUDENT_ACCOUNT_EXISTS = "この学籍番号はすでに登録されています。ログインしてください"
MSG_STUDENT_LOGIN_FAILED = "学籍番号またはパスワードが正しくありません"
# A logged-in user calling the other role's API (403).
MSG_TEACHER_ONLY = "先生のアカウントでログインしてください"
MSG_STUDENT_ONLY = "生徒のアカウントでログインしてください"

ALL_MESSAGES = {
    MSG_STUDENT_ID, MSG_NAME, MSG_DUPLICATE_ID, MSG_SCORES, MSG_NOT_FOUND, MSG_DIAGNOSIS,
    MSG_GROUP_SIZE, MSG_TOO_FEW, MSG_GROUPING_NOT_FOUND, MSG_NO_EXPORT, MSG_BAD_REQUEST,
    MSG_TEACHER_NAME, MSG_EMAIL, MSG_PASSWORD_REQUIRED, MSG_PASSWORD_SHORT, MSG_PASSWORD_LONG,
    MSG_DUPLICATE_EMAIL, MSG_LOGIN_FAILED, MSG_LOGIN_REQUIRED, MSG_STUDENT_NOT_IN_ROSTER,
    MSG_STUDENT_ACCOUNT_EXISTS, MSG_STUDENT_LOGIN_FAILED, MSG_TEACHER_ONLY, MSG_STUDENT_ONLY,
}

PASSWORD_MIN, PASSWORD_MAX = 8, 128
NAME_MAX, EMAIL_MAX = 100, 254
EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")  # same as AuthPage.vue (use fullmatch)

TRAIT_KEYS = ("E", "A", "C", "N", "O")  # same order as attention.classlevel.roster.TRAITS
SCORE_MIN, SCORE_MAX = 1.0, 7.0
GROUP_SIZE_MIN, GROUP_SIZE_MAX = 2, 10
STUDENT_ID_RE = re.compile(r"[0-9]{6}")  # ASCII digits only, like JS /^\d{6}$/ (use fullmatch)


class StudentIn(BaseModel):
    id: Any = None
    name: Any = None
    registered: Any = False
    scores: Any = None


class ScoresIn(BaseModel):
    scores: Any = None


class GroupSizeIn(BaseModel):
    groupSize: Any = None


class SignupIn(BaseModel):
    name: Any = None
    email: Any = None
    password: Any = None


class LoginIn(BaseModel):
    email: Any = None
    password: Any = None


class StudentAuthIn(BaseModel):
    id: Any = None
    password: Any = None


def student_login_values(body: StudentAuthIn) -> tuple[str, str]:
    """(trimmed student id, password); empty strings when missing (the login then simply fails)."""
    password = body.password if isinstance(body.password, str) else ""
    return _text(body.id), password


def check_student_signup(body: StudentAuthIn) -> tuple[str, str]:
    """(student id, password) in AuthPage.vue's order; raises 400 with its message."""
    sid, password = student_login_values(body)
    if not STUDENT_ID_RE.fullmatch(sid):
        raise bad_request(MSG_STUDENT_ID)
    check_password(password)
    return sid, password


def check_password(password: str) -> None:
    if not password:
        raise bad_request(MSG_PASSWORD_REQUIRED)
    if len(password) < PASSWORD_MIN:
        raise bad_request(MSG_PASSWORD_SHORT)
    if len(password) > PASSWORD_MAX:
        raise bad_request(MSG_PASSWORD_LONG)


def login_values(body: LoginIn) -> tuple[str, str]:
    """(normalized email, password); empty strings when missing (the login then simply fails)."""
    email = _text(body.email).lower()
    password = body.password if isinstance(body.password, str) else ""
    return email, password


def check_signup(body: SignupIn) -> tuple[str, str, str]:
    """(name, normalized email, password) in AuthPage.vue's order; raises 400 with its message.

    The email is trimmed and lower-cased so the same address in another letter case is a duplicate.
    The password is used as typed (not trimmed).
    """
    name = _text(body.name)
    email = _text(body.email).lower()
    password = body.password if isinstance(body.password, str) else ""
    if not name or len(name) > NAME_MAX:
        raise bad_request(MSG_TEACHER_NAME)
    if len(email) > EMAIL_MAX or not EMAIL_RE.fullmatch(email):
        raise bad_request(MSG_EMAIL)
    check_password(password)
    return name, email, password


def bad_request(message: str, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail=message)


def _text(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (str, int)):
        return str(value).strip().strip("﻿").strip()
    return ""


def check_id_and_name(body: StudentIn) -> tuple[str, str]:
    """Trimmed (id, name); raises 400 with the store.js message."""
    sid = _text(body.id)
    name = _text(body.name)
    if not STUDENT_ID_RE.fullmatch(sid):
        raise bad_request(MSG_STUDENT_ID)
    if not name:
        raise bad_request(MSG_NAME)
    return sid, name


def clean_scores(scores: Any) -> Optional[dict[str, float]]:
    """{E,A,C,N,O} as floats if every trait is a number in 1..7, else None (like tipi.js isValidScores)."""
    if not isinstance(scores, dict):
        return None
    out: dict[str, float] = {}
    for k in TRAIT_KEYS:
        v = scores.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        v = float(v)
        if not math.isfinite(v) or not SCORE_MIN <= v <= SCORE_MAX:
            return None
        out[k] = v
    return out


def check_registration(body: StudentIn) -> tuple[bool, Optional[dict[str, float]]]:
    """(registered, scores or None); scores are required when registered."""
    registered = bool(body.registered)
    if not registered:
        return False, None
    scores = clean_scores(body.scores)
    if scores is None:
        raise bad_request(MSG_SCORES)
    return True, scores


def parse_group_size(raw: Any) -> Optional[int]:
    """Integer 2..10 (numbers or numeric strings, like grouping.js parseGroupSize), else None."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, str):
        if not raw.strip():
            return None
        try:
            raw = float(raw.strip())
        except ValueError:
            return None
    if isinstance(raw, float):
        if not math.isfinite(raw) or not raw.is_integer():
            return None
        raw = int(raw)
    if not isinstance(raw, int):
        return None
    return raw if GROUP_SIZE_MIN <= raw <= GROUP_SIZE_MAX else None


def validation_message(path: str, errors: list) -> str:
    """Message for a request FastAPI could not parse (malformed JSON, body not an object, ...)."""
    for e in errors:
        err = (e.get("ctx") or {}).get("error") if isinstance(e, dict) else None
        if err is not None and str(err) in ALL_MESSAGES:
            return str(err)
    if path == "/api/student/scores" or (path.startswith("/api/students") and path.endswith("/scores")):
        return MSG_DIAGNOSIS
    if path.startswith("/api/settings/group-size") or path.startswith("/api/groupings"):
        return MSG_GROUP_SIZE
    if path.startswith("/api/students"):
        return MSG_STUDENT_ID
    return MSG_BAD_REQUEST
