"""Centralized configuration loaded from environment variables.

Required variables: ``BOT_TOKEN``, ``API_ID``, ``API_HASH``.
Optional variables have documented defaults (see ``.env.example``).
A local ``.env`` file is supported for development; real environment
variables always take precedence over ``.env`` values.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from broca_bot.utils.env_file import load_env_file

DEFAULT_ADMIN_IDS = "6094930586,163670493"
DEFAULT_CHANNEL_USERNAME = "@BrocaMed"
DEFAULT_DATA_DIR = "~/broca-data"
DEFAULT_TIMEZONE = "Asia/Tehran"
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_MAX_UPLOAD_MB = 50

_VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_CHANNEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,30}[A-Za-z0-9]$")


class ConfigError(Exception):
    """Raised when configuration is missing or invalid."""


def _find_repo_root() -> Path | None:
    """Return the Git checkout root containing this package, if any."""
    for parent in Path(__file__).resolve().parents:
        if (parent / ".git").exists():
            return parent
    return None


_REPO_ROOT = _find_repo_root()


@dataclass(frozen=True)
class Settings:
    """Validated, immutable application settings."""

    bot_token: str
    api_id: int
    api_hash: str
    admin_ids: frozenset[int]
    channel_username: str
    data_dir: Path
    app_timezone: ZoneInfo
    log_level: str = DEFAULT_LOG_LEVEL
    max_upload_size_bytes: int = DEFAULT_MAX_UPLOAD_MB * 1024 * 1024

    @property
    def sessions_dir(self) -> Path:
        return self.data_dir / "sessions"

    @property
    def session_path(self) -> Path:
        return self.sessions_dir / "broca.session"

    @property
    def documents_dir(self) -> Path:
        return self.data_dir / "documents"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def database_dir(self) -> Path:
        return self.data_dir / "database"

    @property
    def database_path(self) -> Path:
        return self.database_dir / "broca.sqlite3"

    @property
    def temporary_dir(self) -> Path:
        return self.data_dir / "temporary"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def lock_path(self) -> Path:
        return self.data_dir / "bot.lock"

    @property
    def channel_url(self) -> str:
        return f"https://t.me/{self.channel_username}"

    def is_admin(self, telegram_id: int | None) -> bool:
        return telegram_id is not None and telegram_id in self.admin_ids


def _parse_admin_ids(raw: str) -> frozenset[int]:
    ids: set[int] = set()
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        if not token.isdigit():
            raise ValueError(f"invalid admin ID {token!r} (expected a positive integer)")
        value = int(token)
        if value <= 0:
            raise ValueError(f"invalid admin ID {token!r} (expected a positive integer)")
        ids.add(value)
    if not ids:
        raise ValueError("ADMIN_IDS must contain at least one Telegram user ID")
    return frozenset(ids)


def _normalize_channel(raw: str) -> str:
    name = raw.strip()
    for prefix in ("https://t.me/", "http://t.me/", "t.me/"):
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    name = name.lstrip("@").strip("/")
    if not _CHANNEL_RE.match(name):
        raise ValueError(
            f"invalid channel username {raw!r} (expected a Telegram username such as @BrocaMed)"
        )
    return name


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Load and validate settings from *env* (default: process environment).

    When *env* is omitted, a local ``.env`` file is loaded first and the
    process environment is overlaid on top of it.

    Raises:
        ConfigError: with a human-readable list of every problem found.
    """
    if env is None:
        merged = dict(load_env_file(Path(".env")))
        merged.update(os.environ)
        env = merged

    errors: list[str] = []

    bot_token = (env.get("BOT_TOKEN") or "").strip()
    if not bot_token:
        errors.append("BOT_TOKEN is required (get it from @BotFather).")
    elif ":" not in bot_token:
        errors.append("BOT_TOKEN looks invalid (expected the 123456:ABC... form).")

    api_id = 0
    raw_api_id = (env.get("API_ID") or "").strip()
    if not raw_api_id:
        errors.append("API_ID is required (get it from https://my.telegram.org).")
    elif not raw_api_id.isdigit() or int(raw_api_id) <= 0:
        errors.append(f"API_ID must be a positive integer, got {raw_api_id!r}.")
    else:
        api_id = int(raw_api_id)

    api_hash = (env.get("API_HASH") or "").strip()
    if not api_hash:
        errors.append("API_HASH is required (get it from https://my.telegram.org).")

    admin_ids: frozenset[int] = frozenset()
    try:
        admin_ids = _parse_admin_ids(env.get("ADMIN_IDS") or DEFAULT_ADMIN_IDS)
    except ValueError as exc:
        errors.append(f"ADMIN_IDS: {exc}")

    channel_username = ""
    try:
        channel_username = _normalize_channel(
            env.get("BROCA_CHANNEL_USERNAME") or DEFAULT_CHANNEL_USERNAME
        )
    except ValueError as exc:
        errors.append(f"BROCA_CHANNEL_USERNAME: {exc}")

    data_dir = Path(env.get("BROCA_DATA_DIR") or DEFAULT_DATA_DIR).expanduser().resolve()
    if _REPO_ROOT is not None and data_dir.is_relative_to(_REPO_ROOT):
        errors.append(
            f"BROCA_DATA_DIR must be outside the Git checkout ({data_dir}); "
            "persistent data has to survive outside the repository."
        )

    app_timezone: ZoneInfo | None = None
    tz_name = (env.get("APP_TIMEZONE") or DEFAULT_TIMEZONE).strip()
    try:
        app_timezone = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        errors.append(f"APP_TIMEZONE is not a known IANA timezone: {tz_name!r}.")

    log_level = (env.get("LOG_LEVEL") or DEFAULT_LOG_LEVEL).strip().upper()
    if log_level not in _VALID_LOG_LEVELS:
        errors.append(f"LOG_LEVEL must be one of {sorted(_VALID_LOG_LEVELS)}, got {log_level!r}.")

    max_upload_mb = DEFAULT_MAX_UPLOAD_MB
    raw_max_upload = (env.get("BROCA_MAX_UPLOAD_MB") or "").strip()
    if raw_max_upload:
        if not raw_max_upload.isdigit() or int(raw_max_upload) <= 0:
            errors.append(
                "BROCA_MAX_UPLOAD_MB must be a positive integer (megabytes), "
                f"got {raw_max_upload!r}."
            )
        else:
            max_upload_mb = int(raw_max_upload)

    if errors:
        raise ConfigError("Invalid configuration:\n  - " + "\n  - ".join(errors))

    assert app_timezone is not None  # guaranteed by the validation above
    return Settings(
        bot_token=bot_token,
        api_id=api_id,
        api_hash=api_hash,
        admin_ids=admin_ids,
        channel_username=channel_username,
        data_dir=data_dir,
        app_timezone=app_timezone,
        log_level=log_level,
        max_upload_size_bytes=max_upload_mb * 1024 * 1024,
    )
