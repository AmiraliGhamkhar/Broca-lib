"""Application entrypoint: startup, operator backups, and graceful shutdown."""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sqlite3
import sys
from contextlib import suppress
from pathlib import Path

from telethon.errors import RPCError

from broca_bot import __version__
from broca_bot.config import ConfigError, Settings, load_settings
from broca_bot.core.telegram_client import StartupError, build_client, start_bot
from broca_bot.handlers import register_handlers
from broca_bot.logging_config import setup_logging
from broca_bot.repositories import Repositories, create_repositories
from broca_bot.repositories.database import Database
from broca_bot.services.backup import DEFAULT_BACKUP_RETENTION, create_backup
from broca_bot.utils.paths import cleanup_temporary_dir, ensure_data_dirs
from broca_bot.utils.single_instance import AlreadyRunningError, SingleInstanceLock

logger = logging.getLogger(__name__)


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
        if parsed < 1:
            raise ValueError
        return parsed
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="broca-bot",
        description="Broca Library Telegram bot (کتابخانه بروکا)",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--check",
        action="store_true",
        help="validate configuration and prepare data directories, then exit without connecting",
    )
    action.add_argument(
        "--backup",
        action="store_true",
        help="create a verified online SQLite backup without connecting to Telegram",
    )
    action.add_argument(
        "--verify-db",
        action="store_true",
        help="verify SQLite integrity and foreign keys without initializing or connecting",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="path to an environment file to load before reading settings",
    )
    parser.add_argument(
        "--backup-retain",
        type=_positive_int,
        default=DEFAULT_BACKUP_RETENTION,
        help=f"number of local database snapshots to keep (default: {DEFAULT_BACKUP_RETENTION})",
    )
    parser.add_argument("--version", action="version", version=f"Broca Library {__version__}")
    return parser.parse_args(argv)


async def _run(
    settings: Settings,
    repos: Repositories | None = None,
    stop_event: asyncio.Event | None = None,
    *,
    database: Database | None = None,
) -> int:
    if repos is None:
        database = Database(settings.database_path)
        database.initialize()
        repos = create_repositories(database)
    loop = asyncio.get_running_loop()
    stop = stop_event if stop_event is not None else asyncio.Event()
    installed = _install_signal_handlers(stop)
    client = None
    stop_task: asyncio.Task[bool] | None = None
    disconnected: asyncio.Future | None = None
    try:
        client = build_client(settings)
        # The client starts with updates disabled. Do not register any handlers
        # against a reused session until the account matches the configured bot.
        await start_bot(client, settings)
        me = await client.get_me()
        expected_id = int(settings.bot_token.partition(":")[0])
        if me is None or not me.bot or me.id != expected_id:
            raise StartupError(
                "The stored Telegram session belongs to a different account or bot. "
                "Move the old session aside and authenticate again."
            )
        register_handlers(client, settings, repos)
        await client.set_receive_updates(True)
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
        await asyncio.wait({disconnected, stop_task}, return_when=asyncio.FIRST_COMPLETED)
        if stop.is_set():
            logger.info("shutdown signal received; stopping gracefully")
            return 0
        logger.warning("Telegram connection lost; exiting so the supervisor can restart")
        return 1
    except (StartupError, RPCError, OSError, sqlite3.Error) as exc:
        logger.error("startup or Telegram connection failed: %s", exc)
        return 1
    finally:
        if stop_task is not None:
            stop_task.cancel()
            with suppress(asyncio.CancelledError):
                await stop_task
        for sig in installed:
            loop.remove_signal_handler(sig)
        if client is not None:
            try:
                await client.disconnect()
            except (RPCError, OSError, sqlite3.Error):
                logger.exception("Telegram disconnect failed")
        if disconnected is not None and not disconnected.done():
            disconnected.cancel()
            with suppress(asyncio.CancelledError):
                await disconnected
        if database is not None:
            try:
                busy, _, _ = await asyncio.to_thread(database.checkpoint)
                if busy:
                    logger.warning("WAL checkpoint was busy; SQLite will recover it on restart")
            except (OSError, sqlite3.Error):
                logger.exception("WAL checkpoint failed; SQLite will recover it on restart")
        logger.info("bot stopped")


def _install_signal_handlers(stop: asyncio.Event) -> list[signal.Signals]:
    loop = asyncio.get_running_loop()
    installed: list[signal.Signals] = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            continue
        installed.append(sig)
    return installed


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        settings = load_settings(env_file=args.env_file)
    except ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.verify_db:
        setup_logging(settings, log_to_file=False)
        database = Database(settings.database_path)
        if not settings.database_path.is_file() or settings.database_path.stat().st_size == 0:
            print(
                f"Database file is missing or empty: {settings.database_path}",
                file=sys.stderr,
            )
            return 2
        try:
            integrity = database.integrity_check()
            with database.connection() as conn:
                foreign_keys = [tuple(row) for row in conn.execute("PRAGMA foreign_key_check")]
            version = database.schema_version()
        except (OSError, sqlite3.Error) as exc:
            logger.error("database verification failed: %s", exc)
            return 2
        if integrity != ["ok"] or foreign_keys:
            logger.error(
                "database verification failed",
                extra={"integrity": integrity, "foreign_keys": foreign_keys},
            )
            print(
                f"Database verification failed (integrity={integrity}, "
                f"foreign_keys={len(foreign_keys)})",
                file=sys.stderr,
            )
            return 2
        print(
            f"Database OK (schema v{version}, integrity=ok, foreign_keys=0): "
            f"{settings.database_path}"
        )
        return 0

    try:
        ensure_data_dirs(settings)
        setup_logging(settings, log_to_file=not (args.check or args.backup))
    except OSError as exc:
        print(f"Cannot prepare data directory {settings.data_dir}: {exc}", file=sys.stderr)
        return 2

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

    database = Database(settings.database_path)
    if args.backup:
        try:
            destination = create_backup(database, settings.backups_dir, retain=args.backup_retain)
        except (OSError, sqlite3.Error, ValueError) as exc:
            logger.error("database backup failed: %s", exc)
            return 2
        print(f"Database backup created: {destination}")
        return 0

    try:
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
            removed = cleanup_temporary_dir(settings.temporary_dir)
            if removed:
                logger.info("removed %s abandoned temporary upload(s)", removed)
            return asyncio.run(_run(settings, repos, database=database))
    except AlreadyRunningError as exc:
        logger.error("%s", exc)
        return 2
    except OSError as exc:
        logger.error("instance lock or startup failed: %s", exc)
        return 2
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
