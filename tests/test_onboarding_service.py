"""Onboarding service tests: every branch of the /start gate."""

from __future__ import annotations

from broca_bot.services.membership import MembershipResult, MembershipStatus
from broca_bot.services.onboarding import LibraryAccess, OnboardingService, OnboardingStep
from tests.doubles import FakeMembership


def _service(repos, status: MembershipStatus) -> OnboardingService:
    return OnboardingService(repos.users, FakeMembership(MembershipResult(status)))


async def test_start_creates_user_and_updates_last_seen(repos):
    service = _service(repos, MembershipStatus.MEMBER)
    outcome = await service.start(telegram_id=42, username="ali", first_name="Ali")
    assert outcome.step is OnboardingStep.ASK_STUDENT_STATUS
    user = repos.users.get_by_telegram_id(42)
    assert user is not None
    assert user.username == "ali"
    assert user.last_seen_at is not None


async def test_banned_stops_access_without_membership_check(repos):
    repos.users.create(42)
    repos.users.ban(42, reason="spam")
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    service = OnboardingService(repos.users, membership)
    outcome = await service.start(telegram_id=42)
    assert outcome.step is OnboardingStep.BANNED
    assert membership.calls == []  # banned users never reach the membership check


async def test_not_member_shows_join(repos):
    service = _service(repos, MembershipStatus.NOT_MEMBER)
    assert (await service.start(telegram_id=42)).step is OnboardingStep.JOIN_CHANNEL


async def test_unverifiable_fails_closed(repos):
    service = _service(repos, MembershipStatus.UNVERIFIABLE)
    assert (await service.start(telegram_id=42)).step is OnboardingStep.MEMBERSHIP_UNVERIFIABLE


async def test_member_with_unknown_status_is_asked(repos):
    service = _service(repos, MembershipStatus.MEMBER)
    assert (await service.start(telegram_id=42)).step is OnboardingStep.ASK_STUDENT_STATUS


async def test_member_student_gets_full_access(repos):
    repos.users.create(42)
    repos.users.set_student_status(42, True)
    outcome = await _service(repos, MembershipStatus.MEMBER).start(telegram_id=42)
    assert outcome.step is OnboardingStep.READY
    assert outcome.access_level is LibraryAccess.FULL


async def test_member_non_student_gets_public_access(repos):
    repos.users.create(42)
    repos.users.set_student_status(42, False)
    outcome = await _service(repos, MembershipStatus.MEMBER).start(telegram_id=42)
    assert outcome.step is OnboardingStep.READY
    assert outcome.access_level is LibraryAccess.PUBLIC


async def test_answer_yes_saves_true_and_grants_full(repos):
    service = _service(repos, MembershipStatus.MEMBER)
    await service.start(telegram_id=42)
    outcome = await service.answer_student_status(42, True)
    assert repos.users.get_by_telegram_id(42).is_isfahan_student is True
    assert outcome.step is OnboardingStep.READY
    assert outcome.access_level is LibraryAccess.FULL


async def test_answer_no_saves_false_and_grants_public(repos):
    service = _service(repos, MembershipStatus.MEMBER)
    await service.start(telegram_id=42)
    outcome = await service.answer_student_status(42, False)
    assert repos.users.get_by_telegram_id(42).is_isfahan_student is False
    assert outcome.access_level is LibraryAccess.PUBLIC


async def test_answered_user_is_not_asked_again(repos):
    service = _service(repos, MembershipStatus.MEMBER)
    await service.start(telegram_id=42)
    await service.answer_student_status(42, True)
    outcome = await service.start(telegram_id=42)  # second /start
    assert outcome.step is OnboardingStep.READY


async def test_status_override_is_reusable_for_admins(repos):
    service = _service(repos, MembershipStatus.MEMBER)
    await service.start(telegram_id=42)
    await service.set_student_status(42, True)  # admin override path
    assert repos.users.get_by_telegram_id(42).is_isfahan_student is True
    assert (await service.recheck(42)).access_level is LibraryAccess.FULL


async def test_recheck_after_leaving_channel_revokes_access(repos):
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    service = OnboardingService(repos.users, membership)
    await service.start(telegram_id=42)
    await service.answer_student_status(42, True)
    membership.result = MembershipResult(MembershipStatus.NOT_MEMBER)  # user left
    outcome = await service.recheck(42)
    assert outcome.step is OnboardingStep.JOIN_CHANNEL


async def test_membership_is_always_checked_live(repos):
    membership = FakeMembership(MembershipResult(MembershipStatus.MEMBER))
    service = OnboardingService(repos.users, membership)
    await service.start(telegram_id=42)
    await service.recheck(42)
    assert membership.calls == [42, 42]  # never trusted from a stored value
