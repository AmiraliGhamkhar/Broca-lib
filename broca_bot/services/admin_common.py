"""Shared admin-panel plumbing: error codes, navigation constants, base service.

Every admin service in this package follows the same rules:

* **Server-side authorization.** :class:`AdminService` refuses to run any
  action, including reads, for a Telegram ID that ``Settings.is_admin`` does not
  accept. Hidden buttons are never the security boundary.
* **Repositories/services only.** Services orchestrate the existing
  repositories; no SQL and no permission logic is duplicated in handlers.
* **Auditable.** Mutations attempt a best-effort ``admin_actions`` write with a
  stable action name. Audit failures are logged but do not roll back the change.
* **Framework-free.** No Telegram imports: services are unit-testable without a
  network, and handlers stay thin.
"""

from __future__ import annotations

import asyncio
import logging

from broca_bot.config import Settings
from broca_bot.repositories import Repositories
from broca_bot.utils.formatting import human_size as human_size

_logger = logging.getLogger(__name__)


class AdminError(Exception):
    """A rejected admin operation; ``code`` maps to a Persian user message."""

    def __init__(self, code: str = "error") -> None:
        super().__init__(code)
        self.code = code


class AdminAuthorizationError(AdminError):
    """The caller is not an authorized administrator (server-side check)."""

    def __init__(self) -> None:
        super().__init__("not_authorized")


def require_admin(settings: Settings | None, telegram_id: int | None) -> None:
    """Raise :class:`AdminAuthorizationError` unless *telegram_id* is an admin.

    Used by the handler layer for early rejection and by the services for the
    authoritative check, so neither a forged callback nor a stray message can
    slip through.
    """
    # Fail closed: an unbound service (``settings is None``) authorizes nobody.
    if settings is None or not settings.is_admin(telegram_id):
        raise AdminAuthorizationError()


class AdminService:
    """Base class wiring settings + repositories and centralizing the auth check."""

    def __init__(self, repos: Repositories, settings: Settings | None) -> None:
        self._repos = repos
        self._settings = settings  # may be ``None`` until bind_settings() (tests)

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            raise AdminAuthorizationError()
        return self._settings

    @property
    def repos(self) -> Repositories:
        return self._repos

    def _authorize(self, admin_id: int | None) -> int:
        require_admin(self._settings, admin_id)
        assert admin_id is not None
        return admin_id

    async def _audit(
        self,
        admin_id: int,
        action: str,
        *,
        target_id: int | None = None,
        details: str | None = None,
    ) -> None:
        """Best-effort append to the admin audit log (mirrored to app logs)."""
        try:
            await asyncio.to_thread(
                self._repos.admin_actions.record,
                admin_id,
                action,
                target_id=target_id,
                details=details,
            )
        except Exception:  # the action itself already succeeded; never fail it here
            _logger.exception("failed to record admin action %s", action)


def short(text: str | None, limit: int = 40) -> str:
    """Truncate an admin-entered label for a button."""
    if not text:
        return "—"
    return text if len(text) <= limit else text[: limit - 1] + "…"


def strip_mentions(text: str) -> str:
    """Remove ``@username`` tokens so stored descriptions never mention users.

    Telegram rejects messages that mention people who cannot be resolved (e.g. a
    note about a user who never started the bot), so free text is stripped of
    ``@`` mentions before it is echoed back to a chat.
    """
    out: list[str] = []
    for token in text.split(" "):
        out.append("" if token.startswith("@") else token)
    return " ".join(out).strip()
