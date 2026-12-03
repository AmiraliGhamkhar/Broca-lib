"""Configuration parsing and validation tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from broca_bot.config import ConfigError, load_settings


def test_valid_env_loads(settings):
    assert settings.api_id == 12345
    assert settings.channel_username == "BrocaMed"
    assert settings.channel_url == "https://t.me/BrocaMed"
    assert settings.admin_ids == frozenset({6094930586, 163670493})
    assert settings.app_timezone.key == "Asia/Tehran"
    assert settings.log_level == "INFO"


def test_defaults_applied(valid_env):
    env = valid_env()
    env.pop("BROCA_DATA_DIR")
    # Point HOME at a temp dir so the default ~/broca-data stays outside the repo.
    settings = load_settings(env)
    assert settings.channel_username == "BrocaMed"
    assert settings.admin_ids == frozenset({6094930586, 163670493})


def test_channel_normalization(valid_env):
    for raw in ("@BrocaMed", "BrocaMed", "https://t.me/BrocaMed", "t.me/BrocaMed"):
        settings = load_settings(valid_env(BROCA_CHANNEL_USERNAME=raw))
        assert settings.channel_username == "BrocaMed"


def test_admin_ids_custom(valid_env):
    settings = load_settings(valid_env(ADMIN_IDS="111, 222 ,333"))
    assert settings.admin_ids == frozenset({111, 222, 333})


def test_admin_ids_deduplicated(valid_env):
    settings = load_settings(valid_env(ADMIN_IDS="111,111,222"))
    assert settings.admin_ids == frozenset({111, 222})


@pytest.mark.parametrize("missing", ["BOT_TOKEN", "API_ID", "API_HASH"])
def test_missing_required_raises(valid_env, missing):
    env = valid_env()
    env.pop(missing)
    with pytest.raises(ConfigError) as exc:
        load_settings(env)
    assert missing in str(exc.value)


def test_all_missing_reported_together(valid_env):
    env = valid_env()
    for key in ("BOT_TOKEN", "API_ID", "API_HASH"):
        env.pop(key)
    with pytest.raises(ConfigError) as exc:
        load_settings(env)
    message = str(exc.value)
    assert "BOT_TOKEN" in message and "API_ID" in message and "API_HASH" in message


def test_invalid_api_id(valid_env):
    with pytest.raises(ConfigError, match="API_ID"):
        load_settings(valid_env(API_ID="not-a-number"))


def test_invalid_bot_token_shape(valid_env):
    with pytest.raises(ConfigError, match="BOT_TOKEN"):
        load_settings(valid_env(BOT_TOKEN="no-colon-here"))


def test_invalid_admin_ids(valid_env):
    with pytest.raises(ConfigError, match="ADMIN_IDS"):
        load_settings(valid_env(ADMIN_IDS="123,abc"))


def test_empty_admin_ids(valid_env):
    with pytest.raises(ConfigError, match="ADMIN_IDS"):
        load_settings(valid_env(ADMIN_IDS=" , "))


def test_invalid_channel(valid_env):
    with pytest.raises(ConfigError, match="BROCA_CHANNEL_USERNAME"):
        load_settings(valid_env(BROCA_CHANNEL_USERNAME="x"))


def test_invalid_timezone(valid_env):
    with pytest.raises(ConfigError, match="APP_TIMEZONE"):
        load_settings(valid_env(APP_TIMEZONE="Not/AZone"))


def test_invalid_log_level(valid_env):
    with pytest.raises(ConfigError, match="LOG_LEVEL"):
        load_settings(valid_env(LOG_LEVEL="VERBOSE"))


def test_data_dir_inside_repo_rejected(valid_env):
    from broca_bot.config import _REPO_ROOT

    assert _REPO_ROOT is not None
    with pytest.raises(ConfigError, match="outside the Git checkout"):
        load_settings(valid_env(BROCA_DATA_DIR=str(_REPO_ROOT / "data")))


def test_data_dir_outside_repo_accepted(valid_env, tmp_path):
    settings = load_settings(valid_env(BROCA_DATA_DIR=str(tmp_path / "elsewhere")))
    assert settings.data_dir == (tmp_path / "elsewhere").resolve()


def test_session_path_under_data_dir(settings):
    assert settings.session_path == settings.data_dir / "sessions" / "broca.session"
    assert settings.documents_dir == settings.data_dir / "documents"
    assert settings.logs_dir == settings.data_dir / "logs"


def test_is_admin(settings):
    assert settings.is_admin(6094930586)
    assert settings.is_admin(163670493)
    assert not settings.is_admin(999)
    assert not settings.is_admin(None)


def test_default_data_dir_uses_home(valid_env, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    env = valid_env()
    env.pop("BROCA_DATA_DIR")
    settings = load_settings(env)
    assert settings.data_dir == (tmp_path / "broca-data").resolve()


def test_settings_are_frozen(settings):
    from dataclasses import FrozenInstanceError

    with pytest.raises(FrozenInstanceError):
        settings.api_id = 999  # type: ignore[misc]


def test_data_dir_expanduser(valid_env, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    settings = load_settings(valid_env(BROCA_DATA_DIR="~/my-broca"))
    assert settings.data_dir == (tmp_path / "my-broca").resolve()
    assert isinstance(settings.data_dir, Path)


def test_default_max_upload_size(valid_env):
    settings = load_settings(valid_env())
    assert settings.max_upload_size_bytes == 50 * 1024 * 1024


def test_custom_max_upload_size(valid_env):
    settings = load_settings(valid_env(BROCA_MAX_UPLOAD_MB="25"))
    assert settings.max_upload_size_bytes == 25 * 1024 * 1024


@pytest.mark.parametrize("value", ["0", "-5", "abc", "1.5"])
def test_invalid_max_upload_size(valid_env, value):
    with pytest.raises(ConfigError):
        load_settings(valid_env(BROCA_MAX_UPLOAD_MB=value))


def test_load_settings_from_explicit_env_file(tmp_path, monkeypatch, valid_env):
    env_values = valid_env()
    for key in env_values:
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / "broca.env"
    env_file.write_text(
        "\n".join(f"{key}={value}" for key, value in env_values.items()) + "\n",
        encoding="utf-8",
    )
    settings = load_settings(env_file=env_file)
    assert settings.api_id == int(env_values["API_ID"])
    assert settings.data_dir == Path(env_values["BROCA_DATA_DIR"]).resolve()


def test_load_settings_explicit_env_file_overridden_by_process_env(
    tmp_path, monkeypatch, valid_env
):
    env_values = valid_env()
    for key in env_values:
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / "broca.env"
    env_file.write_text(
        "\n".join(f"{key}={value}" for key, value in env_values.items()) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    settings = load_settings(env_file=env_file)
    assert settings.log_level == "DEBUG"


def test_load_settings_missing_explicit_env_file_raises(tmp_path):
    with pytest.raises(ConfigError, match="Environment file not found"):
        load_settings(env_file=tmp_path / "missing.env")


def test_load_settings_rejects_both_env_and_env_file(tmp_path, valid_env):
    env_file = tmp_path / "broca.env"
    env_file.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="not both"):
        load_settings(valid_env(), env_file=env_file)
