"""Domain exceptions for the data layer.

Repositories translate ``sqlite3`` errors into these so callers never need to
import ``sqlite3`` or parse driver-specific messages.
"""

from __future__ import annotations

import functools
import sqlite3
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


class RepositoryError(Exception):
    """Base class for all data-layer errors."""


class IntegrityViolationError(RepositoryError):
    """A constraint (unique, foreign key, check) was violated."""


class DuplicateUserError(IntegrityViolationError):
    """A user with the given Telegram ID already exists."""


class CategoryValidationError(RepositoryError):
    """Invalid category hierarchy (missing parent, self-parent, or cycle)."""


def wrap_db_errors(func: Callable[..., T]) -> Callable[..., T]:
    """Decorator translating ``sqlite3`` errors into ``RepositoryError``.

    Domain errors raised inside the method (e.g. ``DuplicateUserError``) are not
    ``sqlite3.Error`` subclasses, so they pass through untouched.
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except sqlite3.IntegrityError as exc:
            raise IntegrityViolationError(str(exc)) from exc
        except sqlite3.Error as exc:
            raise RepositoryError(str(exc)) from exc

    return wrapper
