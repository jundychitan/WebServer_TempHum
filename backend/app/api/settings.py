"""Portal-side sensor and location settings (System Admin, Facilities Manager).

Device settings (limits, intervals, location, name) live on each transmitter
and are changed on its own web page, which the portal links to at http://<ip>/.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, field_validator

from app.api.accounts import audit
from app.auth import current_user, require
from app.permissions import SENSORS_EDIT

router = APIRouter(prefix="/api", dependencies=[Depends(require(SENSORS_EDIT))])


class SensorSettings(BaseModel):
    enabled: bool            # false = hidden from the dashboard; saved readings are kept


class LocationSettings(BaseModel):
    display_name: str | None = None      # empty = use the name the devices send

    @field_validator("display_name")
    @classmethod
    def _clean(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if len(v) > 64:
            raise ValueError("at most 64 characters")
        return v or None


@router.patch("/sensors/{sensor_id}/settings")
async def update_sensor(sensor_id: int, body: SensorSettings, request: Request,
                        user: dict[str, Any] = Depends(current_user)):
    state = request.app.state
    row = await state.pool.fetchrow(
        "UPDATE sensors SET enabled = $2 WHERE id = $1 RETURNING upper(mac::text) AS mac, coalesce(name, device_id) AS name",
        sensor_id, body.enabled)
    if row is None:
        raise HTTPException(404, "sensor not found")
    state.live.set_hidden(row["mac"], not body.enabled)
    await audit(state.pool, user, "sensor.update", row["name"], {"enabled": body.enabled})
    return {"id": sensor_id, "enabled": body.enabled}


@router.patch("/locations/{location_id}")
async def update_location(location_id: int, body: LocationSettings, request: Request,
                          user: dict[str, Any] = Depends(current_user)):
    state = request.app.state
    row = await state.pool.fetchrow(
        "UPDATE locations SET display_name = $2 WHERE id = $1 RETURNING name, coalesce(display_name, name) AS shown",
        location_id, body.display_name)
    if row is None:
        raise HTTPException(404, "location not found")
    state.live.set_location_name(location_id, row["shown"])
    await audit(state.pool, user, "location.update", row["name"], {"display_name": body.display_name})
    return {"id": location_id, "name": row["name"], "display_name": row["shown"]}
