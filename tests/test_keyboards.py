"""Tests for onboarding keyboard builders."""

from __future__ import annotations

from broca_bot import texts
from broca_bot.keyboards.user import (
    join_keyboard,
    ready_keyboard,
    recheck_keyboard,
    student_question_keyboard,
)


def test_join_keyboard():
    keyboard = join_keyboard("https://t.me/BrocaMed")
    assert keyboard[0][0].type.url == "https://t.me/BrocaMed"
    assert keyboard[1][0].type.data == texts.MEMBERSHIP_CALLBACK_DATA


def test_student_question_keyboard():
    keyboard = student_question_keyboard()
    assert keyboard[0][0].type.data == texts.STUDENT_YES_CALLBACK_DATA
    assert keyboard[1][0].type.data == texts.STUDENT_NO_CALLBACK_DATA
    assert keyboard[0][0].text == texts.STUDENT_YES_BUTTON
    assert keyboard[1][0].text == texts.STUDENT_NO_BUTTON


def test_recheck_keyboard():
    assert recheck_keyboard()[0][0].type.data == texts.MEMBERSHIP_CALLBACK_DATA


def test_ready_keyboard():
    keyboard = ready_keyboard()
    assert keyboard[0][0].type.data == texts.LIBRARY_CALLBACK_DATA
    assert keyboard[1][0].type.data == texts.MEMBERSHIP_CALLBACK_DATA
