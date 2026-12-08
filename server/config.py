"""Server configuration loader (config.json with environment variable overrides)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent

DEFAULT_ICE_SERVERS: list[dict[str, Any]] = [
    {
        "urls": [
            "stun:stun.l.google.com:19302",
            "stun:stun1.l.google.com:19302",
        ]
    }
]


@dataclass(frozen=True)
class ServerConfig:
    """Runtime configuration for the La Boca server."""

    host: str = "0.0.0.0"
    port: int = 8000
    num_rooms: int = 4
    db_path: Path = BASE_DIR / "data" / "users.db"
    secret_path: Path = BASE_DIR / "data" / "auth_secret.key"
    auth_secret: str | None = None
    ice_servers: list[dict[str, Any]] = field(
        default_factory=lambda: [dict(entry) for entry in DEFAULT_ICE_SERVERS]
    )


def _parse_ice_servers(raw_value: Any) -> list[dict[str, Any]]:
    """Parse ice_servers from config.json or LABOCA_ICE_SERVERS JSON env override."""
    if raw_value is None:
        return [dict(entry) for entry in DEFAULT_ICE_SERVERS]
    parsed = raw_value
    if isinstance(raw_value, str):
        try:
            parsed = json.loads(raw_value)
        except json.JSONDecodeError:
            return [dict(entry) for entry in DEFAULT_ICE_SERVERS]
    if not isinstance(parsed, list):
        return [dict(entry) for entry in DEFAULT_ICE_SERVERS]
    cleaned = [dict(item) for item in parsed if isinstance(item, dict) and item.get("urls")]
    return cleaned if cleaned else [dict(entry) for entry in DEFAULT_ICE_SERVERS]


def load_config(config_path: Path | None = None) -> ServerConfig:
    """Load configuration from config.json and apply LABOCA_* env overrides."""
    path = config_path or (BASE_DIR / "config.json")
    raw: dict = {}
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))

    host = os.environ.get("LABOCA_HOST", str(raw.get("host", "0.0.0.0")))
    port = int(os.environ.get("LABOCA_PORT", raw.get("port", 8000)))
    num_rooms = int(os.environ.get("LABOCA_NUM_ROOMS", raw.get("num_rooms", 4)))
    if num_rooms < 1:
        num_rooms = 1

    db_raw = os.environ.get("LABOCA_DB_PATH") or raw.get("db_path")
    db_path = Path(db_raw) if db_raw else (BASE_DIR / "data" / "users.db")

    secret_raw = os.environ.get("LABOCA_SECRET_PATH") or raw.get("secret_path")
    secret_path = Path(secret_raw) if secret_raw else (BASE_DIR / "data" / "auth_secret.key")

    auth_secret = os.environ.get("LABOCA_AUTH_SECRET") or raw.get("auth_secret")
    ice_raw = os.environ.get("LABOCA_ICE_SERVERS")
    ice_servers = _parse_ice_servers(ice_raw if ice_raw is not None else raw.get("ice_servers"))

    return ServerConfig(
        host=host,
        port=port,
        num_rooms=num_rooms,
        db_path=db_path,
        secret_path=secret_path,
        auth_secret=auth_secret,
        ice_servers=ice_servers,
    )
