"""Handler registration.

Each handler module exposes ``register(client, settings)``. Modules are
imported lazily inside ``register_handlers`` to keep import order simple.
"""

from __future__ import annotations

from telethon import TelegramClient

from broca_bot.config import Settings


def register_handlers(client: TelegramClient, settings: Settings) -> None:
    """Attach every Phase 1 handler to *client*."""
    from broca_bot.handlers import admin, library, membership, start

    start.register(client, settings)
    membership.register(client, settings)
    library.register(client, settings)
    admin.register(client, settings)
