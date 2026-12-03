"""Tests for keyboard builders."""

from __future__ import annotations

from broca_bot import texts
from broca_bot.keyboards.user import start_keyboard


def test_start_keyboard_structure():
    keyboard = start_keyboard("https://t.me/BrocaMed")
    assert len(keyboard) == 2
    assert keyboard[0][0].type.url == "https://t.me/BrocaMed"
    assert keyboard[1][0].type.data == texts.MEMBERSHIP_CALLBACK_DATA
