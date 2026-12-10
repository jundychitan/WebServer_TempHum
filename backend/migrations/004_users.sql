-- 004_users.sql
-- Portal users with roles, login sessions and an audit trail of changes.
--
-- Roles (see app/permissions.py):
--   admin     System Admin: everything, including user management
--   manager   Facilities Manager: view, reports, sensor/location settings
--   engineer  Engineer: view and reports only (read-only)
--
-- The first System Admin is created at startup from PORTAL_USERNAME /
-- PORTAL_PASSWORD when this table is empty, so existing logins keep working.

CREATE TYPE user_role AS ENUM ('admin', 'manager', 'engineer');

CREATE TABLE users (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username      text        NOT NULL,
    full_name     text,
    password_hash text        NOT NULL,          -- scrypt, see app/security.py
    role          user_role   NOT NULL,
    active        boolean     NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    last_login    timestamptz
);
-- User names are unique regardless of letter case
CREATE UNIQUE INDEX users_username_key ON users (lower(username));

-- One row per signed-in browser. Only a SHA-256 of the cookie token is stored,
-- so a database copy cannot be used to take over sessions.
CREATE TABLE user_sessions (
    token_hash bytea       PRIMARY KEY,
    user_id    integer     NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_used  timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    user_agent text
);
CREATE INDEX user_sessions_user_idx ON user_sessions (user_id);

-- Who changed what: user management, sensor and location settings, logins.
CREATE TABLE audit_log (
    id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ts       timestamptz NOT NULL DEFAULT now(),
    user_id  integer REFERENCES users (id) ON DELETE SET NULL,
    username text,                                -- kept if the user is deleted
    action   text NOT NULL,                       -- e.g. 'user.create', 'sensor.update'
    target   text,
    detail   jsonb
);
CREATE INDEX audit_log_ts_idx ON audit_log (ts DESC);

COMMENT ON COLUMN sensors.ip IS 'Last IP address reported by the device; the portal links to the device web UI at http://<ip>/';
