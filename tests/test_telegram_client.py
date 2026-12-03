"""Tests for the Telethon client factory (construction only, no network)."""

from __future__ import annotations

from telethon import TelegramClient

from broca_bot.core.telegram_client import build_client
from broca_bot.utils.paths import ensure_data_dirs


async def test_build_client_session_outside_repo(settings):
    ensure_data_dirs(settings)
    client = build_client(settings)
    try:
        assert isinstance(client, TelegramClient)
        # Session file lives under the persistent data dir, not the repo.
        assert str(settings.data_dir) in client.session.filename
        assert client.parse_mode is None  # document captions remain literal text
        assert client._no_updates  # authentication must finish before processing updates
        assert not client.is_connected()
    finally:
        await client.disconnect()


async def test_build_client_creates_sessions_dir(settings):
    ensure_data_dirs(settings)
    client = build_client(settings)
    try:
        assert settings.sessions_dir.is_dir()
    finally:
        await client.disconnect()
