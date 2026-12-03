"""Telethon client factory and bot startup.

One client per process; the session file lives under ``BROCA_DATA_DIR``,
outside the Git checkout, with owner-only permissions (0700 dir / 0600 file).
Cross-process single-instance safety is enforced by
``utils.single_instance.SingleInstanceLock`` in ``main``.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from telethon import TelegramClient
from telethon.errors import (
    AccessTokenExpiredError,
    AccessTokenInvalidError,
    ApiIdInvalidError,
    ApiIdPublishedFloodError,
    FloodWaitError,
    RPCError,
)

from broca_bot import __version__
from broca_bot.config import Settings
from broca_bot.utils.paths import secure_dir, secure_file


class StartupError(Exception):
    """Raised when the bot cannot connect or authenticate with Telegram."""


def _secure_session_files(session_path: Path) -> None:
    """Restrict the Telethon SQLite session file and any sidecars to 0600."""
    for suffix in ("", "-journal", "-wal", "-shm"):
        secure_file(session_path.with_name(session_path.name + suffix))


def build_client(settings: Settings) -> TelegramClient:
    """Create (but do not connect) the single Telethon client for this process."""
    secure_dir(settings.sessions_dir)
    _secure_session_files(settings.session_path)
    try:
        client = TelegramClient(
            str(settings.session_path),
            settings.api_id,
            settings.api_hash,
            connection_retries=5,
            retry_delay=1,
            request_retries=5,
            auto_reconnect=True,
            # Do not process updates until the stored session identity is verified.
            receive_updates=False,
            flood_sleep_threshold=60,
            device_model="Broca Library",
            system_version="Linux",
            app_version=__version__,
            lang_code="fa",
        )
    except sqlite3.Error as exc:
        raise StartupError(
            f"Cannot open Telethon session file {settings.session_path}: {exc}"
        ) from exc
    # Captions contain admin-entered text. Disable Telethon's default Markdown
    # parser so underscores, links and other markup are delivered literally.
    # Screen messages explicitly request their own escaped HTML parse mode.
    client.parse_mode = None
    _secure_session_files(settings.session_path)
    return client


async def start_bot(client: TelegramClient, settings: Settings) -> None:
    """Connect and authenticate as the bot, mapping failures to ``StartupError``."""
    try:
        await client.start(bot_token=settings.bot_token)
    except (ApiIdInvalidError, ApiIdPublishedFloodError) as exc:
        raise StartupError(
            "Telegram rejected API_ID/API_HASH. Check the values from https://my.telegram.org."
        ) from exc
    except AccessTokenInvalidError as exc:
        raise StartupError(
            "BOT_TOKEN was rejected by Telegram. Check the token from @BotFather."
        ) from exc
    except AccessTokenExpiredError as exc:
        raise StartupError("BOT_TOKEN has expired. Generate a new token via @BotFather.") from exc
    except FloodWaitError as exc:
        raise StartupError(
            f"Telegram rate-limited bot authentication; retry after {exc.seconds}s."
        ) from exc
    except RPCError as exc:
        raise StartupError(f"Telegram RPC error during startup: {type(exc).__name__}") from exc
    except (ConnectionError, OSError, sqlite3.Error) as exc:
        raise StartupError(f"Could not connect to Telegram: {exc}") from exc
    finally:
        _secure_session_files(settings.session_path)
