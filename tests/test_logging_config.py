"""Tests for structured logging setup."""

from __future__ import annotations

import json
import logging

from broca_bot.logging_config import setup_logging
from broca_bot.utils.paths import ensure_data_dirs


def _broca_handlers() -> list:
    return [h for h in logging.getLogger().handlers if getattr(h, "_broca_handler", False)]


def test_setup_writes_json_with_timezone(settings):
    ensure_data_dirs(settings)
    setup_logging(settings)
    logging.getLogger("broca_test").info("hello", extra={"user_id": 7})
    for handler in _broca_handlers():
        handler.flush()

    log_file = settings.logs_dir / "broca.log"
    assert log_file.exists()
    lines = log_file.read_text(encoding="utf-8").strip().splitlines()
    assert lines
    record = json.loads(lines[-1])
    assert record["message"] == "hello"
    assert record["user_id"] == 7
    assert record["level"] == "INFO"
    assert "+03:30" in record["timestamp"]  # Asia/Tehran


def test_setup_is_idempotent(settings):
    ensure_data_dirs(settings)
    setup_logging(settings)
    first = len(_broca_handlers())
    setup_logging(settings)
    second = len(_broca_handlers())
    assert first == second == 2  # stdout + rotating file


def test_telethon_logger_quieted(settings):
    ensure_data_dirs(settings)
    setup_logging(settings)
    assert logging.getLogger("telethon").level == logging.WARNING
