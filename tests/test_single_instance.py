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


def test_existing_lock_permissions_are_restricted(tmp_path):
    lock_path = tmp_path / "bot.lock"
    lock_path.write_text("old")
    lock_path.chmod(0o644)
    with SingleInstanceLock(lock_path):
        assert lock_path.stat().st_mode & 0o777 == 0o600


def test_lock_refuses_symlink_without_modifying_target(tmp_path):
    import os

    if not hasattr(os, "O_NOFOLLOW"):
        pytest.skip("O_NOFOLLOW unavailable")
    target = tmp_path / "keep.txt"
    target.write_text("do not truncate")
    lock_path = tmp_path / "bot.lock"
    lock_path.symlink_to(target)
    with pytest.raises(OSError):
        with SingleInstanceLock(lock_path):
            pass
    assert target.read_text() == "do not truncate"


def test_lock_refuses_hardlink_without_modifying_target(tmp_path):
    import os

    target = tmp_path / "keep.txt"
    target.write_text("do not truncate")
    lock_path = tmp_path / "bot.lock"
    os.link(target, lock_path)
    with pytest.raises(OSError, match="unshared regular file"):
        with SingleInstanceLock(lock_path):
            pass
    assert target.read_text() == "do not truncate"
