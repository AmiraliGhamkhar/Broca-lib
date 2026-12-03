"""Tests for onboarding keyboard builders."""

from __future__ import annotations

from broca_bot import texts
from broca_bot.keyboards.user import (
    access_button_keyboard,
    join_keyboard,
    ready_keyboard,
    student_question_keyboard,
)
from tests.doubles import button_url, require_button_data


def test_join_keyboard():
    keyboard = join_keyboard("https://t.me/BrocaMed")
    assert button_url(keyboard[0][0]) == "https://t.me/BrocaMed"
    assert require_button_data(keyboard[1][0]) == texts.MEMBERSHIP_CALLBACK_DATA


def test_student_question_keyboard():
    keyboard = student_question_keyboard()
    assert require_button_data(keyboard[0][0]) == texts.STUDENT_YES_CALLBACK_DATA
    assert require_button_data(keyboard[1][0]) == texts.STUDENT_NO_CALLBACK_DATA
    assert keyboard[0][0].text == texts.STUDENT_YES_BUTTON
    assert keyboard[1][0].text == texts.STUDENT_NO_BUTTON


def test_access_button_keyboard():
    assert require_button_data(access_button_keyboard()[0][0]) == texts.MEMBERSHIP_CALLBACK_DATA


def test_ready_keyboard():
    """Ready offers exactly one next step — the library — with no duplicate menu."""
    keyboard = ready_keyboard()
    assert len(keyboard) == 1
    assert require_button_data(keyboard[0][0]) == texts.LIBRARY_CALLBACK_DATA


# --- Phase 8: one consistent button vocabulary ------------------------------


def test_no_two_button_constants_share_a_label():
    """Distinct actions must not wear the same clothes."""
    from broca_bot import texts as t

    labels: dict[str, list[str]] = {}
    for name in dir(t):
        if name.endswith("_BUTTON") and not name.startswith("_"):
            value = getattr(t, name)
            if isinstance(value, str):
                labels.setdefault(value, []).append(name)
    duplicates = {label: names for label, names in labels.items() if len(names) > 1}
    assert not duplicates, f"duplicate button labels: {duplicates}"


def test_navigation_buttons_are_used_consistently():
    """Back/Home/Prev/Next come from the shared constants, not ad-hoc strings."""
    from broca_bot import texts as t

    for constant in ("BACK_BUTTON", "HOME_BUTTON", "PREV_BUTTON", "NEXT_BUTTON"):
        assert getattr(t, constant)  # exists
    # The library keyboard must use exactly these labels.
    from broca_bot.keyboards import library as kbd

    class Node:
        class category:
            name = "c"
            id = 1

        document_count = 0

    class View:
        category = None
        subcategories = [Node()]
        documents = []
        category_page = 1
        category_total_pages = 3
        page = 0
        total_pages = 1
        parent_id = None

    from typing import cast

    from broca_bot.services.library import LibraryView

    labels = [b.text for row in kbd.home_keyboard(cast(LibraryView, View())) for b in row]
    assert t.PREV_BUTTON in labels and t.NEXT_BUTTON in labels


def test_screen_texts_name_the_button_they_refer_to():
    """Copy that names a specific button must use that button's exact label.

    Catches the class of bug where a label is renamed but the prose still says
    «بررسی عضویت» while the button reads «بررسی دسترسی».
    """
    import re

    from broca_bot import texts as t

    referenced: list[tuple[str, str]] = []
    for name in dir(t):
        value = getattr(t, name)
        if isinstance(value, str):
            referenced.extend((name, phrase) for phrase in re.findall(r"دکمهٔ «([^»]+)»", value))
    assert referenced, "expected the copy to reference buttons by name"

    labels = {
        getattr(t, name)
        for name in dir(t)
        if name.endswith("_BUTTON") and isinstance(getattr(t, name), str)
    }

    def bare(label: str) -> str:
        """Strip a leading emoji/pictograph so «رد کردن» matches «⏭ رد کردن»."""
        parts = label.split(" ", 1)
        return parts[1] if len(parts) == 2 and not parts[0][:1].isalnum() else label

    bare_labels = {bare(label) for label in labels}
    for constant, phrase in referenced:
        assert phrase in labels or phrase in bare_labels, (
            f"{constant} references a missing button label: {phrase!r}"
        )
