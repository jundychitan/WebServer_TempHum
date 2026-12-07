"""Application settings, read from environment variables or backend/.env."""
from __future__ import annotations

from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # PostgreSQL
    database_url: str = "postgresql://temphum:temphum@localhost:5432/temphum"

    # MQTT broker (Mosquitto)
    mqtt_enabled: bool = True
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    mqtt_client_id: str = "temphum-server"
    # Comma-separated subscriptions. Messages are dispatched by topic suffix:
    # ".../data" = reading, ".../status" = online/offline.
    mqtt_topics: str = "esp32rtu/#"

    # Time broadcast the devices sync their clocks from
    timesync_topic: str = "server_data/timeSync"
    timesync_interval_s: int = 30

    # Portal login (HTTP Basic auth). Disabled while portal_password is empty.
    portal_username: str = "admin"
    portal_password: str | None = None

    # Display / device time zone (devices assume PHT for zone-less times)
    local_tz: str = "Asia/Manila"

    # Device time is trusted for the reading timestamp only if it is within
    # this many seconds of the server clock; otherwise receive time is used.
    max_device_clock_skew_s: int = 300

    # Save readings from devices running in simulation mode ("simulated": true)
    store_simulated: bool = True

    # A sensor is "stale" when no data arrived for max(N x interval_s, floor)
    stale_factor: float = 3.0
    stale_floor_s: int = 60

    # Record writer: max rows kept in memory while the database is unavailable
    write_buffer_max: int = 50_000

    # Largest Excel export, in rows (Excel's own limit is 1,048,576 per sheet)
    export_max_rows: int = 1_000_000

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.local_tz)

    @property
    def topic_list(self) -> list[str]:
        return [t.strip() for t in self.mqtt_topics.split(",") if t.strip()]


settings = Settings()
