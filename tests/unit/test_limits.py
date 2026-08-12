"""Unit tests for ``orchestrator.core.limits``.

Covers the input-length guard and the bounded concurrency semaphore
used to throttle in-flight research requests.
"""

from __future__ import annotations

import asyncio
import unittest

import pytest

from orchestrator.config import Settings
from orchestrator.core.errors import InputTooLargeError
from orchestrator.core.limits import (
    RequestConcurrencyLimiter,
    build_concurrency_limiter,
    enforce_input_limit,
)


class EnforceInputLimitTests(unittest.TestCase):
    def test_within_limit_is_silent(self) -> None:
        settings = Settings(max_input_chars=10)
        enforce_input_limit("hello", settings)

    def test_at_limit_is_silent(self) -> None:
        settings = Settings(max_input_chars=5)
        enforce_input_limit("hello", settings)

    def test_over_limit_raises_typed_error(self) -> None:
        settings = Settings(max_input_chars=4)
        with self.assertRaises(InputTooLargeError) as ctx:
            enforce_input_limit("hello world", settings)
        self.assertEqual(ctx.exception.limit, 4)
        self.assertEqual(ctx.exception.actual, 11)


class ConcurrencyLimiterTests(unittest.TestCase):
    def test_construction_requires_positive(self) -> None:
        with self.assertRaises(ValueError):
            RequestConcurrencyLimiter(0)

    def test_max_concurrent_requests_property(self) -> None:
        limiter = RequestConcurrencyLimiter(3)
        self.assertEqual(limiter.max_concurrent_requests, 3)

    def test_factory_uses_settings(self) -> None:
        settings = Settings(max_concurrent_requests=4)
        limiter = build_concurrency_limiter(settings)
        self.assertEqual(limiter.max_concurrent_requests, 4)


@pytest.mark.asyncio
async def test_acquire_releases_on_exit() -> None:
    limiter = RequestConcurrencyLimiter(1)

    async with limiter.acquire():
        pass

    async with limiter.acquire():
        pass


@pytest.mark.asyncio
async def test_acquire_blocks_when_full_then_releases() -> None:
    """A second caller waits until the first slot frees."""

    limiter = RequestConcurrencyLimiter(1)
    order: list[str] = []

    async def hold(name: str, delay: float) -> None:
        async with limiter.acquire():
            order.append(f"{name}:enter")
            await asyncio.sleep(delay)
            order.append(f"{name}:exit")

    task_a = asyncio.create_task(hold("a", 0.05))
    await asyncio.sleep(0.01)  # ensure a is holding the slot first
    task_b = asyncio.create_task(hold("b", 0.0))

    await asyncio.gather(task_a, task_b)

    assert order == ["a:enter", "a:exit", "b:enter", "b:exit"]


@pytest.mark.asyncio
async def test_concurrent_limit_is_respected() -> None:
    """At most ``max_concurrent_requests`` enter simultaneously."""

    max_concurrent = 2
    limiter = RequestConcurrencyLimiter(max_concurrent)
    in_flight = 0
    peak = 0

    async def work() -> None:
        nonlocal in_flight, peak
        async with limiter.acquire():
            in_flight += 1
            peak = max(peak, in_flight)
            await asyncio.sleep(0.02)
            in_flight -= 1

    await asyncio.gather(*(work() for _ in range(6)))
    assert peak <= max_concurrent


def test_enforce_input_limit_uses_settings_value() -> None:
    settings = Settings(max_input_chars=2)
    with pytest.raises(InputTooLargeError):
        enforce_input_limit("abc", settings)