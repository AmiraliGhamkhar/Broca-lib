"""Inline keyboards for ordinary users (Persian labels)."""

from __future__ import annotations

from telethon import Button

from broca_bot import texts


def main_reply_keyboard():
    """Persistent chat keyboard: the library is always one tap away.

    A reply keyboard (rather than another inline menu) keeps the chat itself as
    the home screen, so there is exactly one entry affordance and no duplicated
    inline menu to go stale.
    """
    return [[Button.text(texts.LIBRARY_BUTTON, resize=True)]]


def access_button_keyboard() -> list[list[Button]]:
    """Single "check my access again" button (replaces a separate command)."""
    return [
        [
            Button.inline(
                texts.CHECK_ACCESS_BUTTON,
                texts.MEMBERSHIP_CALLBACK_DATA,
            )
        ]
    ]


def join_keyboard(channel_url: str) -> list[list[Button]]:
    """Mandatory join screen: join-channel URL button + membership recheck."""
    return [
        [Button.url(texts.JOIN_CHANNEL_BUTTON, channel_url)],
        [Button.inline(texts.CHECK_ACCESS_BUTTON, texts.MEMBERSHIP_CALLBACK_DATA)],
    ]


def student_question_keyboard() -> list[list[Button]]:
    return [
        [Button.inline(texts.STUDENT_YES_BUTTON, texts.STUDENT_YES_CALLBACK_DATA)],
        [Button.inline(texts.STUDENT_NO_BUTTON, texts.STUDENT_NO_CALLBACK_DATA)],
    ]


def ready_keyboard() -> list[list[Button]]:
    """Ready screen: the single next step is the library."""
    return [[Button.inline(texts.LIBRARY_BUTTON, texts.LIBRARY_CALLBACK_DATA)]]
