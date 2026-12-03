"""Structured JSON-lines logging with rotation and app-timezone timestamps."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler

from broca_bot.config import Settings

_MAX_BYTES = 2_000_000
_BACKUP_COUNT = 3

# Attributes present on every LogRecord; anything else came from ``extra=``.
_STANDARD_ATTRS = frozenset(
    {
        "args", "asctime", "created", "exc_info", "exc_text", "filename",
        "funcName", "levelname", "levelno", "lineno", "module", "msecs",
        "message", "msg", "name", "pathname", "process", "processName",
        "relativeCreated", "stack_info", "taskName", "thread", "threadName",
    }
)


class JsonFormatter(logging.Formatter):
    """Render each record as one JSON object with a timezone-aware timestamp."""

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self._timezone = settings.app_timezone

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, self._timezone).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(settings: Settings) -> None:
    """Configure root logging: JSON to stdout plus a rotating file under ``logs_dir``.

    Idempotent: calling it again replaces the handlers this function installed.
    ``logs_dir`` must already exist (see ``utils.paths.ensure_data_dirs``).
    """
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_broca_handler", False):
            root.removeHandler(handler)
            handler.close()

    root.setLevel(settings.log_level)
    formatter = JsonFormatter(settings)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    stream_handler._broca_handler = True  # type: ignore[attr-defined]
    root.addHandler(stream_handler)

    file_handler = RotatingFileHandler(
        settings.logs_dir / "broca.log",
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler._broca_handler = True  # type: ignore[attr-defined]
    root.addHandler(file_handler)

    # Telethon is chatty at INFO level; keep only warnings and above.
    logging.getLogger("telethon").setLevel(logging.WARNING)
