"""Server configuration loader (config.json with environment variable overrides)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class ServerConfig:
    """Runtime configuration for the La Boca server."""

    host: str = "0.0.0.0"
    port: int = 8000
    num_rooms: int = 4
    db_path: Path = BASE_DIR / "data" / "users.db"
    secret_path: Path = BASE_DIR / "data" / "auth_secret.key"
    auth_secret: str | None = None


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

    return ServerConfig(
        host=host,
        port=port,
        num_rooms=num_rooms,
        db_path=db_path,
        secret_path=secret_path,
        auth_secret=auth_secret,
    )
