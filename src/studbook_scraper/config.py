"""Configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _positive_float(name: str, default: float) -> float:
    value = float(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return value


def _positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value < 0:
        raise ValueError(f"{name} must not be negative")
    return value


def _optional_port(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = int(raw)
    if value <= 0 or value > 65535:
        raise ValueError(f"{name} must be between 1 and 65535")
    return value


def _boolean(name: str, default: bool) -> bool:
    value = os.getenv(name, str(default)).strip().casefold()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be one of: true, false, 1, 0, yes, or no")


@dataclass(frozen=True, slots=True)
class Settings:
    requests_per_second: float
    connect_timeout_seconds: float
    read_timeout_seconds: float
    max_retries: int
    user_agent: str
    data_dir: Path
    log_dir: Path
    database_enabled: bool
    database_url: str | None
    db_host: str | None
    db_port: int
    db_user: str | None
    db_password: str | None
    db_name: str | None
    database_schema: str
    database_connect_timeout_seconds: int

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            requests_per_second=_positive_float("SCRAPER_REQUESTS_PER_SECOND", 1.0),
            connect_timeout_seconds=_positive_float("SCRAPER_CONNECT_TIMEOUT_SECONDS", 10.0),
            read_timeout_seconds=_positive_float("SCRAPER_READ_TIMEOUT_SECONDS", 30.0),
            max_retries=_positive_int("SCRAPER_MAX_RETRIES", 4),
            user_agent=os.getenv(
                "SCRAPER_USER_AGENT", "studbook-research-scraper/0.1 (+contact@example.com)"
            ),
            data_dir=Path(os.getenv("SCRAPER_DATA_DIR", "data")),
            log_dir=Path(os.getenv("SCRAPER_LOG_DIR", "logs")),
            database_enabled=_boolean("DATABASE_ENABLED", False),
            database_url=_clean_str(os.getenv("DATABASE_URL")),
            db_host=_clean_str(os.getenv("DB_HOST")),
            db_port=_optional_port("DB_PORT", 5432),
            db_user=_clean_str(os.getenv("DB_USER")),
            db_password=_clean_str(os.getenv("DB_PASSWORD")),
            db_name=_clean_str(os.getenv("DB_NAME")),
            database_schema=os.getenv("DATABASE_SCHEMA", "public").strip() or "public",
            database_connect_timeout_seconds=_positive_int("DATABASE_CONNECT_TIMEOUT_SECONDS", 10),
        )


def _clean_str(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None
