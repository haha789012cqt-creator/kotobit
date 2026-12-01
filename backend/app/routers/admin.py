import json
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response

from ..auth import (
    ALL_PERMISSION_KEYS, PERMISSION_CATALOG, USER_SELECT, User, admin_user_details, create_user,
    effective_permissions, encode_permissions, hash_password, load_user, require_permission,
)
from ..config import get_settings
from ..media_storage import StorageStatus, storage_status
from ..schemas import MAX_SQLITE_INTEGER, AdminUserCreate, AdminUserDetail, AdminUserPatch, RoleCreate, RoleDetail, RolePatch
from . import CredentialRoute, Db

admin_access = require_permission("admin.access")
Admin = Annotated[User, Depends(admin_access)]
UserId = Annotated[int, Path(gt=0, le=MAX_SQLITE_INTEGER)]
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(admin_access)], route_class=CredentialRoute)
ROLE_SELECT = """
    SELECT r.*, (SELECT count(*) FROM users u WHERE u.role_id = r.id) AS user_count FROM roles r
"""


@router.get("/storage")
def admin_storage() -> StorageStatus:
    return storage_status(get_settings().DATA_DIR)


def _role_or_404(conn: sqlite3.Connection, role_id: str) -> sqlite3.Row:
    role = conn.execute(f"{ROLE_SELECT} WHERE r.id = ?", (role_id,)).fetchone()
    if role is None:
        raise HTTPException(404, "Role not found")
    return role


def _role_detail(row: sqlite3.Row) -> RoleDetail:
    return RoleDetail.model_validate(dict(row, permissions=json.loads(row["permissions_json"])))


@router.get("/permissions")
def permissions() -> list[dict[str, str]]:
    return PERMISSION_CATALOG


@router.get("/roles")
def list_roles(conn: Db) -> list[RoleDetail]:
    return [_role_detail(row) for row in conn.execute(f"{ROLE_SELECT} ORDER BY r.id")]


@router.post("/roles", status_code=201)
def add_role(payload: RoleCreate, conn: Db) -> RoleDetail:
    with conn:
        result = conn.execute(
            """INSERT INTO roles (id, name, description, permissions_json, daily_ai_quota)
               VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING""",
            (payload.id, payload.name, payload.description, encode_permissions(payload.permissions), payload.daily_ai_quota),
        )
        if not result.rowcount:
            raise HTTPException(409, "Role ID already exists")
        return _role_detail(_role_or_404(conn, payload.id))


@router.patch("/roles/{role_id}")
def patch_role(role_id: str, payload: RolePatch, conn: Db, admin: Admin) -> RoleDetail:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        role = _role_or_404(conn, role_id)
        fields = payload.model_dump(exclude_unset=True)
        if role_id == "admin":
            fields.update(permissions=list(ALL_PERMISSION_KEYS), daily_ai_quota=-1)
        if "permissions" in fields:
            new_permissions = fields.pop("permissions")
            actor = load_user(conn, admin.id)
            if actor["role_id"] == role_id and actor["permissions_override_json"] is None and "admin.access" not in new_permissions:
                raise HTTPException(403, "Cannot remove your own admin access")
            fields["permissions_json"] = encode_permissions(new_permissions)
        if fields:
            assignments = ", ".join(f"{field} = :{field}" for field in fields)
            conn.execute(f"UPDATE roles SET {assignments} WHERE id = :id", dict(fields, id=role_id))
            role = _role_or_404(conn, role_id)
        return _role_detail(role)


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(role_id: str, conn: Db) -> Response:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        role = _role_or_404(conn, role_id)
        if role["is_system"]:
            raise HTTPException(403, "Cannot delete a system role")
        if role["user_count"]:
            raise HTTPException(409, "Role is assigned to users")
        conn.execute("DELETE FROM roles WHERE id = ?", (role_id,))
    return Response(status_code=204)


@router.get("/users")
def list_users(conn: Db) -> list[AdminUserDetail]:
    conn.execute("BEGIN")
    return [admin_user_details(conn, row) for row in conn.execute(f"{USER_SELECT} ORDER BY u.id")]


@router.post("/users", status_code=201)
def add_user(payload: AdminUserCreate, conn: Db) -> AdminUserDetail:
    password_hash = hash_password(payload.password)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        _role_or_404(conn, payload.role_id)
        user_id = create_user(conn, password_hash=password_hash, **payload.model_dump(exclude={"password"}))
        return admin_user_details(conn, load_user(conn, user_id))


@router.patch("/users/{user_id}")
def patch_user(user_id: UserId, payload: AdminUserPatch, conn: Db, admin: Admin) -> AdminUserDetail:
    fields = payload.model_dump(exclude_unset=True, exclude={"permissions_override", "password"})
    changed = payload.model_fields_set
    if "password" in changed:
        fields["password_hash"] = hash_password(payload.password)
    if "permissions_override" in changed:
        fields["permissions_override_json"] = encode_permissions(payload.permissions_override)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        user = load_user(conn, user_id)
        if user is None:
            raise HTTPException(404, "User not found")
        role = _role_or_404(conn, fields.get("role_id", user["role_id"]))
        if user_id == admin.id:
            override = fields.get("permissions_override_json", user["permissions_override_json"])
            permissions = effective_permissions(role["id"], json.loads(role["permissions_json"]),
                                                json.loads(override) if override is not None else None)
            if not fields.get("is_active", user["is_active"]) or "admin.access" not in permissions:
                raise HTTPException(403, "Cannot deactivate yourself or remove your own admin access")
        if fields:
            assignments = ", ".join(f"{field} = :{field}" for field in fields)
            conn.execute(f"UPDATE users SET {assignments} WHERE id = :id", dict(fields, id=user_id))
            if "password_hash" in fields or fields.get("is_active") is False:
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            user = load_user(conn, user_id)
        return admin_user_details(conn, user)
