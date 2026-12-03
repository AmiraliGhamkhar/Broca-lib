"""Bot settings key/value store tests."""

from __future__ import annotations


def test_set_and_get(repos):
    repos.bot_settings.set("welcome_text", "سلام")
    assert repos.bot_settings.get("welcome_text") == "سلام"


def test_get_missing_returns_default(repos):
    assert repos.bot_settings.get("missing") is None
    assert repos.bot_settings.get("missing", "fallback") == "fallback"


def test_set_upserts(repos):
    repos.bot_settings.set("key", "1")
    repos.bot_settings.set("key", "2")
    assert repos.bot_settings.get("key") == "2"


def test_delete(repos):
    repos.bot_settings.set("key", "value")
    repos.bot_settings.delete("key")
    assert repos.bot_settings.get("key") is None


def test_get_all(repos):
    repos.bot_settings.set("a", "1")
    repos.bot_settings.set("b", "2")
    assert repos.bot_settings.get_all() == {"a": "1", "b": "2"}
