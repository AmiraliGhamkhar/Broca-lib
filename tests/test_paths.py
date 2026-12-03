"""Tests for persistent data-directory creation."""

from __future__ import annotations

from broca_bot.utils.paths import ensure_data_dirs


def test_ensure_data_dirs_creates_tree(settings):
    ensure_data_dirs(settings)
    assert settings.data_dir.is_dir()
    assert settings.sessions_dir.is_dir()
    assert settings.documents_dir.is_dir()
    assert settings.logs_dir.is_dir()


def test_ensure_data_dirs_idempotent(settings):
    ensure_data_dirs(settings)
    ensure_data_dirs(settings)  # must not raise
    assert settings.logs_dir.is_dir()
