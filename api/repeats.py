"""Finds the answer to a payment that was decided before Valkey was wiped (API-2)."""

import asyncio
import logging
from typing import Protocol

from psycopg import AsyncConnection
from psycopg import Error as PostgresError
from psycopg.conninfo import make_conninfo
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from api.breaker import Breaker, NoAnswerError
from engine.decisions.policy import Action
from engine.live_state import Stored

FIND = "SELECT content_hash, action FROM idempotency_keys WHERE payment_id = %s"


class Repeats(Protocol):
    async def find(self, payment_id: str, seconds: float) -> Stored | None:
        """Return the old answer, or None. Raises NoAnswerError if nobody could look."""

    async def open(self) -> None: ...

    async def close(self) -> None: ...


def connection_text(host: str, user: str, password: str, database: str, port: int = 5432) -> str:
    return make_conninfo(
        host=host,
        port=port,
        user=user,
        password=password,
        dbname=database,
        connect_timeout=3,
        require_auth="scram-sha-256",
        options="-c statement_timeout=3000",  # SEC-20
        application_name="tripwire-api",
    )


async def _ready(connection: AsyncConnection) -> None:
    await connection.set_autocommit(True)


class PostgresRepeats:
    """Reads one small table by its key. The API can neither write it nor read another one."""

    def __init__(self, connection: str, breaker: Breaker, retry_seconds: float) -> None:
        # The driver logs each failed connection with its address. The breaker says it once.
        logging.getLogger("psycopg").setLevel(logging.CRITICAL)
        self._pool = AsyncConnectionPool(
            connection, min_size=2, max_size=8, open=False, configure=_ready, timeout=1
        )
        self.breaker, self._retry, self._next_try = breaker, retry_seconds, 0.0
        self._reading: set[asyncio.Task[tuple[str, Action] | None]] = set()

    async def open(self) -> None:
        await self._pool.open(wait=False)

    async def close(self) -> None:
        await self._pool.close(timeout=2)

    async def find(self, payment_id: str, seconds: float) -> Stored | None:
        now = asyncio.get_running_loop().time()
        if self.breaker.is_open:
            if now < self._next_try:
                raise NoAnswerError
            self._next_try = now + self._retry  # one payment tries again for all
        # Not wait_for: that waits until a cancelled query has ended, which takes seconds if the
        # server hangs. The query is left alone, and ends or fails by itself.
        reading = asyncio.create_task(self._read(payment_id))
        self._reading.add(reading)
        reading.add_done_callback(self._ended)
        await asyncio.wait({reading}, timeout=seconds)
        try:
            if not reading.done():
                reading.cancel()
                raise TimeoutError
            row = reading.result()
        except (PostgresError, PoolTimeout, TimeoutError, OSError) as problem:
            self.breaker.failed()
            raise NoAnswerError from problem
        self.breaker.worked()
        return Stored(*row) if row else None

    def _ended(self, reading: asyncio.Task[tuple[str, Action] | None]) -> None:
        self._reading.discard(reading)
        if not reading.cancelled():
            reading.exception()  # looked at, in case nobody waited for it

    async def _read(self, payment_id: str) -> tuple[str, Action] | None:
        async with self._pool.connection() as connection:
            return await (await connection.execute(FIND, (payment_id,))).fetchone()
