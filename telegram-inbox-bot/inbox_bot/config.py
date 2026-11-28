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
    apps_script_url: str | None
    apps_script_secret: str | None
    drive_folder_id: str | None
    transcribe_model: str = "elevenlabs/scribe-v2"
    timezone: ZoneInfo = field(default_factory=lambda: ZoneInfo("Europe/Rome"))
    known_tags: frozenset[str] = frozenset({"work", "car", "film", "health", "trip"})
    local_inbox_dir: str | None = None  # test mode: save here instead of Drive

    @classmethod
    def from_env(cls) -> "Config":
        try:
            allowed = int(_require("ALLOWED_USER_ID"))
        except ValueError as exc:
            raise ConfigError("ALLOWED_USER_ID must be a number") from exc
        tags = os.environ.get("KNOWN_TAGS", "work,car,film,health,trip")
        local_dir = os.environ.get("LOCAL_INBOX_DIR", "").strip() or None
        drive = (lambda name: os.environ.get(name, "").strip() or None) if local_dir else _require
        return cls(
            telegram_token=_require("TELEGRAM_BOT_TOKEN"),
            allowed_user_id=allowed,
            openrouter_api_key=_require("OPENROUTER_API_KEY"),
            apps_script_url=drive("APPS_SCRIPT_URL"),
            apps_script_secret=drive("APPS_SCRIPT_SECRET"),
            drive_folder_id=drive("DRIVE_FOLDER_ID"),
            transcribe_model=os.environ.get("TRANSCRIBE_MODEL", "").strip()
            or "elevenlabs/scribe-v2",
            timezone=ZoneInfo(os.environ.get("TIMEZONE", "").strip() or "Europe/Rome"),
            known_tags=frozenset(t.strip().lower() for t in tags.split(",") if t.strip()),
            local_inbox_dir=local_dir,
        )
