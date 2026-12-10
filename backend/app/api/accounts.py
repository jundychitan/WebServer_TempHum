"""Sign-in, own account, user management (System Admin) and the audit log."""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from app.auth import SESSION_COOKIE, SESSION_IDLE, SESSION_MAX, current_user, require
from app.permissions import PERMISSIONS, ROLES, USERS_MANAGE
from app.security import DUMMY_HASH, hash_password, new_token, token_hash, verify_password

router = APIRouter(prefix="/api")

Role = Literal["admin", "manager", "engineer"]
USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{2,31}$")
MIN_PASSWORD = 8


def _password(v: str) -> str:
    if len(v) < MIN_PASSWORD:
        raise ValueError(f"must be at least {MIN_PASSWORD} characters")
    if len(v) > 128:
        raise ValueError("must be at most 128 characters")
    return v


def _full_name(v: str | None) -> str | None:
    v = (v or "").strip()[:80]
    return v or None


def me_view(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": user["id"], "username": user["username"], "full_name": user.get("full_name"),
        "role": user["role"], "role_label": ROLES.get(user["role"], user["role"]),
        "permissions": sorted(PERMISSIONS.get(user["role"], ())),
        "open": bool(user.get("open")),
    }


async def audit(pool, user: dict[str, Any] | None, action: str, target: str | None = None,
                detail: dict[str, Any] | None = None) -> None:
    await pool.execute(
        "INSERT INTO audit_log (user_id, username, action, target, detail) VALUES ($1, $2, $3, $4, $5::jsonb)",
        (user or {}).get("id"), (user or {}).get("username"), action, target,
        json.dumps(detail) if detail else None,
    )


def _https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"


def _set_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(SESSION_COOKIE, token, max_age=int(SESSION_MAX.total_seconds()), path="/",
                        httponly=True, samesite="strict", secure=_https(request))


# ---- sign-in -----------------------------------------------------------------
class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


@router.post("/auth/login")
async def login(body: LoginRequest, request: Request, response: Response):
    state = request.app.state
    if state.auth_open:
        return me_view(request.state.user)
    throttle = state.login_throttle
    name = body.username.strip()
    wait = throttle.wait_s(name)
    if wait:
        raise HTTPException(429, f"Too many failed attempts. Try again in {wait} s.",
                            headers={"Retry-After": str(wait)})
    row = await state.pool.fetchrow(
        "SELECT id, username, full_name, role::text AS role, password_hash, active FROM users"
        " WHERE lower(username) = lower($1)", name)
    # Always run one hash, so unknown names take as long as wrong passwords
    ok = await asyncio.to_thread(verify_password, body.password, row["password_hash"] if row else DUMMY_HASH)
    if not (row and ok and row["active"]):
        throttle.failed(name)
        await audit(state.pool, None, "login.failed", name)
        raise HTTPException(401, "Wrong user name or password")
    throttle.succeeded(name)
    token = new_token()
    async with state.pool.acquire() as conn, conn.transaction():
        await conn.execute(
            "INSERT INTO user_sessions (token_hash, user_id, expires_at, user_agent)"
            " VALUES ($1, $2, now() + $3::interval, $4)",
            token_hash(token), row["id"], SESSION_IDLE, (request.headers.get("user-agent") or "")[:200])
        await conn.execute("UPDATE users SET last_login = now() WHERE id = $1", row["id"])
        await conn.execute("DELETE FROM user_sessions WHERE expires_at < now()")
    _set_cookie(response, request, token)
    user = dict(row)
    await audit(state.pool, user, "login", row["username"])
    return me_view(user)


@router.post("/auth/logout")
async def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await request.app.state.pool.execute("DELETE FROM user_sessions WHERE token_hash = $1", token_hash(token))
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="strict", secure=_https(request))
    return {"ok": True}


@router.get("/auth/me")
async def me(user: dict[str, Any] = Depends(current_user)):
    return me_view(user)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str

    _check = field_validator("new_password")(_password)


@router.post("/auth/password")
async def change_password(body: PasswordChange, request: Request, user: dict[str, Any] = Depends(current_user)):
    if user.get("open"):
        raise HTTPException(409, "No users exist yet (open mode): create a System Admin first")
    pool = request.app.state.pool
    stored = await pool.fetchval("SELECT password_hash FROM users WHERE id = $1", user["id"])
    if not await asyncio.to_thread(verify_password, body.current_password, stored):
        raise HTTPException(400, "The current password is wrong")
    new_hash = await asyncio.to_thread(hash_password, body.new_password)
    keep = token_hash(request.cookies.get(SESSION_COOKIE, ""))
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("UPDATE users SET password_hash = $2, updated_at = now() WHERE id = $1", user["id"], new_hash)
        # Sign out every other browser of this user
        await conn.execute("DELETE FROM user_sessions WHERE user_id = $1 AND token_hash <> $2", user["id"], keep)
    await audit(pool, user, "password.change", user["username"])
    return {"ok": True}


# ---- user management (System Admin) -----------------------------------------
admin = APIRouter(prefix="/api", dependencies=[Depends(require(USERS_MANAGE))])

USER_SQL = """
    SELECT u.id, u.username, u.full_name, u.role::text AS role, u.active, u.created_at, u.updated_at, u.last_login,
           (SELECT count(*) FROM user_sessions s WHERE s.user_id = u.id AND s.expires_at > now()) AS sessions
    FROM users u
"""


class UserCreate(BaseModel):
    username: str
    full_name: str | None = None
    role: Role
    password: str

    @field_validator("username")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not USERNAME_RE.match(v):
            raise ValueError("3-32 characters: letters, digits and . _ @ - (starting with a letter or digit)")
        return v

    _fn = field_validator("full_name")(_full_name)
    _pw = field_validator("password")(_password)


class UserUpdate(BaseModel):
    full_name: str | None = None
    role: Role | None = None
    active: bool | None = None
    password: str | None = None          # reset by the admin

    _fn = field_validator("full_name")(_full_name)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str | None) -> str | None:
        return None if v is None else _password(v)


def _user_view(r) -> dict[str, Any]:
    d = dict(r)
    d["role_label"] = ROLES.get(d["role"], d["role"])
    return d


async def _other_active_admins(conn, user_id: int) -> int:
    return await conn.fetchval(
        "SELECT count(*) FROM users WHERE role = 'admin' AND active AND id <> $1", user_id)


@admin.get("/users")
async def list_users(request: Request):
    rows = await request.app.state.pool.fetch(USER_SQL + " ORDER BY lower(u.username)")
    return [_user_view(r) for r in rows]


@admin.post("/users", status_code=201)
async def create_user(body: UserCreate, request: Request, user: dict[str, Any] = Depends(current_user)):
    state = request.app.state
    pw_hash = await asyncio.to_thread(hash_password, body.password)
    try:
        uid = await state.pool.fetchval(
            "INSERT INTO users (username, full_name, password_hash, role) VALUES ($1, $2, $3, $4) RETURNING id",
            body.username, body.full_name, pw_hash, body.role)
    except Exception as e:  # asyncpg.UniqueViolationError
        if type(e).__name__ == "UniqueViolationError":
            raise HTTPException(409, f"The user name {body.username!r} is already taken")
        raise
    await audit(state.pool, user, "user.create", body.username, {"role": body.role})
    if state.auth_open and body.role == "admin":
        state.auth_open = False       # the first admin ends open mode
    return _user_view(await state.pool.fetchrow(USER_SQL + " WHERE u.id = $1", uid))


@admin.patch("/users/{user_id}")
async def update_user(user_id: int, body: UserUpdate, request: Request,
                      user: dict[str, Any] = Depends(current_user)):
    pool = request.app.state.pool
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(422, "Nothing to change")
    if "role" in changes and changes["role"] is None or "active" in changes and changes["active"] is None:
        raise HTTPException(422, "role and active cannot be empty")
    pw_hash = await asyncio.to_thread(hash_password, changes["password"]) if changes.get("password") else None
    async with pool.acquire() as conn, conn.transaction():
        target = await conn.fetchrow("SELECT id, username, role::text AS role, active FROM users WHERE id = $1 FOR UPDATE",
                                     user_id)
        if target is None:
            raise HTTPException(404, "User not found")
        if user_id == user["id"] and (changes.get("role", target["role"]) != target["role"]
                                      or changes.get("active", True) is False):
            raise HTTPException(409, "You cannot change your own role or deactivate yourself")
        loses_admin = target["role"] == "admin" and target["active"] and (
            changes.get("role", "admin") != "admin" or changes.get("active", True) is False)
        if loses_admin and await _other_active_admins(conn, user_id) == 0:
            raise HTTPException(409, "There must be at least one active System Admin")
        sets, args = [], [user_id]
        for col in ("full_name", "role", "active"):
            if col in changes:
                args.append(changes[col])
                sets.append(f"{col} = ${len(args)}")
        if pw_hash:
            args.append(pw_hash)
            sets.append(f"password_hash = ${len(args)}")
        await conn.execute(f"UPDATE users SET {', '.join(sets)}, updated_at = now() WHERE id = $1", *args)
        if pw_hash or changes.get("active") is False:
            await conn.execute("DELETE FROM user_sessions WHERE user_id = $1", user_id)
    detail = {k: v for k, v in changes.items() if k != "password"}
    if pw_hash:
        detail["password"] = "reset"
    await audit(pool, user, "user.update", target["username"], detail)
    return _user_view(await pool.fetchrow(USER_SQL + " WHERE u.id = $1", user_id))


@admin.delete("/users/{user_id}")
async def delete_user(user_id: int, request: Request, user: dict[str, Any] = Depends(current_user)):
    pool = request.app.state.pool
    if user_id == user["id"]:
        raise HTTPException(409, "You cannot delete your own account")
    async with pool.acquire() as conn, conn.transaction():
        target = await conn.fetchrow("SELECT username, role::text AS role, active FROM users WHERE id = $1 FOR UPDATE",
                                     user_id)
        if target is None:
            raise HTTPException(404, "User not found")
        if target["role"] == "admin" and target["active"] and await _other_active_admins(conn, user_id) == 0:
            raise HTTPException(409, "There must be at least one active System Admin")
        await conn.execute("DELETE FROM users WHERE id = $1", user_id)
    await audit(pool, user, "user.delete", target["username"])
    return {"ok": True}


@admin.get("/audit")
async def audit_log(request: Request, limit: int = 100):
    rows = await request.app.state.pool.fetch(
        "SELECT ts, username, action, target, detail FROM audit_log ORDER BY ts DESC, id DESC LIMIT $1",
        max(1, min(limit, 500)))
    return [{**dict(r), "detail": json.loads(r["detail"]) if r["detail"] else None} for r in rows]


@router.get("/roles")
async def roles(_: dict[str, Any] = Depends(current_user)):
    return [{"id": k, "label": v, "permissions": sorted(PERMISSIONS[k])} for k, v in ROLES.items()]
