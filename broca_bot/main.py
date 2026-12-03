"""Application entrypoint: startup, signal handling, graceful shutdown."""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sqlite3
import sys

from broca_bot import __version__
from broca_bot.config import ConfigError, Settings, load_settings
from broca_bot.core.telegram_client import StartupError, build_client, start_bot
from broca_bot.handlers import register_handlers
from broca_bot.logging_config import setup_logging
from broca_bot.repositories import Repositories, create_repositories
from broca_bot.repositories.database import Database
from broca_bot.utils.paths import ensure_data_dirs
from broca_bot.utils.single_instance import AlreadyRunningError, SingleInstanceLock

logger = logging.getLogger(__name__)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="broca-bot",
        description="Broca Library Telegram bot (کتابخانه بروکا)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate configuration and prepare data directories, then exit without connecting",
    )
    parser.add_argument("--version", action="version", version=f"Broca Library {__version__}")
    return parser.parse_args(argv)


async def _run(
    settings: Settings,
    repos: Repositories | None = None,
    stop_event: asyncio.Event | None = None,
) -> int:
    if repos is None:
        database = Database(settings.database_path)
        database.initialize()
        repos = create_repositories(database)
    loop = asyncio.get_running_loop()
    client = build_client(settings)
    stop = stop_event if stop_event is not None else asyncio.Event()
    installed = _install_signal_handlers(stop)
    try:
        await start_bot(client, settings)
        me = await client.get_me()
        register_handlers(client, settings, repos)
        logger.info(
            "bot started",
            extra={
                "bot_id": me.id,
                "bot_username": me.username,
                "channel": settings.channel_username,
                "data_dir": str(settings.data_dir),
            },
        )
        disconnected = asyncio.ensure_future(client.disconnected)
        stop_task = asyncio.create_task(stop.wait())
        done, _pending = await asyncio.wait(
            {disconnected, stop_task}, return_when=asyncio.FIRST_COMPLETED
        )
        stop_task.cancel()
        if stop.is_set():
            logger.info("shutdown signal received; stopping gracefully")
            return 0
        logger.warning("Telegram connection lost; exiting so the supervisor can restart")
        return 1
    except StartupError as exc:
        logger.error("startup failed: %s", exc)
        return 1
    finally:
        for sig in installed:
            loop.remove_signal_handler(sig)
        await client.disconnect()
        logger.info("bot stopped")


def _install_signal_handlers(stop: asyncio.Event) -> list[signal.Signals]:
    loop = asyncio.get_running_loop()
    installed: list[signal.Signals] = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            # Platforms without loop signal support fall back to KeyboardInterrupt.
            continue
        installed.append(sig)
    return installed


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    try:
        ensure_data_dirs(settings)
    except OSError as exc:
        print(f"Cannot prepare data directory {settings.data_dir}: {exc}", file=sys.stderr)
        return 2

    setup_logging(settings)
    logger.info(
        "configuration loaded",
        extra={
            "version": __version__,
            "data_dir": str(settings.data_dir),
            "channel": settings.channel_username,
            "timezone": settings.app_timezone.key,
            "admins": len(settings.admin_ids),
        },
    )

    try:
        database = Database(settings.database_path)
        database.initialize()
    except (OSError, sqlite3.Error) as exc:
        logger.error("database initialization failed: %s", exc)
        return 2
    logger.info(
        "database ready",
        extra={
            "database": str(settings.database_path),
            "schema_version": database.schema_version(),
        },
    )

    if args.check:
        print("Configuration OK")
        print(f"  data directory : {settings.data_dir}")
        print(f"  database       : {settings.database_path}")
        print(f"  session file   : {settings.session_path}")
        print(f"  channel        : {settings.channel_url}")
        print(f"  timezone       : {settings.app_timezone.key}")
        print(f"  administrators : {len(settings.admin_ids)}")
        return 0

    repos = create_repositories(database)
    try:
        with SingleInstanceLock(settings.lock_path):
            return asyncio.run(_run(settings, repos))
    except AlreadyRunningError as exc:
        logger.error("%s", exc)
        return 2
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
