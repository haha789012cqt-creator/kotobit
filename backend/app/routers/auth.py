from fastapi import APIRouter, HTTPException, Response

from ..auth import (
    SessionCookie, clear_session_cookie, create_user, hash_password, load_user, revoke_session,
    session_user, start_session, user_me, verify_password,
)
from ..db import utc_timestamp
from ..schemas import Credentials, RegisterRequest, UserMe
from . import CredentialRoute, Db

router = APIRouter(prefix="/auth", tags=["auth"], route_class=CredentialRoute)


@router.post("/register", status_code=201)
def register(payload: RegisterRequest, response: Response, conn: Db, token: SessionCookie = None) -> UserMe:
    password_hash = hash_password(payload.password)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        user_id = create_user(conn, phone=payload.phone, password_hash=password_hash, display_name=payload.display_name)
        start_session(conn, response, user_id, token)
        return user_me(conn, load_user(conn, user_id))


@router.post("/login")
def login(payload: Credentials, response: Response, conn: Db, token: SessionCookie = None) -> UserMe:
    row = conn.execute("SELECT id, password_hash FROM users WHERE phone = ?", (payload.phone,)).fetchone()
    stored_hash = row["password_hash"] if row else _DUMMY_PASSWORD_HASH
    if not verify_password(payload.password, stored_hash) or row is None:
        raise HTTPException(401, "Invalid phone or password")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        user = load_user(conn, row["id"])
        if user is None or user["password_hash"] != stored_hash:
            raise HTTPException(401, "Invalid phone or password")
        if not user["is_active"]:
            raise HTTPException(403, "Account disabled")
        conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (utc_timestamp(), user["id"]))
        start_session(conn, response, user["id"], token)
        return user_me(conn, user)


_DUMMY_PASSWORD_HASH = f"scrypt${'00' * 16}${'00' * 64}"


@router.post("/logout", status_code=204)
def logout(conn: Db, token: SessionCookie = None) -> Response:
    with conn:
        revoke_session(conn, token)
    response = Response(status_code=204)
    clear_session_cookie(response)
    return response


@router.get("/me")
def me(conn: Db, token: SessionCookie = None) -> UserMe:
    row = session_user(conn, token)
    if row is None:
        raise HTTPException(401, "Not authenticated")
    return user_me(conn, row)
