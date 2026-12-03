"""Users repository tests: creation, duplicates, status, bans, search."""

from __future__ import annotations

import pytest

from broca_bot.repositories.errors import DuplicateUserError


def test_create_user(repos):
    user = repos.users.create(111, username="ali", first_name="Ali")
    assert user.id > 0
    assert user.telegram_id == 111
    assert user.username == "ali"
    assert user.is_banned is False
    assert user.is_isfahan_student is None  # not yet self-declared
    assert user.created_at


def test_duplicate_telegram_id_raises(repos):
    repos.users.create(111)
    with pytest.raises(DuplicateUserError):
        repos.users.create(111)


def test_get_or_create_returns_existing(repos):
    first = repos.users.get_or_create(111, first_name="Ali")
    second = repos.users.get_or_create(111, first_name="Updated")
    assert first.id == second.id
    assert repos.users.count() == 1
    assert second.first_name == "Updated"


def test_get_by_telegram_id(repos):
    repos.users.create(111)
    assert repos.users.get_by_telegram_id(111).telegram_id == 111
    assert repos.users.get_by_telegram_id(999) is None


def test_student_status_round_trip(repos):
    repos.users.create(111)
    repos.users.set_student_status(111, True)
    assert repos.users.get_by_telegram_id(111).is_isfahan_student is True
    repos.users.set_student_status(111, False)
    assert repos.users.get_by_telegram_id(111).is_isfahan_student is False
    repos.users.set_student_status(111, None)
    assert repos.users.get_by_telegram_id(111).is_isfahan_student is None


def test_ban_and_unban(repos):
    repos.users.create(111)
    repos.users.ban(111, reason="spam")
    banned = repos.users.get_by_telegram_id(111)
    assert banned.is_banned is True
    assert banned.ban_reason == "spam"
    assert banned.banned_at

    repos.users.unban(111)
    unbanned = repos.users.get_by_telegram_id(111)
    assert unbanned.is_banned is False
    assert unbanned.ban_reason is None
    assert unbanned.banned_at is None


def test_search_by_username_and_id(repos):
    repos.users.create(111, username="ali_reza", first_name="Ali")
    repos.users.create(222, username="sara", first_name="Sara")
    assert any(u.telegram_id == 111 for u in repos.users.search("ali"))
    assert any(u.telegram_id == 222 for u in repos.users.search("222"))


def test_touch_last_seen(repos):
    repos.users.create(111)
    before = repos.users.get_by_telegram_id(111).last_seen_at
    repos.users.touch_last_seen(111)
    after = repos.users.get_by_telegram_id(111).last_seen_at
    assert after >= before


def test_list_all_and_count(repos):
    for telegram_id in (1, 2, 3):
        repos.users.create(telegram_id)
    assert repos.users.count() == 3
    assert len(repos.users.list_all()) == 3
