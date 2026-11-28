"""Settings read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo


class ConfigError(RuntimeError):
    pass


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"Missing required environment variable: {name}")
    return value


@dataclass(frozen=True)
class Config:
    telegram_token: str
    allowed_user_id: int
    openrouter_api_key: str
    apps_script_url: str
    apps_script_secret: str
    drive_folder_id: str
    transcribe_model: str = "google/gemini-2.5-flash"
    timezone: ZoneInfo = field(default_factory=lambda: ZoneInfo("Europe/Rome"))
    known_tags: frozenset[str] = frozenset({"work", "car", "film", "health", "trip"})

    @classmethod
    def from_env(cls) -> "Config":
        try:
            allowed = int(_require("ALLOWED_USER_ID"))
        except ValueError as exc:
            raise ConfigError("ALLOWED_USER_ID must be a number") from exc
        tags = os.environ.get("KNOWN_TAGS", "work,car,film,health,trip")
        return cls(
            telegram_token=_require("TELEGRAM_BOT_TOKEN"),
            allowed_user_id=allowed,
            openrouter_api_key=_require("OPENROUTER_API_KEY"),
            apps_script_url=_require("APPS_SCRIPT_URL"),
            apps_script_secret=_require("APPS_SCRIPT_SECRET"),
            drive_folder_id=_require("DRIVE_FOLDER_ID"),
            transcribe_model=os.environ.get("TRANSCRIBE_MODEL", "").strip()
            or "google/gemini-2.5-flash",
            timezone=ZoneInfo(os.environ.get("TIMEZONE", "").strip() or "Europe/Rome"),
            known_tags=frozenset(t.strip().lower() for t in tags.split(",") if t.strip()),
        )
