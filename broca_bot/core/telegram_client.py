"""Telethon client factory and bot startup.

One client per process; the session file lives under ``BROCA_DATA_DIR``,
outside the Git checkout. Cross-process single-instance safety is enforced
by ``utils.single_instance.SingleInstanceLock`` in ``main``.
"""

from __future__ import annotations

from telethon import TelegramClient
from telethon.errors import (
    AccessTokenExpiredError,
    AccessTokenInvalidError,
    ApiIdInvalidError,
    ApiIdPublishedFloodError,
)

from broca_bot import __version__
from broca_bot.config import Settings


class StartupError(Exception):
    """Raised when the bot cannot connect or authenticate with Telegram."""


def build_client(settings: Settings) -> TelegramClient:
    """Create (but do not connect) the single Telethon client for this process."""
    settings.sessions_dir.mkdir(parents=True, exist_ok=True)
    return TelegramClient(
        str(settings.session_path),
        settings.api_id,
        settings.api_hash,
        connection_retries=5,
        retry_delay=1,
        request_retries=5,
        auto_reconnect=True,
        flood_sleep_threshold=60,
        device_model="Broca Library",
        system_version="Linux",
        app_version=__version__,
        lang_code="fa",
    )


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
    except (ConnectionError, OSError) as exc:
        raise StartupError(f"Could not connect to Telegram: {exc}") from exc
