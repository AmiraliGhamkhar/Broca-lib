"""Shared formatting and safe integer bounds (dependency-free)."""

from __future__ import annotations

# Maximum signed 64-bit integer supported by SQLite INTEGER columns.
SQLITE_MAX_INT = (1 << 63) - 1


def truncate_telegram(text: str, limit: int) -> str:
    """Truncate to at most *limit* UTF-16 units (Telegram's length measure)."""
    used = 0
    for index, char in enumerate(text):
        units = 2 if ord(char) > 0xFFFF else 1
        if used + units > limit:
            # Reserve one unit for an ellipsis when truncation is necessary.
            prefix = text[:index]
            while prefix and used >= limit:
                last = prefix[-1]
                prefix = prefix[:-1]
                used -= 2 if ord(last) > 0xFFFF else 1
            return prefix + ("…" if limit > 0 else "")
        used += units
    return text


def human_size(size: int) -> str:
    """Human-readable byte size used by document, storage, and stats views."""
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def parse_sqlite_id(raw: str) -> int | None:
    """Parse a positive ASCII integer that fits in a signed 64-bit SQLite INTEGER."""
    token = raw.strip()
    if not token or len(token) > 19 or not token.isascii() or not token.isdigit():
        return None
    value = int(token)
    if value <= 0 or value > SQLITE_MAX_INT:
        return None
    return value


def parse_non_negative_sqlite_int(raw: str) -> int | None:
    """Parse a non-negative ASCII integer that fits in a signed 64-bit SQLite INTEGER."""
    token = raw.strip()
    if not token or len(token) > 19 or not token.isascii() or not token.isdigit():
        return None
    value = int(token)
    if value > SQLITE_MAX_INT:
        return None
    return value
