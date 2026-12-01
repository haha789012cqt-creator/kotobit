"""Password authentication, effective RBAC, and SQLite-backed sessions and AI quotas."""

import hashlib
import hmac
import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Response
from pydantic import TypeAdapter

from .config import get_settings
from .db import ensure_personal_deck, get_db, personal_deck_id, utc_timestamp
from .schemas import AdminUserDetail, PermissionKey, Phone, UserMe

SESSION_COOKIE = "kotobit_session"
SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")

PERMISSION_CATALOG = [
    {"key": "vocab.read", "label": "词库浏览与发音", "group": "词库", "description": "浏览词库、搜索例句、使用发音和分词"},
    {"key": "vocab.write", "label": "管理个人生词本与自建词库", "group": "词库", "description": "创建和管理个人词库、单词及例句"},
    {"key": "review.use", "label": "FSRS 间隔复习与统计", "group": "复习", "description": "使用个人复习队列和查看复习统计"},
    {"key": "ai.translate", "label": "AI 文本翻译", "group": "AI", "description": "翻译文本并提取词汇"},
    {"key": "ai.vision", "label": "AI 截图视觉翻译", "group": "AI", "description": "识别并翻译截图中的文字"},
    {"key": "ai.correct", "label": "AI 表达纠错", "group": "AI", "description": "纠正语句并推荐自然表达"},
    {"key": "ai.story", "label": "AI 阅读微短文", "group": "AI", "description": "用所选词汇生成短文"},
    {"key": "packs.import", "label": "导入内容词包", "group": "词包", "description": "导入 JSON 或 ZIP 词包"},
    {"key": "admin.access", "label": "进入管理后台", "group": "管理", "description": "管理用户、角色和配额"},
]
ALL_PERMISSION_KEYS = tuple(item["key"] for item in PERMISSION_CATALOG)
USER_SELECT = """
    SELECT u.*, r.name AS role_name, r.permissions_json AS role_permissions_json,
           r.daily_ai_quota AS role_daily_ai_quota
    FROM users u JOIN roles r ON r.id = u.role_id
"""
Db = Annotated[sqlite3.Connection, Depends(get_db)]
SessionCookie = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]


def _derive_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${salt.hex()}${_derive_password(password, salt).hex()}"


def verify_password(password: str, encoded: str) -> bool:
    if not 6 <= len(password) <= 128:
        return False
    try:
        algorithm, salt, digest = encoded.split("$")
        if algorithm != "scrypt" or len(salt) != 32 or len(digest) != 128:
            return False
        return hmac.compare_digest(_derive_password(password, bytes.fromhex(salt)), bytes.fromhex(digest))
    except ValueError:
        return False


def encode_permissions(permissions: list[PermissionKey] | None) -> str | None:
    return None if permissions is None else json.dumps(list(dict.fromkeys(permissions)))


def effective_permissions(role_id: str, role_permissions: list, override: list | None) -> list:
    if role_id == "admin":
        return list(ALL_PERMISSION_KEYS)
    return role_permissions if override is None else override


@dataclass(frozen=True)
class User:
    id: int
    permissions: list[PermissionKey]
    daily_ai_quota: int

    @property
    def personal_deck_id(self) -> str:
        return personal_deck_id(self.id)

    @property
    def can_admin(self) -> bool:
        return "admin.access" in self.permissions


def _user_access(row: sqlite3.Row) -> User:
    override = row["permissions_override_json"]
    permissions = effective_permissions(row["role_id"], json.loads(row["role_permissions_json"]),
                                        json.loads(override) if override is not None else None)
    quota = row["daily_ai_quota_override"]
    return User(row["id"], permissions, -1 if row["role_id"] == "admin" else (
        row["role_daily_ai_quota"] if quota is None else quota
    ))


def study_day_start(now: datetime) -> datetime:
    return now.astimezone(SHANGHAI).replace(hour=0, minute=0, second=0, microsecond=0)


def _day_bounds(now: datetime | None = None) -> tuple[str, str]:
    start = study_day_start(now or datetime.now(UTC))
    return tuple(bound.astimezone(UTC).isoformat(timespec="seconds") for bound in (start, start + timedelta(days=1)))


def _ai_used(conn: sqlite3.Connection, user_id: int, *, now: datetime | None = None, pending: bool = False) -> int:
    return conn.execute(
        "SELECT count(*) FROM ai_usage_logs WHERE user_id = ? AND created_at >= ? AND created_at < ? AND pending <= ?",
        (user_id, *_day_bounds(now), int(pending)),
    ).fetchone()[0]


def check_and_record_ai_quota(conn: sqlite3.Connection, user: User, feature: str) -> int:
    """Reserve quota before contacting the LLM; don't hold a write lock during the call."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        now = datetime.now(UTC)
        if user.daily_ai_quota == 0 or (
            user.daily_ai_quota > 0 and _ai_used(conn, user.id, now=now, pending=True) >= user.daily_ai_quota
        ):
            raise HTTPException(429, "Daily AI quota exceeded")
        return conn.execute(
            "INSERT INTO ai_usage_logs(user_id, feature, created_at, pending) VALUES (?, ?, ?, 1) RETURNING id",
            (user.id, feature, utc_timestamp(now)),
        ).fetchone()[0]


def finish_ai_usage(conn: sqlite3.Connection, reservation: int, *, successful: bool) -> None:
    with conn:
        if successful:
            conn.execute("UPDATE ai_usage_logs SET pending = 0 WHERE id = ?", (reservation,))
        else:
            conn.execute("DELETE FROM ai_usage_logs WHERE id = ? AND pending = 1", (reservation,))


def load_user(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute(f"{USER_SELECT} WHERE u.id = ?", (user_id,)).fetchone()


def user_me(conn: sqlite3.Connection, row: sqlite3.Row) -> UserMe:
    user = _user_access(row)
    fields = dict(row, permissions=user.permissions, daily_ai_quota=user.daily_ai_quota,
                  ai_used_today=_ai_used(conn, user.id), personal_deck_id=user.personal_deck_id)
    return UserMe.model_validate(fields)


def admin_user_details(conn: sqlite3.Connection, row: sqlite3.Row) -> AdminUserDetail:
    user = _user_access(row)
    override = row["permissions_override_json"]
    return AdminUserDetail.model_validate(dict(
        row, role_permissions=json.loads(row["role_permissions_json"]),
        permissions_override=json.loads(override) if override is not None else None,
        effective_permissions=user.permissions, effective_daily_ai_quota=user.daily_ai_quota,
        ai_used_today=_ai_used(conn, user.id),
    ))


def create_user(
    conn: sqlite3.Connection, *, phone: str, password_hash: str, display_name: str, role_id: str = "user",
    permissions_override: list[PermissionKey] | None = None, daily_ai_quota_override: int | None = None,
) -> int:
    """Allocate a user and saved deck without reassigning a legacy deck with a reserved slug."""
    values = (phone, password_hash, display_name, role_id, utc_timestamp(),
              encode_permissions(permissions_override), daily_ai_quota_override)
    while True:
        row = conn.execute(
            """INSERT INTO users (phone, password_hash, display_name, role_id, created_at,
                                  permissions_override_json, daily_ai_quota_override)
               VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(phone) DO NOTHING RETURNING id""", values,
        ).fetchone()
        if row is None:
            raise HTTPException(409, "Phone already registered")
        user_id = row["id"]
        if not conn.execute("SELECT 1 FROM decks WHERE id = ?", (personal_deck_id(user_id),)).fetchone():
            ensure_personal_deck(conn, user_id)
            return user_id
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))


def seed_auth(conn: sqlite3.Connection) -> int | None:
    conn.execute(
        """INSERT INTO roles (id, name, permissions_json, daily_ai_quota, is_system)
           VALUES ('admin', '管理员', ?, -1, 1) ON CONFLICT(id) DO UPDATE SET
           permissions_json = excluded.permissions_json, daily_ai_quota = -1, is_system = 1""",
        (json.dumps(ALL_PERMISSION_KEYS),),
    )
    conn.execute("INSERT INTO roles (id, name, is_system) VALUES ('user', '普通用户', 1) ON CONFLICT(id) DO NOTHING")
    settings = get_settings()
    phone, password = settings.ADMIN_PHONE.strip(), settings.ADMIN_PASSWORD.get_secret_value()
    admin_id = None
    if phone and password:
        phone = TypeAdapter(Phone).validate_python(phone)
        existing = conn.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()
        if existing:
            admin_id = existing["id"]
            conn.execute("UPDATE users SET role_id = 'admin', is_active = 1, display_name = ? WHERE id = ?",
                         (settings.ADMIN_DISPLAY_NAME, admin_id))
        else:
            if not 6 <= len(password) <= 128:
                raise ValueError("ADMIN_PASSWORD must contain 6–128 characters")
            admin_id = create_user(conn, phone=phone, password_hash=hash_password(password), role_id="admin",
                                   display_name=settings.ADMIN_DISPLAY_NAME)
    for row in conn.execute("SELECT id FROM users"):
        ensure_personal_deck(conn, row["id"])
    return admin_id


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def session_user(conn: sqlite3.Connection, token: str | None) -> sqlite3.Row | None:
    if not token:
        return None
    return conn.execute(
        f"{USER_SELECT} JOIN sessions s ON s.user_id = u.id "
        "WHERE s.token_hash = ? AND s.expires_at > ? AND u.is_active = 1",
        (_token_hash(token), utc_timestamp()),
    ).fetchone()


def get_current_user(conn: Db, token: SessionCookie = None) -> User:
    row = session_user(conn, token)
    if row is None:
        raise HTTPException(401, "Not authenticated")
    return _user_access(row)


def require_permission(perm_key: PermissionKey):
    def check(user: Annotated[User, Depends(get_current_user)]) -> User:
        if perm_key not in user.permissions:
            raise HTTPException(403, "Permission denied")
        return user

    return check


def revoke_session(conn: sqlite3.Connection, token: str | None) -> None:
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def start_session(conn: sqlite3.Connection, response: Response, user_id: int, previous_token: str | None) -> None:
    revoke_session(conn, previous_token)
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    ttl = timedelta(days=settings.SESSION_TTL_DAYS)
    conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                 (_token_hash(token), user_id, utc_timestamp(datetime.now(UTC) + ttl)))
    response.set_cookie(SESSION_COOKIE, token, max_age=int(ttl.total_seconds()), path="/",
                        httponly=True, secure=settings.COOKIE_SECURE, samesite="lax")


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=get_settings().COOKIE_SECURE, samesite="lax")
