"""Admin user handlers: search, profile, student override, bans, admin notes.

The UI confirms bans and unbans; the service attempts best-effort audit writes.
Student status remains **self-declared**, never presented as verification.
"""

from __future__ import annotations

from broca_bot import texts
from broca_bot.handlers.admin_core import AdminPresenter, FlowError, render
from broca_bot.keyboards import admin as kbd
from broca_bot.services.admin_users import UserFilter

SEARCH = "user_search"
SEARCH_QUERY = "user_search_query"
BAN_REASON = "user_ban_reason"
NOTE = "user_note"
BAN_PENDING = "user_ban_pending"

FILTERS = {
    "recent": UserFilter.RECENT,
    "banned": UserFilter.BANNED,
    "students": UserFilter.STUDENTS,
}


def register(presenter: AdminPresenter) -> None:
    service = presenter.services.users

    # --- screens ------------------------------------------------------------

    async def show_list(event, filter_value: str = "recent", page_arg: str = "0"):
        user_filter = FILTERS.get(filter_value, UserFilter.RECENT)
        result = await service.list_users(event.sender_id, int(page_arg), filter=user_filter)
        if result.total == 0:
            return render(texts.USER_PAGE_EMPTY, kbd.users_menu_keyboard())
        text = texts.USER_PAGE_HEADER.format(
            filter=texts.USER_FILTER_LABELS[user_filter.value],
            page=result.page + 1,
            total_pages=result.total_pages,
            total=result.total,
        )
        return render(
            text,
            kbd.user_list_keyboard(
                result.users, result.page, result.total_pages, user_filter.value
            ),
        )

    async def start_search(event, *_args):
        screen = presenter.prompt(
            event, SEARCH, texts.USER_SEARCH_PROMPT, kbd.cancel_keyboard("users")
        )
        return render(screen.text, screen.buttons)

    async def on_search(event, prompt_record):
        query = (event.text or "").strip()
        result = await service.search(event.sender_id, query)
        if result.kind.value == "not_found":
            return render(texts.USER_NOT_FOUND, kbd.users_menu_keyboard())
        if result.kind.value == "invalid":
            return render(
                "⚠️ " + texts.ADMIN_ERROR_MESSAGES["invalid_query"],
                kbd.users_menu_keyboard(),
            )
        if result.page is not None:
            # Several matches: render a paginated list, newest first. The query
            # is remembered under a *separate* prompt kind so "next page" and
            # "open a profile" keep working without re-typing it.
            presenter.prompts.set(event.sender_id, SEARCH_QUERY, query=query)
            page = result.page
            text = texts.USER_SEARCH_RESULTS.format(
                query=query,
                page=page.page + 1,
                total_pages=page.total_pages,
                total=page.total,
            )
            return render(text, kbd.search_results_keyboard(page, query))
        if result.user is None:
            return render(texts.USER_NOT_FOUND, kbd.users_menu_keyboard())
        return await show_detail(event, str(result.user.telegram_id), "recent", "0")

    async def show_search_page(event, page_arg: str):
        """Pager for a multi-match search; the query rides in the prompt store."""
        prompt_record = presenter.prompts.current(event.sender_id)
        if prompt_record is None or prompt_record.kind != SEARCH_QUERY:
            return render(texts.ADMIN_PENDING_EXPIRED, kbd.users_menu_keyboard())
        query = prompt_record.extra["query"]
        page = await service.search_page(event.sender_id, query, int(page_arg))
        text = texts.USER_SEARCH_RESULTS.format(
            query=query, page=page.page + 1, total_pages=page.total_pages, total=page.total
        )
        return render(text, kbd.search_results_keyboard(page, query))

    async def show_detail(
        event, telegram_id: str, filter_value: str = "recent", page_arg: str = "0"
    ):
        profile = await service.profile(event.sender_id, int(telegram_id))
        user = profile.user
        filter_value = filter_value if filter_value in FILTERS else "recent"
        # Keep a multi-match search context alive so "back to results" works;
        # any other active prompt is stale once a profile is opened.
        context = presenter.prompts.current(event.sender_id)
        if context is None or context.kind != SEARCH_QUERY:
            presenter.prompts.clear(event.sender_id)
        note = f"«{profile.note.note}»" if profile.note else texts.USER_NEVER
        text = texts.USER_DETAIL.format(
            telegram_id=user.telegram_id,
            username=f"@{user.username}" if user.username else texts.USER_NEVER,
            name=" ".join(filter(None, [user.first_name, user.last_name])) or texts.USER_NEVER,
            student=_student_label(user.is_isfahan_student),
            banned=(
                texts.USER_BANNED_YES.format(
                    reason=(
                        texts.USER_BAN_REASON_LINE.format(reason=user.ban_reason)
                        if user.ban_reason
                        else ""
                    )
                    + (
                        texts.USER_BANNED_SINCE.format(date=user.banned_at[:10])
                        if user.banned_at
                        else ""
                    )
                )
                if user.is_banned
                else texts.USER_BANNED_NO
            ),
            created_at=_date(user.created_at),
            last_seen=_date(user.last_seen_at, never=True),
            downloads=profile.download_count,
            note=note,
        )
        return render(
            text,
            kbd.user_detail_keyboard(user, filter_value, int(page_arg)),
        )

    # --- student override ---------------------------------------------------

    async def start_override(event, telegram_id: str):
        profile = await service.profile(event.sender_id, int(telegram_id))
        return render(
            texts.USER_OVERRIDE_PROMPT.format(name=_display_name(profile.user)),
            kbd.user_student_keyboard(int(telegram_id)),
        )

    async def apply_override(event, telegram_id: str, value: str):
        if value not in {"1", "0", "x"}:
            raise FlowError(texts.ADMIN_PENDING_EXPIRED)
        is_student = {"1": True, "0": False}.get(value)
        user = await service.set_student_status(event.sender_id, int(telegram_id), is_student)
        detail = await show_detail(event, telegram_id)
        message = texts.USER_OVERRIDE_SAVED.format(name=_display_name(user))
        # The profile screen already reflects the new status; prefix the result.
        return render(f"{message}\n\n{detail.screen.text}", detail.screen.buttons)

    # --- bans ---------------------------------------------------------------

    async def start_ban(event, telegram_id: str):
        profile = await service.profile(event.sender_id, int(telegram_id))
        if profile.user.is_banned:
            return render(
                texts.USER_UNBAN_CONFIRM.format(name=_display_name(profile.user)),
                kbd.user_confirm_keyboard(
                    f"broca:adm:uunbanok:{telegram_id}",
                    f"broca:adm:user:{telegram_id}:recent:0",
                    texts.USER_UNBAN_BUTTON,
                ),
            )
        screen = presenter.prompt(
            event,
            BAN_REASON,
            texts.USER_BAN_PROMPT.format(name=_display_name(profile.user)),
            kbd.ban_no_reason_keyboard(int(telegram_id)),
            telegram_id=telegram_id,
        )
        return render(screen.text, screen.buttons)

    async def on_ban_reason(event, prompt_record):
        telegram_id = int(prompt_record.extra["telegram_id"])
        reason = " ".join((event.text or "").split())
        profile = await service.profile(event.sender_id, telegram_id)
        presenter.prompts.set(event.sender_id, BAN_PENDING, telegram_id=telegram_id, reason=reason)
        return render(
            texts.USER_BAN_CONFIRM.format(name=_display_name(profile.user)),
            kbd.user_confirm_keyboard(
                f"broca:adm:ubanapply:{telegram_id}",
                f"broca:adm:user:{telegram_id}:recent:0",
                texts.USER_BAN_BUTTON,
            ),
        )

    async def confirm_ban_no_reason(event, telegram_id: str, *_extra: str):
        """'بدون دلیل': confirm the ban without a reason."""
        pending = presenter.prompts.get(event.sender_id, BAN_REASON)
        if pending is None or str(pending.extra.get("telegram_id")) != telegram_id:
            return render(texts.ADMIN_PENDING_EXPIRED, kbd.users_menu_keyboard())
        profile = await service.profile(event.sender_id, int(telegram_id))
        presenter.prompts.set(event.sender_id, BAN_PENDING, telegram_id=telegram_id, reason="")
        return render(
            texts.USER_BAN_CONFIRM.format(name=_display_name(profile.user)),
            kbd.user_confirm_keyboard(
                f"broca:adm:ubanapply:{telegram_id}",
                f"broca:adm:user:{telegram_id}:recent:0",
                texts.USER_BAN_BUTTON,
            ),
        )

    async def apply_ban(event, telegram_id: str):
        prompt_record = presenter.prompts.current(event.sender_id)
        if (
            prompt_record is None
            or prompt_record.kind != BAN_PENDING
            or str(prompt_record.extra.get("telegram_id")) != telegram_id
        ):
            return render(texts.ADMIN_PENDING_EXPIRED, kbd.users_menu_keyboard())
        reason = prompt_record.extra.get("reason") or None
        user = await service.ban(event.sender_id, int(telegram_id), reason)
        presenter.prompts.clear(event.sender_id)
        detail = await show_detail(event, telegram_id)
        return render(texts.USER_BAN_DONE.format(name=_display_name(user)), detail.screen.buttons)

    async def start_unban(event, telegram_id: str):
        profile = await service.profile(event.sender_id, int(telegram_id))
        return render(
            texts.USER_UNBAN_CONFIRM.format(name=_display_name(profile.user)),
            kbd.user_confirm_keyboard(
                f"broca:adm:uunbanok:{telegram_id}",
                f"broca:adm:user:{telegram_id}:recent:0",
                texts.USER_UNBAN_BUTTON,
            ),
        )

    async def apply_unban(event, telegram_id: str):
        user = await service.unban(event.sender_id, int(telegram_id))
        detail = await show_detail(event, telegram_id)
        return render(texts.USER_UNBAN_DONE.format(name=_display_name(user)), detail.screen.buttons)

    # --- notes --------------------------------------------------------------

    async def start_note(event, telegram_id: str):
        profile = await service.profile(event.sender_id, int(telegram_id))
        screen = presenter.prompt(
            event,
            NOTE,
            texts.USER_NOTE_PROMPT.format(name=_display_name(profile.user)),
            kbd.cancel_keyboard(f"user:{telegram_id}:recent:0"),
            telegram_id=telegram_id,
        )
        return render(screen.text, screen.buttons)

    async def on_note(event, prompt_record):
        telegram_id = int(prompt_record.extra["telegram_id"])
        note = (event.text or "").strip()
        if note == "-":
            await service.set_note(event.sender_id, telegram_id, "")
            detail = await show_detail(event, str(telegram_id))
            return render(texts.USER_NOTE_CLEARED, detail.screen.buttons)
        await service.set_note(event.sender_id, telegram_id, note)
        detail = await show_detail(event, str(telegram_id))
        return render(texts.USER_NOTE_SAVED, detail.screen.buttons)

    # --- wiring -------------------------------------------------------------

    presenter.add("ulist", "*:*", show_list, ints=(False, True))
    presenter.add("usearch", "", start_search)
    presenter.add("user", "*", show_detail, ints=(True,))
    presenter.add("user", "*:*", show_detail, ints=(True, False))
    presenter.add("user", "*:*:*", show_detail, ints=(True, False, True))
    presenter.add("ustud", "*", start_override, ints=(True,))
    presenter.add("ustudok", "*:*", apply_override, ints=(True, False))
    presenter.add("uban", "*", start_ban, ints=(True,))
    presenter.add("ubanok", "*", confirm_ban_no_reason, ints=(True,))
    presenter.add("ubanok", "*:*", confirm_ban_no_reason, ints=(True, False))
    presenter.add("ubanapply", "*", apply_ban, ints=(True,))
    presenter.add("uunban", "*", start_unban, ints=(True,))
    presenter.add("uunbanok", "*", apply_unban, ints=(True,))
    presenter.add("unote", "*", start_note, ints=(True,))
    presenter.add("usearchp", "*", show_search_page, ints=(True,))

    presenter.on_text(SEARCH, on_search)
    presenter.on_text(BAN_REASON, on_ban_reason)
    presenter.on_text(NOTE, on_note)


def _display_name(user) -> str:
    if user.username:
        return f"@{user.username}"
    name = " ".join(filter(None, [user.first_name, user.last_name]))
    return name or str(user.telegram_id)


def _student_label(value: bool | None) -> str:
    if value is None:
        return texts.USER_STUDENT_UNKNOWN
    return texts.USER_STUDENT_YES if value else texts.USER_STUDENT_NO


def _date(iso: str | None, *, never: bool = False) -> str:
    if not iso:
        return texts.USER_NEVER
    return iso[:10]
