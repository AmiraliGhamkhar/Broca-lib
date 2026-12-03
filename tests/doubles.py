"""Lightweight test doubles for Telegram client/event (no network)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from telethon import events


class FakeClient:
    """Minimal stand-in for TelegramClient used by handler and startup tests."""

    def __init__(self) -> None:
        self.handlers: list[tuple] = []
        self.calls: list[object] = []
        self.started = asyncio.Event()
        self.disconnect_called = False
        self.start_error: Exception | None = None
        self.me = SimpleNamespace(id=111, username="broca_test_bot")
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

    async def disconnect(self) -> None:
        self.disconnect_called = True
        if self._disconnected is not None and not self._disconnected.done():
            self._disconnected.set_result(None)

    async def __call__(self, request):
        self.calls.append(request)
        return SimpleNamespace(participant=SimpleNamespace(user_id=1))


class FakeEvent:
    """Captures replies/answers instead of sending them to Telegram."""

    def __init__(self, sender_id: int = 42) -> None:
        self.sender_id = sender_id
        self.replies: list[tuple[str, object]] = []
        self.answers: list[object] = []

    async def reply(self, text: str, buttons=None) -> None:
        self.replies.append((text, buttons))

    async def answer(self, *args, **kwargs) -> None:
        self.answers.append((args, kwargs))


def find_message_handler(client: FakeClient, command: str):
    for callback, builder in client.handlers:
        if isinstance(builder, events.NewMessage) and builder.pattern and builder.pattern(command):
            return callback
    raise AssertionError(f"no NewMessage handler registered for {command!r}")


def find_callback_handler(client: FakeClient):
    for callback, builder in client.handlers:
        if isinstance(builder, events.CallbackQuery):
            return callback
    raise AssertionError("no CallbackQuery handler registered")
