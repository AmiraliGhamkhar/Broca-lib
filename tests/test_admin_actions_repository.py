"""Admin actions audit-log tests."""

from __future__ import annotations


def test_record_and_list_recent(repos):
    action = repos.admin_actions.record(
        6094930586, "upload_document", target_id=1, details="added notes"
    )
    assert action.action == "upload_document"
    assert action.admin_telegram_id == 6094930586
    assert action.target_id == 1
    recent = repos.admin_actions.list_recent()
    assert recent[0].id == action.id


def test_list_by_admin(repos):
    repos.admin_actions.record(6094930586, "ban_user", target_id=5)
    repos.admin_actions.record(163670493, "create_category", target_id=2)
    assert len(repos.admin_actions.list_by_admin(6094930586)) == 1
    assert len(repos.admin_actions.list_by_admin(163670493)) == 1


def test_recent_ordering_newest_first(repos):
    repos.admin_actions.record(1, "first")
    repos.admin_actions.record(1, "second")
    recent = repos.admin_actions.list_recent()
    assert recent[0].action == "second"
