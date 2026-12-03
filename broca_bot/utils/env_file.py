"""Minimal stdlib-only ``.env`` loader for local development.

Real environment variables always take precedence: this loader never
overwrites a variable that is already set in the process environment.
"""

from __future__ import annotations

import os
from pathlib import Path


def parse_env_file(text: str) -> dict[str, str]:
    """Parse ``KEY=VALUE`` lines; supports comments, blank lines, ``export``
    prefixes, and single/double quoted values."""
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def load_env_file(path: Path) -> dict[str, str]:
    """Read *path* if it exists and return its values (missing file → ``{}``)."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    return parse_env_file(text)


def apply_env_file(path: Path) -> None:
    """Load *path* into ``os.environ`` without overriding existing variables."""
    for key, value in load_env_file(path).items():
        os.environ.setdefault(key, value)
