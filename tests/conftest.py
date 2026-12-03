"""Shared pytest fixtures (no network, no real Telegram)."""

from __future__ import annotations

import logging

import pytest

from broca_bot.config import Settings, load_settings


@pytest.fixture
def valid_env(tmp_path):
    """Factory returning a valid environment mapping with a temp data dir."""

    def factory(**overrides: str) -> dict[str, str]:
        env = {
            "BOT_TOKEN": "123456789:AAH-test-token-value",
            "API_ID": "12345",
            "API_HASH": "0123456789abcdef0123456789abcdef",
            "ADMIN_IDS": "6094930586,163670493",
            "BROCA_DATA_DIR": str(tmp_path / "broca-data"),
        }
        env.update(overrides)
        return env

    return factory


@pytest.fixture
def settings(valid_env) -> Settings:
    return load_settings(valid_env())


@pytest.fixture(autouse=True)
def _clean_logging():
    """Remove Broca logging handlers after each test to avoid leaks."""
    yield
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_broca_handler", False):
            root.removeHandler(handler)
            handler.close()


@pytest.fixture
def db(tmp_path):
    """A freshly initialized SQLite database in a temp directory."""
    from broca_bot.repositories.database import Database

    database = Database(tmp_path / "database" / "broca.sqlite3")
    database.initialize()
    return database


@pytest.fixture
def repos(db):
    """All repositories wired to the temp database."""
    from broca_bot.repositories import create_repositories

    return create_repositories(db)
