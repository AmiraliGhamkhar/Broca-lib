"""Tests for the stdlib .env loader."""

from __future__ import annotations

from broca_bot.utils.env_file import apply_env_file, load_env_file, parse_env_file


def test_parse_basic():
    text = "A=1\nB=two\n"
    assert parse_env_file(text) == {"A": "1", "B": "two"}


def test_parse_comments_and_blanks():
    text = "# comment\n\nA=1\n  # another\nB=2\n"
    assert parse_env_file(text) == {"A": "1", "B": "2"}


def test_parse_export_prefix():
    assert parse_env_file("export TOKEN=abc") == {"TOKEN": "abc"}


def test_parse_quotes():
    text = 'A="hello world"\nB=\'single\'\n'
    assert parse_env_file(text) == {"A": "hello world", "B": "single"}


def test_parse_value_with_equals():
    assert parse_env_file("TOKEN=123:abc=def") == {"TOKEN": "123:abc=def"}


def test_parse_ignores_lines_without_equals():
    assert parse_env_file("JUSTAKEY\nA=1") == {"A": "1"}


def test_load_missing_file_returns_empty(tmp_path):
    assert load_env_file(tmp_path / "nope.env") == {}


def test_load_existing_file(tmp_path):
    path = tmp_path / ".env"
    path.write_text("A=1\n", encoding="utf-8")
    assert load_env_file(path) == {"A": "1"}


def test_apply_does_not_override_existing(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("A=from_file\nB=from_file\n", encoding="utf-8")
    monkeypatch.setenv("A", "from_env")
    monkeypatch.delenv("B", raising=False)
    apply_env_file(path)
    import os

    assert os.environ["A"] == "from_env"  # real env wins
    assert os.environ["B"] == "from_file"  # filled from file
