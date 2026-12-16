"""Passwords and login sessions for teacher accounts (standard library only).

Password format: "pbkdf2_sha256$<iterations>$<salt hex>$<hash hex>", with a random 16-byte salt per account.
Session tokens: random (secrets.token_urlsafe) and sent only in an HttpOnly cookie; the database keeps only
their SHA-256, so a copy of the database cannot be used to log in.
The plain password and the raw token are never stored, logged or returned in a body.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Optional

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 600_000  # OWASP recommendation for PBKDF2-HMAC-SHA256 (tests lower it via monkeypatch)
SALT_BYTES = 16

SESSION_COOKIE = "tipi_session"
SESSION_SECONDS = 7 * 24 * 60 * 60  # a login lasts 7 days


def hash_password(password: str, *, iterations: Optional[int] = None) -> str:
    iterations = iterations or ITERATIONS  # read at call time so tests can lower ITERATIONS
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{ALGORITHM}${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """True if `password` matches a value made by hash_password (constant-time comparison)."""
    try:
        algorithm, iterations, salt_hex, hash_hex = stored.split("$")
        if algorithm != ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), hash_hex)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
