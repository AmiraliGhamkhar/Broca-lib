"""Tests for the cross-process single-instance lock."""

from __future__ import annotations

import pytest

from broca_bot.utils.single_instance import AlreadyRunningError, SingleInstanceLock


def test_lock_acquire_and_release(tmp_path):
    lock_path = tmp_path / "bot.lock"
    with SingleInstanceLock(lock_path):
        assert lock_path.exists()
    # After release, a new lock can be acquired.
    with SingleInstanceLock(lock_path):
        pass


def test_second_lock_rejected(tmp_path):
    lock_path = tmp_path / "bot.lock"
    with SingleInstanceLock(lock_path):
        with pytest.raises(AlreadyRunningError):
            with SingleInstanceLock(lock_path):
                pass


def test_lock_writes_pid(tmp_path):
    import os

    lock_path = tmp_path / "bot.lock"
    with SingleInstanceLock(lock_path):
        assert lock_path.read_text().strip() == str(os.getpid())
