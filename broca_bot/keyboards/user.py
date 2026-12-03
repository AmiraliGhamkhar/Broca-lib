"""Keyboards for ordinary users."""

from __future__ import annotations

from telethon import Button

from broca_bot import texts


def start_keyboard(channel_url: str) -> list[list[Button]]:
    """Welcome keyboard: join-channel URL button + membership re-check button."""
    return [
        [Button.url(texts.JOIN_CHANNEL_BUTTON, channel_url)],
        [Button.inline(texts.CHECK_MEMBERSHIP_BUTTON, texts.MEMBERSHIP_CALLBACK_DATA)],
    ]
