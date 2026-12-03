"""Inline keyboards for ordinary users (Persian labels)."""

from __future__ import annotations

from telethon import Button

from broca_bot import texts


def join_keyboard(channel_url: str) -> list[list[Button]]:
    """Mandatory join screen: join-channel URL button + membership recheck."""
    return [
        [Button.url(texts.JOIN_CHANNEL_BUTTON, channel_url)],
        [Button.inline(texts.CHECK_MEMBERSHIP_BUTTON, texts.MEMBERSHIP_CALLBACK_DATA)],
    ]


def recheck_keyboard() -> list[list[Button]]:
    return [[Button.inline(texts.CHECK_MEMBERSHIP_BUTTON, texts.MEMBERSHIP_CALLBACK_DATA)]]


def student_question_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.STUDENT_YES_BUTTON, texts.STUDENT_YES_CALLBACK_DATA)],
        [Button.inline(texts.STUDENT_NO_BUTTON, texts.STUDENT_NO_CALLBACK_DATA)],
    ]


def ready_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.LIBRARY_BUTTON, texts.LIBRARY_CALLBACK_DATA)],
        [Button.inline(texts.CHECK_MEMBERSHIP_BUTTON, texts.MEMBERSHIP_CALLBACK_DATA)],
    ]
