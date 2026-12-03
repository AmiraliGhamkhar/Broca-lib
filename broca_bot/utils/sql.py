"""Small helpers for parameterized SQLite queries."""


def contains_pattern(value: str) -> str:
    """Escape LIKE metacharacters and return a literal substring pattern.

    Pair with ``LIKE ? ESCAPE '\\'``; parameters still protect against SQL injection.
    """
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
