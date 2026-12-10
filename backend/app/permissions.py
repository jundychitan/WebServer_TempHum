"""Roles and what each may do. The API checks these; the UI only hides what a
role cannot use."""
from __future__ import annotations

ROLES = {
    "admin": "System Admin",
    "manager": "Facilities Manager",
    "engineer": "Engineer",
}

VIEW = "view"                  # live data, history, graphs
EXPORT = "export"              # reports and Excel export
SENSORS_EDIT = "sensors.edit"  # portal sensor/location settings, device web UI links
USERS_MANAGE = "users.manage"  # add/remove users, set roles, audit log

PERMISSIONS: dict[str, frozenset[str]] = {
    "admin": frozenset({VIEW, EXPORT, SENSORS_EDIT, USERS_MANAGE}),
    "manager": frozenset({VIEW, EXPORT, SENSORS_EDIT}),
    "engineer": frozenset({VIEW, EXPORT}),
}


def allowed(role: str | None, permission: str) -> bool:
    return permission in PERMISSIONS.get(role or "", frozenset())
