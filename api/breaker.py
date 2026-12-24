"""Stops waiting for a service that is down, so that its failure costs one payment and not all."""

import asyncio
from collections.abc import Callable
from concurrent.futures import Executor

from redis.exceptions import RedisError


class Breaker:
    """Opens after some failures in a row. Somebody else must find out when to close it."""

    def __init__(self, failures: int) -> None:
        self._limit, self._failures = failures, 0

    @property
    def is_open(self) -> bool:
        return self._failures >= self._limit

    def worked(self) -> None:
        self._failures = 0

    def failed(self) -> None:
        self._failures += 1

    def trip(self) -> None:
        self._failures = max(self._failures, self._limit)


class NoAnswerError(Exception):
    """The service is down or too slow."""


class Guard:
    """Calls Valkey in a thread, and never waits longer than allowed.

    The socket has its own limit, which is the 20 ms of a slow Valkey. It does not cover the search
    for the address, which can hang when a container is gone. So the caller also stops waiting by
    its own clock. That limit is longer, or a busy moment in this program would look like a slow
    Valkey, and everybody would get a weaker decision for it.
    """

    def __init__(self, breaker: Breaker, threads: Executor) -> None:
        self.breaker, self._threads = breaker, threads

    async def call[T](self, seconds: float, work: Callable[[], T]) -> T:
        if self.breaker.is_open or seconds <= 0:
            raise NoAnswerError
        loop = asyncio.get_running_loop()
        try:
            result = await asyncio.wait_for(loop.run_in_executor(self._threads, work), seconds)
        except (RedisError, TimeoutError, OSError) as problem:
            self.breaker.failed()
            raise NoAnswerError from problem
        self.breaker.worked()
        return result
