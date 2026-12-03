"""Structured JSON-lines logging with rotation and app-timezone timestamps."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from broca_bot.config import Settings
from broca_bot.utils.paths import secure_file

_MAX_BYTES = 2_000_000
_BACKUP_COUNT = 3

# Attributes present on every LogRecord; anything else came from ``extra=``.
_STANDARD_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)


class PrivateRotatingFileHandler(RotatingFileHandler):
    """Keep initial and newly rotated log files private."""

    def _open(self):
        path = Path(self.baseFilename)
        secure_file(path)
        stream = super()._open()
        try:
            secure_file(path)
        except OSError:
            stream.close()
            raise
        return stream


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


def setup_logging(settings: Settings, *, log_to_file: bool = True) -> None:
    """Configure JSON logs to stdout and, optionally, the rotating file.

    Maintenance commands use stdout only to avoid multiple processes rotating
    the same file. ``logs_dir`` must already exist when file logging is enabled.
    Repeated calls replace the handlers this function installed.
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

    if log_to_file:
        log_path = settings.logs_dir / "broca.log"
        for existing in settings.logs_dir.glob("broca.log*"):
            secure_file(existing)
        file_handler = PrivateRotatingFileHandler(
            log_path,
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
        secure_file(log_path)
        file_handler.setFormatter(formatter)
        file_handler._broca_handler = True  # type: ignore[attr-defined]
        root.addHandler(file_handler)

    # Telethon is chatty at INFO level; keep only warnings and above.
    logging.getLogger("telethon").setLevel(logging.WARNING)
