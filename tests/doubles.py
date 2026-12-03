"""Lightweight test doubles for Telegram client/event/membership (no network)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from telethon import events
from telethon.tl.types import PeerUser

from broca_bot.services.membership import MembershipResult


def button_data(button: object) -> bytes | None:
    """Read callback payloads from both old and new Telethon button layouts."""
    payload = getattr(button, "type", button)
    data = getattr(payload, "data", None)
    return data if isinstance(data, bytes) else None


def require_button_data(button: object) -> bytes:
    data = button_data(button)
    assert data is not None, f"expected callback button, got {button!r}"
    return data


def button_url(button: object) -> str | None:
    payload = getattr(button, "type", button)
    url = getattr(payload, "url", None)
    return url if isinstance(url, str) else None


class FakeClient:
    """Minimal stand-in for TelegramClient used by handler and startup tests."""

    def __init__(self) -> None:
        self.handlers: list[tuple] = []
        self.calls: list[object] = []
        self.started = asyncio.Event()
        self.receive_updates = False
        self.disconnect_called = False
        self.start_error: Exception | None = None
        self.me = SimpleNamespace(id=123456789, username="broca_test_bot", bot=True)
        self.sent_files: list[dict] = []
        self.send_file_error: Exception | None = None
        self.download_content: bytes = b"%PDF-1.4 test content\n"
        self.download_error: Exception | None = None
        self.downloads: list[dict] = []
        self._disconnected: asyncio.Future | None = None

    @property
    def disconnected(self) -> asyncio.Future:
        if self._disconnected is None:
            self._disconnected = asyncio.get_running_loop().create_future()
        return self._disconnected

    def add_event_handler(self, callback, event=None) -> None:
        self.handlers.append((callback, event))

    async def start(self, bot_token: str | None = None):
        if self.start_error is not None:
            raise self.start_error
        self.started.set()
        return self

    async def get_me(self):
        return self.me

    async def set_receive_updates(self, enabled: bool) -> None:
        self.receive_updates = enabled

    async def disconnect(self) -> None:
        self.disconnect_called = True
        if self._disconnected is not None and not self._disconnected.done():
            self._disconnected.set_result(None)

    async def __call__(self, request):
        self.calls.append(request)
        return SimpleNamespace(participant=SimpleNamespace(user_id=1))

    async def send_file(self, entity, file, *, caption=None, force_document=False, attributes=None):
        if self.send_file_error is not None:
            raise self.send_file_error
        self.sent_files.append(
            {
                "entity": entity,
                "file": file,
                "caption": caption,
                "force_document": force_document,
                "attributes": attributes,
            }
        )
        return SimpleNamespace(id=len(self.sent_files))

    async def download_media(self, message, file=None, **kwargs):
        self.downloads.append({"message": message, "file": file})
        if self.download_error is not None:
            raise self.download_error
        if file is not None:
            path = Path(file)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(self.download_content)
            return str(path)
        return self.download_content


class FakeEvent:
    """Captures replies/answers instead of sending them to Telegram."""

    def __init__(
        self,
        sender_id: int = 42,
        *,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
        text: str = "",
        message: object | None = None,
    ) -> None:
        self.sender_id = sender_id
        self.is_private = True
        self.sender = SimpleNamespace(username=username, first_name=first_name, last_name=last_name)
        self.text = text
        self.message = message if message is not None else SimpleNamespace(document=None, file=None)
        self.replies: list[tuple[str, Any]] = []
        self.parse_modes: list[object] = []
        self.answers: list[object] = []
        self.edits: list[tuple[str, Any]] = []

    async def reply(self, text: str, buttons=None, parse_mode=None) -> None:
        self.replies.append((text, buttons))
        self.parse_modes.append(parse_mode)

    async def answer(self, *args, **kwargs) -> None:
        self.answers.append((args, kwargs))

    async def edit(self, text: str, buttons=None, parse_mode=None) -> None:
        self.edits.append((text, buttons))
        self.parse_modes.append(parse_mode)


class FakeCallbackEvent(events.CallbackQuery.Event):
    """A real ``CallbackQuery.Event`` so ``isinstance`` edit-paths are exercised.

    Only the attributes handlers touch are populated; network methods are
    replaced with in-memory capture. ``edit_error`` forces the reply fallback.
    """

    def __init__(self, sender_id: int = 42, data: bytes = b"", chat_id: int | None = None) -> None:
        query = SimpleNamespace(user_id=sender_id, data=data)
        super().__init__(query, PeerUser(sender_id if chat_id is None else chat_id), 1)
        self.replies: list[tuple[str, Any]] = []
        self.answers: list[tuple] = []
        self.edits: list[tuple[str, Any]] = []
        self.parse_modes: list[object] = []
        self.edit_error: Exception | None = None

    async def reply(self, text: str, buttons=None, parse_mode=None, **kwargs) -> None:
        self.replies.append((text, buttons))
        self.parse_modes.append(parse_mode)

    async def answer(self, *args, **kwargs) -> None:
        self.answers.append((args, kwargs))

    async def edit(self, text: str, buttons=None, parse_mode=None) -> None:
        if self.edit_error is not None:
            raise self.edit_error
        self.edits.append((text, buttons))
        self.parse_modes.append(parse_mode)


class FakeMembership:
    """Controllable membership gateway returning a fixed result."""

    def __init__(self, result: MembershipResult) -> None:
        self.result = result
        self.calls: list[int] = []

    async def check(self, user_id: int) -> MembershipResult:
        self.calls.append(user_id)
        return self.result


def make_file_message(name: str, mime_type: str | None, size: int) -> SimpleNamespace:
    """A NewMessage-like ``message`` carrying a document (for upload tests)."""
    return SimpleNamespace(
        document=SimpleNamespace(),
        file=SimpleNamespace(name=name, mime_type=mime_type, size=size),
    )


def find_admin_router(client: FakeClient):
    """The incoming NewMessage handler with no command pattern (admin router)."""
    for callback, builder in client.handlers:
        if isinstance(builder, events.NewMessage) and builder.pattern is None:
            return callback
    raise AssertionError("no admin message router registered")


def find_message_handler(client: FakeClient, command: str):
    for callback, builder in client.handlers:
        if isinstance(builder, events.NewMessage) and builder.pattern and builder.pattern(command):
            return callback
    raise AssertionError(f"no NewMessage handler registered for {command!r}")


def find_callback_handler(client: FakeClient, data: bytes):
    for callback, builder in client.handlers:
        if isinstance(builder, events.CallbackQuery) and builder.match and builder.match(data):
            return callback
    raise AssertionError(f"no CallbackQuery handler registered for {data!r}")
