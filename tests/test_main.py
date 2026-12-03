"""Startup validation and graceful-shutdown tests."""

from __future__ import annotations

import asyncio
import os
import signal

import pytest
from telethon.errors import AccessTokenInvalidError, ApiIdInvalidError

import broca_bot.main as main_mod
from tests.doubles import FakeClient


def _set_env(monkeypatch, env: dict[str, str]) -> None:
    for key, value in env.items():
        monkeypatch.setenv(key, value)


def test_check_ok(valid_env, monkeypatch, capsys):
    _set_env(monkeypatch, valid_env())
    assert main_mod.main(["--check"]) == 0
    assert "Configuration OK" in capsys.readouterr().out


def test_check_missing_token(valid_env, monkeypatch, capsys):
    env = valid_env()
    env.pop("BOT_TOKEN")
    _set_env(monkeypatch, env)
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    assert main_mod.main(["--check"]) == 2
    assert "BOT_TOKEN" in capsys.readouterr().err


def test_check_data_dir_inside_repo(valid_env, monkeypatch):
    from broca_bot.config import _REPO_ROOT

    assert _REPO_ROOT is not None
    _set_env(monkeypatch, valid_env(BROCA_DATA_DIR=str(_REPO_ROOT / "data")))
    assert main_mod.main(["--check"]) == 2


async def test_run_graceful_stop(settings, monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(main_mod, "build_client", lambda s: client)
    stop = asyncio.Event()
    task = asyncio.create_task(main_mod._run(settings, stop_event=stop))
    await asyncio.wait_for(client.started.wait(), timeout=5)
    assert client.handlers  # handlers were registered
    stop.set()
    code = await asyncio.wait_for(task, timeout=5)
    assert code == 0
    assert client.disconnect_called


async def test_run_returns_1_on_connection_lost(settings, monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(main_mod, "build_client", lambda s: client)
    task = asyncio.create_task(main_mod._run(settings))
    await asyncio.wait_for(client.started.wait(), timeout=5)
    client.disconnected.set_result(None)  # simulate Telegram dropping the connection
    code = await asyncio.wait_for(task, timeout=5)
    assert code == 1
    assert client.disconnect_called


@pytest.mark.parametrize(
    "error",
    [AccessTokenInvalidError(request=None), ApiIdInvalidError(request=None)],
)
async def test_run_startup_failure(settings, monkeypatch, error):
    client = FakeClient()
    client.start_error = error
    monkeypatch.setattr(main_mod, "build_client", lambda s: client)
    code = await main_mod._run(settings)
    assert code == 1
    assert client.disconnect_called


async def test_signal_handlers_set_stop():
    stop = asyncio.Event()
    installed = main_mod._install_signal_handlers(stop)
    if not installed:
        pytest.skip("loop signal handlers unsupported on this platform")
    try:
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.wait_for(stop.wait(), timeout=5)
    finally:
        loop = asyncio.get_running_loop()
        for sig in installed:
            loop.remove_signal_handler(sig)
    assert stop.is_set()


def test_run_reports_unusable_instance_lock(valid_env, monkeypatch):
    from broca_bot.config import load_settings
    from broca_bot.utils.paths import ensure_data_dirs

    env = valid_env()
    _set_env(monkeypatch, env)
    settings = load_settings(env)
    ensure_data_dirs(settings)
    target = settings.data_dir / "keep.txt"
    target.write_text("keep")
    settings.lock_path.symlink_to(target)
    assert main_mod.main([]) == 2
    assert target.read_text() == "keep"


def test_check_with_explicit_env_file(valid_env, tmp_path, monkeypatch, capsys):
    env_values = valid_env()
    for key in env_values:
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / "prod.env"
    env_file.write_text(
        "\n".join(f"{key}={value}" for key, value in env_values.items()) + "\n",
        encoding="utf-8",
    )
    assert main_mod.main(["--env-file", str(env_file), "--check"]) == 0
    assert "Configuration OK" in capsys.readouterr().out


def test_verify_db_missing_returns_2_without_creating_files(valid_env, monkeypatch, capsys):
    env = valid_env()
    _set_env(monkeypatch, env)
    from broca_bot.config import load_settings

    settings = load_settings(env)
    assert not settings.data_dir.exists()
    assert main_mod.main(["--verify-db"]) == 2
    assert "missing or empty" in capsys.readouterr().err
    assert not settings.data_dir.exists()


def test_verify_db_ok_after_check(valid_env, monkeypatch, capsys):
    env = valid_env()
    _set_env(monkeypatch, env)
    assert main_mod.main(["--check"]) == 0
    capsys.readouterr()
    assert main_mod.main(["--verify-db"]) == 0
    assert "Database OK" in capsys.readouterr().out


def test_verify_db_detects_foreign_key_error(valid_env, monkeypatch, capsys):
    import sqlite3

    from broca_bot.config import load_settings
    from broca_bot.repositories import create_repositories
    from broca_bot.repositories.database import Database

    env = valid_env()
    _set_env(monkeypatch, env)
    assert main_mod.main(["--check"]) == 0
    settings = load_settings(env)
    repos = create_repositories(Database(settings.database_path))
    category = repos.categories.create("c")
    repos.documents.create(
        title="orphan", file_name="a.pdf", stored_file_path="a.pdf", category_id=category.id
    )
    with sqlite3.connect(str(settings.database_path)) as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("DELETE FROM categories WHERE id = ?", (category.id,))
    capsys.readouterr()
    assert main_mod.main(["--verify-db"]) == 2
    assert "verification failed" in capsys.readouterr().err.lower()
