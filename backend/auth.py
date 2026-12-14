import base64
import hashlib
import hmac
import os
import re
import secrets
import time
from typing import Optional

from fastapi import HTTPException, Request

from database import get_db

AUTH_PASSWORD = os.environ.get("AUTH_PASSWORD", "changeme")
DEFAULT_ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
PASSWORD_ITERATIONS = 210_000
SESSION_TTL_SECONDS = int(os.environ.get("SESSION_TTL_SECONDS", str(30 * 24 * 60 * 60)))
SESSION_SECRET = os.environ.get("SESSION_SECRET") or AUTH_PASSWORD


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = password_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except Exception:
        return False


def ensure_default_admin_user():
    db = get_db()
    try:
        row = db.execute("SELECT id FROM users WHERE username = ?", (DEFAULT_ADMIN_USERNAME,)).fetchone()
        if row:
            return
        db.execute(
            """INSERT INTO users (username, display_name, password_hash, role, active)
               VALUES (?, ?, ?, 'admin', 1)""",
            (DEFAULT_ADMIN_USERNAME, "Admin", hash_password(AUTH_PASSWORD)),
        )
        db.commit()
    finally:
        db.close()


def authenticate_user(username: str, password: str) -> Optional[dict]:
    db = get_db()
    try:
        row = db.execute(
            """SELECT id, username, display_name, password_hash, role, active
               FROM users WHERE username = ?""",
            (username,),
        ).fetchone()
        if not row or not row["active"]:
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        return {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
        }
    finally:
        db.close()


def get_user_by_username(username: str) -> Optional[dict]:
    db = get_db()
    try:
        row = db.execute(
            """SELECT id, username, display_name, role, active
               FROM users WHERE username = ?""",
            (username,),
        ).fetchone()
        if not row or not row["active"]:
            return None
        return {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"],
            "role": row["role"],
        }
    finally:
        db.close()


def create_session_token(username: str, expires_at: int | None = None) -> str:
    expires_at = expires_at or int(time.time()) + SESSION_TTL_SECONDS
    payload = f"{username}|{expires_at}"
    signature = hmac.new(
        SESSION_SECRET.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    token = f"{payload}|{signature}"
    return base64.urlsafe_b64encode(token.encode("utf-8")).decode("ascii")


def verify_session_token(token: str) -> Optional[dict]:
    try:
        raw = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
        username, expires_at_raw, signature = raw.rsplit("|", 2)
        payload = f"{username}|{expires_at_raw}"
        expected = hmac.new(
            SESSION_SECRET.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        if int(expires_at_raw) < int(time.time()):
            return None
        return get_user_by_username(username)
    except Exception:
        return None


def _enforce_mcp_route(request: Request, user: dict):
    if user.get("role") != "mcp":
        return user

    path = request.url.path
    method = request.method.upper()
    allowed = (
        method == "GET" and path in {
            "/api/requests",
        }
    ) or (
        method == "GET"
        and path == "/api/emails"
        and request.query_params.get("request_id")
    ) or (
        method == "GET"
        and re.fullmatch(r"/api/requests/\d+/mail-draft", path) is not None
    ) or (
        method == "POST" and path in {"/api/requests", "/api/emails"}
    ) or (
        method == "PUT"
        and re.fullmatch(r"/api/requests/\d+", path) is not None
    )
    if not allowed:
        raise HTTPException(status_code=403, detail="MCP account is not allowed on this route")
    return user


def verify_auth(request: Request):
    session = request.cookies.get("session")
    if session:
        user = verify_session_token(session)
        if user:
            return _enforce_mcp_route(request, user)

    auth = request.headers.get("Authorization", "")
    if auth.startswith("Basic "):
        try:
            decoded = base64.b64decode(auth[6:]).decode()
            username, password = decoded.split(":", 1)
            user = authenticate_user(username, password)
            if user:
                return _enforce_mcp_route(request, user)
        except HTTPException:
            raise
        except Exception:
            pass
    raise HTTPException(status_code=401, detail="Unauthorized")


def require_admin(request: Request):
    user = verify_auth(request)
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
