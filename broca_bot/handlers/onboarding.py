"""Onboarding callbacks (membership recheck, student yes/no) + shared renderer."""

from __future__ import annotations

from telethon import TelegramClient, events
from telethon.errors import RPCError

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.handlers.moderation import guard
from broca_bot.keyboards.user import (
    join_keyboard,
    ready_keyboard,
    recheck_keyboard,
    student_question_keyboard,
)
from broca_bot.services.moderation import ModerationService
from broca_bot.services.onboarding import LibraryAccess, OnboardingOutcome, OnboardingStep


def register(
    client: TelegramClient,
    settings: Settings,
    onboarding_service,
    moderation: ModerationService,
) -> None:
    async def on_recheck(event: events.CallbackQuery.Event) -> None:
        await event.answer()
        outcome = await onboarding_service.recheck(event.sender_id)
        await send_outcome(event, outcome, settings)

    async def on_student_yes(event: events.CallbackQuery.Event) -> None:
        await event.answer()
        outcome = await onboarding_service.answer_student_status(event.sender_id, True)
        await send_outcome(event, outcome, settings)

    async def on_student_no(event: events.CallbackQuery.Event) -> None:
        await event.answer()
        outcome = await onboarding_service.answer_student_status(event.sender_id, False)
        await send_outcome(event, outcome, settings)

    # Protected callback operations: a banned user cannot re-run onboarding
    # callbacks (membership recheck / student answer) to sneak back in.
    client.add_event_handler(
        guard(on_recheck, moderation, settings, name="onboarding_recheck"),
        events.CallbackQuery(pattern=texts.MEMBERSHIP_CALLBACK_DATA),
    )
    client.add_event_handler(
        guard(on_student_yes, moderation, settings, name="onboarding_student_yes"),
        events.CallbackQuery(pattern=texts.STUDENT_YES_CALLBACK_DATA),
    )
    client.add_event_handler(
        guard(on_student_no, moderation, settings, name="onboarding_student_no"),
        events.CallbackQuery(pattern=texts.STUDENT_NO_CALLBACK_DATA),
    )


async def send_outcome(event, outcome: OnboardingOutcome, settings: Settings) -> None:
    """Render an onboarding outcome; edit the message for callbacks, else reply."""
    text, buttons = _render(outcome, settings)
    if isinstance(event, events.CallbackQuery.Event):
        try:
            await event.edit(text, buttons=buttons)
            return
        except RPCError:
            pass  # e.g. message not modified / too old; fall back to a new reply
    await event.reply(text, buttons=buttons)


def _render(outcome: OnboardingOutcome, settings: Settings):
    step = outcome.step
    if step is OnboardingStep.BANNED:
        text = texts.BANNED
        if outcome.user.ban_reason:
            text += texts.BANNED_REASON.format(reason=outcome.user.ban_reason)
        return text, None
    if step is OnboardingStep.JOIN_CHANNEL:
        return (
            texts.JOIN_SCREEN.format(channel_url=settings.channel_url),
            join_keyboard(settings.channel_url),
        )
    if step is OnboardingStep.MEMBERSHIP_UNVERIFIABLE:
        text = texts.MEMBERSHIP_UNVERIFIABLE.format(channel_url=settings.channel_url)
        if outcome.membership is not None and outcome.membership.retry_after:
            text += texts.MEMBERSHIP_RETRY_HINT.format(seconds=outcome.membership.retry_after)
        return text, recheck_keyboard()
    if step is OnboardingStep.ASK_STUDENT_STATUS:
        return texts.STUDENT_QUESTION, student_question_keyboard()
    # READY
    text = (
        texts.READY_FULL if outcome.access_level is LibraryAccess.FULL else texts.READY_PUBLIC
    )
    return text, ready_keyboard()
