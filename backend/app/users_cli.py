"""Recover access from the server's shell (when no System Admin can sign in).

    sudo -u temphum /opt/temphum/venv/bin/python -m app.users_cli list
    sudo -u temphum /opt/temphum/venv/bin/python -m app.users_cli reset-password admin
    sudo -u temphum /opt/temphum/venv/bin/python -m app.users_cli create-admin alice

Run from /opt/temphum/app/backend with the portal's environment, e.g.
    cd /opt/temphum/app/backend && sudo temphum-users reset-password admin
(the installer creates that wrapper). Passwords are typed, never passed as
arguments, so they do not end up in the shell history or process list.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import sys

import asyncpg

from app.api.accounts import MIN_PASSWORD, USERNAME_RE
from app.config import settings
from app.db import migrate
from app.security import hash_password


def _ask_password() -> str:
    for _ in range(3):
        pw = getpass.getpass("New password: ")
        if len(pw) < MIN_PASSWORD:
            print(f"At least {MIN_PASSWORD} characters, please.")
            continue
        if getpass.getpass("Repeat it: ") == pw:
            return pw
        print("The two entries differ.")
    sys.exit("No password set.")


async def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="temphum-users")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="list users")
    r = sub.add_parser("reset-password", help="set a new password, reactivate the user and sign them out")
    r.add_argument("username")
    c = sub.add_parser("create-admin", help="create a System Admin")
    c.add_argument("username")
    args = ap.parse_args(argv)

    pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=1)
    try:
        await migrate(pool)
        if args.cmd == "list":
            for u in await pool.fetch("SELECT username, role, active, last_login FROM users ORDER BY lower(username)"):
                print(f"{u['username']:<24} {u['role']:<9} {'active' if u['active'] else 'INACTIVE':<9} "
                      f"last login {u['last_login'] or 'never'}")
            return 0
        if args.cmd == "reset-password":
            uid = await pool.fetchval("SELECT id FROM users WHERE lower(username) = lower($1)", args.username)
            if uid is None:
                print(f"No user {args.username!r}. Existing users: python -m app.users_cli list")
                return 1
            pw_hash = hash_password(_ask_password())
            await pool.execute("UPDATE users SET password_hash = $2, active = true, updated_at = now() WHERE id = $1",
                               uid, pw_hash)
            await pool.execute("DELETE FROM user_sessions WHERE user_id = $1", uid)
            await pool.execute("INSERT INTO audit_log (action, target, detail) VALUES ('password.reset.cli', $1, NULL)",
                               args.username)
            print(f"Password of {args.username!r} changed; the account is active.")
            return 0
        if not USERNAME_RE.match(args.username):
            print("User names: 3-32 characters, letters, digits and . _ @ -")
            return 1
        pw_hash = hash_password(_ask_password())
        try:
            await pool.execute("INSERT INTO users (username, full_name, password_hash, role) VALUES ($1, NULL, $2, 'admin')",
                               args.username, pw_hash)
        except asyncpg.UniqueViolationError:
            print(f"{args.username!r} exists already: use reset-password")
            return 1
        await pool.execute("INSERT INTO audit_log (action, target, detail) VALUES ('user.create.cli', $1, NULL)",
                           args.username)
        print(f"System Admin {args.username!r} created.")
        return 0
    finally:
        await pool.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
