"""The API with doubles for Valkey, Kafka and Postgres. tests/integration has the real ones."""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from redis.exceptions import ConnectionError

from api.app import DECIDE, create_app
from api.breaker import NoAnswerError
from api.build import load_engine
from api.service import DecisionService
from api.settings import LiveConfig, load_live_config
from api.spool import Spool, read_lines
from engine.events import DecisionEvent
from engine.features.measures import Observation
from engine.features.memory import MemoryStore
from engine.features.payment import Payment
from engine.features.registry import load_registry
from engine.live_state import Held, LiveState, Peek, Stored
from engine.serving import LIVE
from tests.engine.payments import payment

TOKEN = "b7" * 20 + "0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
REGISTRY = load_registry()
CONFIG = load_live_config()


def body(number: int, amount: int = 10_000, **changes: Any) -> dict[str, Any]:
    """Return a request, with the same short names as tests.engine.payments.payment."""
    more = {
        name: changes.pop(name)
        for name in list(changes)
        if name in ("card_reported_stolen", "card_limit_paise", "client_time_ms", "extra")
    }
    paid = payment(number, amount, **changes)._asdict()
    return paid | {"city_tier": 1, "age_band": "26-35"} | more


class Windows:
    """The windows of FakeState. They run on a real MemoryStore and the server's clock."""

    def __init__(self, state: "FakeState") -> None:
        self._state, self.store = state, MemoryStore(REGISTRY)
        self.declined: list[str] = []
        self.observed: list[str] = []

    def observe(self, paid: Payment, at_ms: int | None = None) -> Observation:
        if self._state.down or self._state.silent:
            return self.store.measures.unanswered(paid, time.time_ns() // 1_000_000)
        found = self.store.observe(paid, self._state.now(at_ms))
        if not found.repeated:
            self.observed.append(paid.payment_id)
        return found

    def decline(self, paid: Payment, at_ms: int | None = None) -> None:
        self._state.check()
        self.store.decline(paid, self._state.now(at_ms))
        self.declined.append(paid.payment_id)


class FakeState(LiveState):
    """Valkey in plain Python. `down` refuses, `slow` waits, `silent` fails only for the windows."""

    def __init__(self) -> None:
        self.down = self.silent = False
        self.slow = 0.0
        self.whole = True
        self.answers: dict[str, Stored] = {}
        self.slots: dict[int, int] = {}
        self.held: dict[bytes, tuple[int, Payment]] = {}
        self.windows = Windows(self)  # type: ignore[assignment]
        self._latest = 0

    def now(self, at_ms: int | None) -> int:
        self._latest = max(self._latest, at_ms or time.time_ns() // 1_000_000)
        return self._latest

    def check(self) -> None:
        if self.slow:
            time.sleep(self.slow)
        if self.down:
            raise ConnectionError("down")

    def ping(self) -> bool:
        self.check()
        return True

    def is_whole(self) -> bool:
        self.check()
        return self.whole

    def mark_broken(self) -> None:
        self.check()
        self.whole = False

    def peek(self, payment_id: str) -> Peek:
        self.check()
        return Peek(self.answers.get(payment_id), self.whole, dict(self.slots))

    def claim(self, payment_id: str, stored: Stored) -> Stored | None:
        self.check()
        old = self.answers.get(payment_id)
        self.answers.setdefault(payment_id, stored)
        return old

    def recorded(self, payment_id: str, stored: Stored) -> None:
        self.check()
        self.answers[payment_id] = stored.recorded()

    def take_slot(self, day: int, most: int) -> bool:
        self.check()
        if self.slots.get(day, 0) >= most:
            return False
        self.slots[day] = self.slots.get(day, 0) + 1
        return True

    def hold(self, payment: Payment, answer_by_ms: int) -> None:
        self.check()
        self.held[json.dumps(payment).encode()] = answer_by_ms, payment

    def overdue(self, now_ms: int, most: int = 100) -> list[Held]:
        self.check()
        return [Held(paid, name) for name, (by, paid) in self.held.items() if by <= now_ms][:most]

    def settled(self, held: Held) -> None:
        self.held.pop(held.member, None)

    def wipe(self) -> int:
        self.answers, self.slots, self.held, self.whole = {}, {}, {}, False
        self.windows = Windows(self)  # type: ignore[assignment]
        return 0


@dataclass
class FakeLog:
    works: bool = True
    wait: float = 0.0
    sent: list[DecisionEvent] = field(default_factory=list)

    async def send(self, key: str, value: bytes, seconds: float) -> bool:
        await asyncio.sleep(min(self.wait, seconds))
        if not self.works or self.wait >= seconds:
            return False
        event = DecisionEvent.model_validate_json(value)
        assert key == event.key
        self.sent.append(event)
        return True

    def close(self) -> None: ...


@dataclass
class FakeRepeats:
    down: bool = False
    rows: dict[str, Stored] = field(default_factory=dict)

    async def find(self, payment_id: str, seconds: float) -> Stored | None:
        if self.down:
            raise NoAnswerError
        return self.rows.get(payment_id)

    async def open(self) -> None: ...

    async def close(self) -> None: ...


@dataclass
class World:
    service: DecisionService
    app: FastAPI
    client: httpx.AsyncClient
    state: FakeState
    log: FakeLog
    repeats: FakeRepeats
    spool: Spool
    folder: Path

    async def pay(self, *args: Any, **changes: Any) -> httpx.Response:
        return await self.client.post(DECIDE, json=body(*args, **changes), headers=HEADERS)

    def in_spool(self) -> list[DecisionEvent]:
        return [
            DecisionEvent.model_validate_json(line)
            for file in sorted(self.folder.glob("*.spool"))
            for line in read_lines(file)[0]
        ]

    async def until(self, true: Any, seconds: float = 5.0) -> None:
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, "it never happened"
            await asyncio.sleep(0.01)


def caller(app: FastAPI) -> httpx.AsyncClient:
    """Return a client that asks this application directly, with a good token."""
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://tripwire")
    client.headers.update(HEADERS)
    return client


def config(**changes: dict[str, int]) -> LiveConfig:
    """Return the real limits with some changes, and more time, because a test computer is busy."""
    base = CONFIG.model_dump()
    base["deadlines"] = {
        "total_ms": 3_000,
        "valkey_ms": 500,
        "valkey_all_ms": 500,
        "kafka_ms": 200,
        "postgres_ms": 500,
    }
    for part, values in changes.items():
        base[part] |= values
    return LiveConfig.model_validate(base)


@asynccontextmanager
async def running(
    folder: Path,
    *,
    live: LiveConfig | None = None,
    bundle: Path = LIVE,
    decisions: bool = True,
    pipeline: bool = False,
    state: FakeState | None = None,
    repeats: FakeRepeats | None = None,
) -> AsyncIterator[World]:
    live = live or config()
    state, log, repeats = state or FakeState(), FakeLog(), repeats or FakeRepeats()
    spool = Spool(folder / "spool", live.spool.most_megabytes * 1_000_000)
    service = DecisionService(
        load_engine(live, REGISTRY, bundle),
        REGISTRY,
        state,
        repeats,
        log,
        spool,
        live,
        pipeline=pipeline,
    )
    app = create_app(service, TOKEN, live, decisions=decisions, pipeline=pipeline)
    await service.start()
    transport = httpx.ASGITransport(app)
    async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
        try:
            yield World(service, app, client, state, log, repeats, spool, folder / "spool")
        finally:
            await service.stop()
