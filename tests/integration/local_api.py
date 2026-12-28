"""The whole API inside a test, with the real services behind lines that the test can cut."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx

from api.app import DECIDE, create_app
from api.breaker import Breaker
from api.build import load_engine, valkey_client
from api.kafka_log import DecisionLog
from api.repeats import PostgresRepeats, connection_text
from api.service import DecisionService
from api.settings import LiveConfig
from api.spool import Spool
from engine.live_state import LiveState
from tests.api.world import REGISTRY, TOKEN, FakeLog, FakeRepeats, caller
from tests.integration.logins import password


@dataclass
class LocalApi:
    service: DecisionService
    http: httpx.AsyncClient
    state: LiveState
    log: FakeLog

    async def pay(self, body: dict[str, Any]) -> httpx.Response:
        return await self.http.post(DECIDE, json=body)


@asynccontextmanager
async def local_api(
    folder: Path,
    space: str,
    limits: LiveConfig,
    *,
    valkey_port: int,
    postgres_port: int | None = None,
    clock: Literal["server", "pipeline"] = "server",
    log: DecisionLog | None = None,
) -> AsyncIterator[LocalApi]:
    """Without a port for Postgres nobody looks for old answers there. Kafka is a double."""
    client = valkey_client(
        "127.0.0.1",
        "api",
        password("valkey", "api"),
        limits.deadlines.valkey_ms,
        limits.load.threads,
        valkey_port,
    )
    state = LiveState(client, REGISTRY, space=space, clock=clock)
    state.mark_whole(0)
    caught = FakeLog()
    text = connection_text(
        "127.0.0.1", "api", password("postgres", "api"), "tripwire", postgres_port or 1
    )
    service = DecisionService(
        load_engine(limits, REGISTRY),
        REGISTRY,
        state,
        PostgresRepeats(text, Breaker(3), 0.25) if postgres_port else FakeRepeats(),
        log or caught,
        Spool(folder / "spool", 10_000_000),
        limits,
        pipeline=clock == "pipeline",
    )
    pipeline = clock == "pipeline"
    app = create_app(service, TOKEN, limits, decisions=True, pipeline=pipeline)
    await service.start()
    async with caller(app) as http:
        try:
            yield LocalApi(service, http, state, caught)
        finally:
            await service.stop()
            client.close()
