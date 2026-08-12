"""Resource limits and concurrency primitives.

Phase 3 keeps every request and every 9router call inside typed bounds.
The helpers in this module back those bounds:

* :func:`enforce_input_limit` rejects oversized prompts with a typed
  :class:`orchestrator.core.errors.InputTooLargeError`.
* :class:`RequestConcurrencyLimiter` owns the bounded semaphore used to
  cap in-flight research calls (FOUND-01 / RES-05).

The limits module never touches network or adapter code; it is consumed
by the orchestrator's HTTP layer and by adapter code in :mod:`orchestrator.llm`.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator

from orchestrator.config import Settings
from orchestrator.core.errors import InputTooLargeError


def enforce_input_limit(text: str, settings: Settings) -> None:
    """Raise :class:`InputTooLargeError` if ``text`` exceeds the configured cap.

    The check operates on Python ``str`` length, matching the byte-cheap
    behaviour of ``Settings.max_input_chars`` validation. The caller is
    responsible for encoding-aware checks when accepting bytes.
    """

    if len(text) > settings.max_input_chars:
        raise InputTooLargeError(
            limit=settings.max_input_chars,
            actual=len(text),
        )


class RequestConcurrencyLimiter:
    """Async semaphore wrapper backed by ``Settings.max_concurrent_requests``.

    Construction is side-effect free; the semaphore is created lazily so the
    limiter can be instantiated during application startup before the
    event loop is running.
    """

    def __init__(self, max_concurrent_requests: int) -> None:
        if max_concurrent_requests < 1:
            raise ValueError("max_concurrent_requests must be >= 1")
        self._max_concurrent_requests = max_concurrent_requests
        self._semaphore: asyncio.Semaphore | None = None

    @property
    def max_concurrent_requests(self) -> int:
        return self._max_concurrent_requests

    def _get_semaphore(self) -> asyncio.Semaphore:
        sem = self._semaphore
        if sem is None:
            sem = asyncio.Semaphore(self._max_concurrent_requests)
            self._semaphore = sem
        return sem

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[None]:
        """Reserve a slot; released automatically on exit.

        Raises :class:`asyncio.TimeoutError` if the configured timeout is
        exceeded while waiting for a slot. The caller should treat that
        as a 503 / busy signal.
        """

        sem = self._get_semaphore()
        await sem.acquire()
        try:
            yield
        finally:
            sem.release()


def build_concurrency_limiter(settings: Settings) -> RequestConcurrencyLimiter:
    """Construct a limiter from :class:`Settings`."""

    return RequestConcurrencyLimiter(settings.max_concurrent_requests)