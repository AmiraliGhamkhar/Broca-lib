"""Shared admin-panel infrastructure: authorization, routing, rendering, prompts.

Handlers in this package never contain business rules. This module provides the
one place where:

* **Authorization** happens — every callback *and* every free-text message is
  checked against ``ADMIN_IDS`` server-side before anything else runs, so a
  forged ``broca:adm:*`` callback from a non-admin is rejected outright.
* **Callback data** is parsed and routed to a per-action coroutine registered in
  :class:`AdminRouter`, so no two modules duplicate dispatch code.
* **Screens** are rendered: a ``Screen`` is ``(text, buttons)`` and a ``Render``
  says whether the message must be edited in place or re-sent.
* **Multi-step prompts** use one :class:`PromptManager` (a tiny in-memory state
  registry) instead of a bespoke state machine per feature. Prompt text is
  always re-filtered through :func:`broca_bot.handlers.rendering.send_text`
  before it reaches ``parse_mode`` so an admin echoing a note/description cannot
  trigger Telegram's entity parser (which would render raw HTML or fail).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from telethon import TelegramClient, events

from broca_bot import texts
from broca_bot.config import Settings
from broca_bot.handlers.moderation import is_private_event
from broca_bot.handlers.rendering import answer, send_text
from broca_bot.keyboards import admin as kbd
from broca_bot.services.admin_common import AdminAuthorizationError, AdminError
from broca_bot.utils.formatting import parse_non_negative_sqlite_int

if TYPE_CHECKING:
    from broca_bot.services.admin_audit import AdminAuditService
    from broca_bot.services.admin_categories import AdminCategoryService
    from broca_bot.services.admin_documents import AdminDocumentService
    from broca_bot.services.admin_stats import AdminStatsService
    from broca_bot.services.admin_upload import AdminUploadService
    from broca_bot.services.admin_users import AdminUserService
    from broca_bot.services.storage import DocumentStorage

logger = logging.getLogger(__name__)

# A literal segment in a route pattern; anything else is a captured argument.
_TOKEN = "*"

# These callbacks advance an existing multi-step workflow or its search context.
# Other admin callbacks start a new action and must abandon old prompts/uploads.
_CONTINUE_ACTIONS = frozenset(
    {
        "addpg",
        "upcat",
        "upskip",
        "upmat",
        "upacc",
        "upok",
        "ubanok",
        "ubanapply",
        "usearchp",
        "dsearchp",
    }
)


class FlowError(AdminError):
    """An expected workflow failure (validation, missing data) with a Persian message."""

    def __init__(self, text: str) -> None:
        super().__init__("flow")
        self.text = text


@dataclass(frozen=True)
class Screen:
    """A rendered admin screen."""

    text: str
    buttons: list[list] | None = None
    alert: str | None = None  # set => show a popup instead of editing the text


@dataclass(frozen=True)
class Render:
    """What the dispatcher should do with a callback result."""

    screen: Screen
    edit: bool = True


def render(text: str, buttons=None, *, edit: bool = True) -> Render:
    return Render(Screen(text=text, buttons=buttons), edit=edit)


def reply_screen(text: str, buttons=None) -> Render:
    """Render a *new* message instead of editing the one the button belonged to."""
    return Render(Screen(text=text, buttons=buttons), edit=False)


@dataclass
class _Prompt:
    user_id: int
    kind: str
    extra: dict = field(default_factory=dict)
    created_at: float = 0.0

    def has(self, *keys: str) -> bool:
        return all(key in self.extra for key in keys)


PROMPT_TTL_SECONDS = 30 * 60


class PromptManager:
    """One registry for every multi-step free-text prompt (per admin, expiring).

    One admin has at most one active prompt; starting another replaces it, and a
    prompt older than the TTL is dropped rather than applied to new text.
    Navigation clears prompts, but callbacks not tied to a prompt can still work
    from old keyboards after the usual authorization and validation checks.
    """

    def __init__(self, ttl_seconds: int = PROMPT_TTL_SECONDS) -> None:
        self._prompts: dict[int, _Prompt] = {}
        self._ttl = ttl_seconds

    # free-text prompts ------------------------------------------------

    def set(self, user_id: int, kind: str, **extra) -> None:
        self._prompts[user_id] = _Prompt(
            user_id=user_id, kind=kind, extra=extra, created_at=time.monotonic()
        )

    def get(self, user_id: int, kind: str) -> _Prompt | None:
        prompt = self._prompts.get(user_id)
        if prompt is None:
            return None
        if prompt.kind != kind:
            return None
        if time.monotonic() - prompt.created_at > self._ttl:
            self._prompts.pop(user_id, None)
            return None
        return prompt

    def pop(self, user_id: int) -> _Prompt | None:
        return self._prompts.pop(user_id, None)

    def current(self, user_id: int) -> _Prompt | None:
        """The active prompt for a user, if any and not yet expired."""
        prompt = self._prompts.get(user_id)
        if prompt is None:
            return None
        if time.monotonic() - prompt.created_at > self._ttl:
            self._prompts.pop(user_id, None)
            return None
        return prompt

    def clear(self, user_id: int) -> None:
        self._prompts.pop(user_id, None)


# --- routing ----------------------------------------------------------------


@dataclass(frozen=True)
class Route:
    action: str
    pattern: tuple[str, ...]  # literal segments and "*" placeholders
    handler: Callable[..., Awaitable[Render]]
    ints: tuple[bool, ...] = ()  # per-argument: must be a non-negative integer?


class AdminRouter:
    def __init__(self) -> None:
        self._routes: list[Route] = []

    def add(
        self, action: str, template: str, handler, *, ints: tuple[bool, ...] | None = None
    ) -> None:
        """Register a route.

        ``template`` uses ``*`` for a captured argument and literal text
        otherwise. ``ints`` marks which arguments must be positive integers, so
        a forged ``broca:adm:cat:abc`` is rejected before any handler runs.
        """
        parts = tuple(template.split(":")) if template else ()
        if ints is None:
            ints = tuple(False for _ in parts)
        if len(ints) != len(parts):
            raise ValueError(f"route {action!r}: {len(ints)} type flags for {len(parts)} args")
        self._routes.append(Route(action=action, pattern=parts, handler=handler, ints=tuple(ints)))

    @staticmethod
    def validate(route: Route, args: list[str]) -> bool:
        """Reject malformed arguments (e.g. a non-numeric id) before dispatch."""
        for value, must_be_int in zip(args, route.ints, strict=True):
            if must_be_int and parse_non_negative_sqlite_int(value) is None:
                return False
        return True

    def resolve(self, action: str) -> Route | None:
        for route in self._routes:
            if route.action == action:
                return route
        return None

    def parse(self, data: bytes) -> tuple[Route | None, list[str]]:
        """Return the matching route and its positional arguments."""
        try:
            decoded = data.decode("utf-8")
        except UnicodeDecodeError:
            return None, []
        segments = decoded.split(":")
        if len(segments) < 3 or segments[0] != "broca" or segments[1] != "adm":
            return None, []
        action = segments[2].strip()
        args = segments[3:]
        # ``broca:adm:<action>`` (and trailing ``:``) yield empty segments; drop
        # them so zero-argument actions resolve to an empty argument list.
        while args and args[-1] == "":
            args.pop()
        if not action:
            return None, args
        matches = [
            route
            for route in self._routes
            if route.action == action
            and len(route.pattern) == len(args)
            and self.validate(route, args)
            and all(
                placeholder == _TOKEN or placeholder == value
                for placeholder, value in zip(route.pattern, args, strict=True)
            )
        ]
        if not matches:
            return None, args

        # Prefer the most specific pattern (the most literal segments); on a tie,
        # refuse to guess rather than risk running the wrong action.
        def specificity(route: Route) -> int:
            return sum(1 for part in route.pattern if part != _TOKEN)

        matches.sort(key=specificity, reverse=True)
        if len(matches) > 1 and specificity(matches[0]) == specificity(matches[1]):
            return None, args
        return matches[0], args


# --- presenter --------------------------------------------------------------


@dataclass
class AdminPresenter:
    """The object every admin handler module receives."""

    client: TelegramClient
    settings: Settings
    services: AdminServices
    router: AdminRouter = field(default_factory=AdminRouter)
    prompts: PromptManager = field(default_factory=PromptManager)
    # prompt kind -> async handler(event, prompt) -> Render | None
    message_handlers: dict = field(default_factory=dict)
    # extra routers consulted when no prompt matches (e.g. upload file capture)
    fallbacks: list = field(default_factory=list)

    # --- authorization --------------------------------------------------

    def authorized(self, event) -> bool:
        return is_private_event(event) and self.settings.is_admin(getattr(event, "sender_id", None))

    # --- registration ---------------------------------------------------

    def add(
        self, action: str, template: str, handler, *, ints: tuple[bool, ...] | None = None
    ) -> None:
        self.router.add(action, template, handler, ints=ints)

    def on_text(self, kind: str, handler) -> None:
        """Register the handler for a free-text prompt kind."""
        self.message_handlers[kind] = handler

    def on_fallback(self, handler) -> None:
        """Register a catch-all message router (returns ``None`` when not its concern)."""
        self.fallbacks.append(handler)

    def register_callbacks(self) -> None:
        """The single ``broca:adm:*`` callback listener for the whole panel."""

        async def on_callback(event: events.CallbackQuery.Event) -> None:
            if not self.authorized(event):
                # Forged callback (or non-admin) — reject, never execute.
                await answer(event, texts.ADMIN_ONLY, alert=True)
                logger.warning("unauthorized admin callback from %s", event.sender_id)
                return
            route, args = self.router.parse(event.data or b"")
            if route is None:
                # Stale callback from an old message after a restart: recover by
                # showing the main panel instead of failing silently.
                await answer(event, texts.ADMIN_PENDING_EXPIRED, alert=True)
                await self.show_panel(event)
                return
            try:
                prompt = self.prompts.current(event.sender_id)
                search_detail = prompt is not None and (
                    (route.action == "user" and prompt.kind == "user_search_query")
                    or (
                        route.action == "doc"
                        and prompt.kind == "doc_search"
                        and len(args) > 1
                        and args[1] == "search"
                        and "query" in prompt.extra
                    )
                )
                if route.action not in _CONTINUE_ACTIONS and not search_detail:
                    await self.cancel_sessions(event.sender_id)
                result = await route.handler(event, *args)
            except AdminAuthorizationError:
                await answer(event, texts.ADMIN_ONLY, alert=True)
                return
            except AdminError as exc:
                await self.show_error(event, exc, edit=True)
                return
            except Exception:
                logger.exception("admin callback %s failed", route.action)
                await answer(event, texts.ADMIN_ERROR, alert=True)
                return
            if result is None:
                await answer(event)
                return
            await self.apply(event, result)

        self.client.add_event_handler(on_callback, events.CallbackQuery(pattern=rb"^broca:adm:"))

        async def on_user_navigation(event: events.CallbackQuery.Event) -> None:
            # Telethon dispatches to every matching handler, not just the first.
            # Leaving the panel via a library/onboarding button must discard the
            # admin's old free-text prompt and any staged upload.
            if self.authorized(event):
                await self.cancel_sessions(event.sender_id)

        self.client.add_event_handler(
            on_user_navigation, events.CallbackQuery(pattern=rb"^broca:(?!adm:)")
        )

    def register_messages(self) -> None:
        """The single incoming-message listener for the whole admin panel."""

        async def on_message(event: events.NewMessage.Event) -> None:
            if not self.authorized(event):
                return  # non-admins are simply ignored; nothing to leak
            text = (event.text or "").strip()
            if text.startswith("/") or text == texts.LIBRARY_BUTTON:
                # Command/library handlers also receive this update. A persistent
                # keyboard press must never become the answer to an admin prompt.
                await self.cancel_sessions(event.sender_id)
                return
            if getattr(event.message, "document", None) is not None:
                handler = self.message_handlers.get("file")
                if handler is not None:
                    await self._run_message(event, handler, None)
                return
            prompt = self.prompts.current(event.sender_id)
            if prompt is not None:
                handler = self.message_handlers.get(prompt.kind)
                if handler is not None:
                    # Whitespace-only input is a valid (if invalid) answer to a
                    # prompt, so it is passed through for validation.
                    await self._run_message(event, handler, prompt)
                    return
            if not text:
                return
            for fallback in self.fallbacks:
                if await self._run_message(event, fallback, prompt, quiet=True):
                    return

        self.client.add_event_handler(on_message, events.NewMessage(incoming=True))

    async def _run_message(self, event, handler, prompt, *, quiet: bool = False):
        try:
            result = await handler(event, prompt)
        except AdminAuthorizationError:
            await send_text(event, texts.ADMIN_ONLY)
            return False
        except AdminError as exc:
            await self.reply(
                event,
                Screen(
                    "⚠️ " + _error_message(self.error_text, exc), kbd.cancel_keyboard("documents")
                ),
            )
            return True
        except Exception:
            logger.exception("admin message handler failed")
            if not quiet:
                await send_text(event, texts.ADMIN_ERROR)
            return False
        if result is None:
            return None
        # Consume a completed prompt, but retain a replacement deliberately set
        # by a multi-step handler (e.g. upload title → description, or ban reason
        # → confirmation) and retain prompts when validation raises an error.
        if prompt is not None and self.prompts.current(event.sender_id) is prompt:
            self.prompts.clear(event.sender_id)
        await self.apply(event, result)
        return True

    async def apply(self, event, result: Render | Screen) -> None:
        if isinstance(result, Screen):
            result = Render(result)
        screen = result.screen
        if screen.alert is not None:
            await answer(event, screen.alert, alert=True)
            if not screen.text:
                return
        else:
            await answer(event)
        await self.show(event, screen, edit=result.edit)

    # --- rendering ------------------------------------------------------

    async def show(self, event, screen: Screen, *, edit: bool = True) -> None:
        # Shared sender: escapes for HTML *and* sets parse_mode, so an admin
        # entering "<" sees a literal character rather than a dropped tag or a
        # visible "&amp;". See handlers/rendering.py.
        # Never try to edit an incoming user message: only callback messages
        # belong to the bot. Reply directly for free-text prompt responses.
        should_edit = edit and isinstance(event, events.CallbackQuery.Event)
        await send_text(event, screen.text, buttons=screen.buttons, edit=should_edit)

    async def reply(self, event, screen: Screen) -> None:
        await self.show(event, screen, edit=False)

    def panel_screen(self) -> Screen:
        services = self.services
        text = texts.ADMIN_PANEL.format(
            version=services.version,
            channel=self.settings.channel_username,
            data_dir=self.settings.data_dir,
            timezone=self.settings.app_timezone.key,
            admin_count=len(self.settings.admin_ids),
        )
        return Screen(text=text, buttons=kbd.panel_keyboard())

    async def cancel_sessions(self, admin_id: int) -> None:
        """Clear all per-admin prompt, document-edit and upload state."""
        self.prompts.clear(admin_id)
        self.services.documents.cancel_edit(admin_id)
        if self.services.upload.get(admin_id) is not None:
            await self.services.upload.cancel(admin_id)

    async def show_panel(self, event) -> None:
        await self.cancel_sessions(event.sender_id)
        await self.apply(event, render(self.panel_screen().text, kbd.panel_keyboard()))

    # --- errors ---------------------------------------------------------

    def error_text(self, exc: Exception) -> str:
        code = getattr(exc, "code", "error")
        template = texts.ADMIN_ERROR_MESSAGES.get(code, texts.ADMIN_ERROR)
        try:
            return template.format(**texts.ADMIN_ERROR_VALUES)
        except (KeyError, IndexError):
            return template

    async def show_error(
        self, event, exc: Exception, screen: Screen | None = None, *, edit: bool = False
    ) -> None:
        message = "⚠️ " + _error_message(self.error_text, exc)
        buttons = screen.buttons if screen is not None else kbd.cancel_keyboard()
        await self.show(event, Screen(text=message, buttons=buttons), edit=edit)

    # --- free-text prompts ---------------------------------------------

    def prompt(self, event, kind: str, text: str, buttons, **extra) -> Screen:
        """Remember the active prompt for a user and return the prompt screen."""
        self.prompts.set(event.sender_id, kind, **extra)
        return Screen(text, buttons)


def _error_message(error_text, exc: Exception) -> str:
    return exc.text if isinstance(exc, FlowError) else error_text(exc)


@dataclass(frozen=True)
class AdminServices:
    """Composition bundle passed to every admin handler module."""

    version: str
    categories: AdminCategoryService
    documents: AdminDocumentService
    users: AdminUserService
    stats: AdminStatsService
    audit: AdminAuditService
    upload: AdminUploadService
    storage: DocumentStorage


__all__ = [
    "AdminPresenter",
    "AdminRouter",
    "AdminServices",
    "PromptManager",
    "Render",
    "Screen",
    "render",
]
