"""Valkey can be wiped and rebuilt from Kafka, and gives the same features afterwards (STR-6)."""

import asyncio
import dataclasses
import random
import time
from pathlib import Path
from typing import Any, cast

import pytest
from redis import Redis

from api.app import DECIDE, create_app
from api.build import load_engine
from api.kafka_log import KafkaLog, producer_settings
from api.service import DecisionService
from api.spool import Spool
from consumers.rebuild import EventLog, rebuild
from engine.decisions.policy import Decision
from engine.events import DecisionEvent
from engine.features.payment import Payment
from engine.live import Decided, LiveEngine
from engine.live_state import LiveState
from engine.rebuild import Rebuilder
from tests.api.world import REGISTRY, TOKEN, FakeRepeats, caller, config
from tests.engine.payments import payment
from tests.integration.logins import kafka_password
from tests.integration.stack import fresh, request
from tests.integration.test_features import client, space
from tests.integration.test_record import label_for

__all__ = ["client", "space"]  # fixtures
pytestmark = pytest.mark.integration
DAY = 86_400_000


class Heard(KafkaLog):
    """The real log. It also keeps what it sent."""

    def __init__(self) -> None:
        self.events: list[DecisionEvent] = []
        super().__init__(producer_settings("kafka:9092", "api", kafka_password("api")))

    async def send(self, key: str, value: bytes, seconds: float) -> bool:
        sent = await super().send(key, value, seconds)
        if sent:
            self.events.append(DecisionEvent.model_validate_json(value))
        return sent


class Mixed:
    """The real engine, but every seventh payment is refused and every eleventh held.

    The real policy refuses so few of these payments that a test could go without any.
    """

    def __init__(self, engine: LiveEngine) -> None:
        self._engine, self._count = engine, 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._engine, name)

    def limit(self, decided: Decided, now_ms: int) -> Decision:
        self._count += 1
        made = self._engine.limit(decided, now_ms)
        if self._count % 7 == 0:
            return dataclasses.replace(made, action="block", if_unanswered="block")
        if self._count % 11 == 0:
            return dataclasses.replace(made, action="review", if_unanswered="block")
        return made


def test_a_rebuild_gives_the_same_features(
    client: Redis, space: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rng = random.Random(6)  # noqa: S311, this picks test cases
    now = time.time_ns() // 1_000_000
    cards, devices = [fresh("crd") for _ in range(4)], [fresh("dev") for _ in range(3)]
    merchants, addresses = [fresh("mer") for _ in range(3)], [fresh("net") for _ in range(2)]
    times = sorted(now - int(DAY * 33 * rng.random() ** 3) for _ in range(400))
    paid = [
        request(
            card_id=rng.choice(cards),
            device_id=rng.choice(devices),
            merchant_id=rng.choice(merchants),
            address_id=rng.choice(addresses),
            amount_paise=rng.choice((900, 50_000, 900_000, 9_000_000)),
            category=rng.choice(("grocery", "electronics", "travel")),
            channel="web",
            card_age_days=3,
            shipping_matches=False,
            client_time_ms=at,
        )
        for at in times
    ]
    state = LiveState(client, REGISTRY, space=space, clock="pipeline")
    state.mark_whole(now)
    limits, log = config(deadlines={"kafka_ms": 2_000}), Heard()
    engine = Mixed(load_engine(limits, REGISTRY))
    service = DecisionService(
        cast(LiveEngine, engine),
        REGISTRY,
        state,
        FakeRepeats(),
        log,
        Spool(tmp_path / "spool", 1_000_000),
        limits,
        pipeline=True,
    )
    app = create_app(service, TOKEN, limits, decisions=True, pipeline=True)

    def settle(at_ms: int) -> None:
        """Refuse what nobody answered in time, as the API does when it follows a real clock."""
        for held in state.overdue(at_ms):
            [event] = [one for one in log.events if one.payment.payment() == held.payment]
            state.windows.decline(held.payment, event.answer_by_ms)
            state.settled(held)

    async def live() -> None:
        await service.start()
        async with caller(app) as http:
            for body in paid:
                settle(int(body["client_time_ms"]))
                assert (await http.post(DECIDE, json=body)).status_code == 200
        await service.stop()

    asyncio.run(live())
    settle(now)
    assert len(log.events) == len(paid)
    assert {event.action for event in log.events} == {"approve", "review", "block"}

    probes = [
        payment(0)._replace(
            payment_id=fresh("pay"),
            card_id=card,
            device_id=device,
            merchant_id=merchants[0],
            address_id=addresses[0],
        )
        for card in cards
        for device in devices
    ]

    def features() -> list[dict[str, float]]:
        """Ask all probes at one moment. They count too, so each time gets its own wipe."""
        windows = state.windows
        return [windows.measures.record(windows.observe(one, now + 60_000)) for one in probes]

    def held() -> list[Payment]:
        return sorted(one.payment for one in state.overdue(now + DAY, 10_000) if mine(one.payment))

    def mine(one: Payment) -> bool:
        return one.card_id in cards

    before, waiting = features(), held()
    assert any(row["card_declines_1d"] > 0 for row in before)
    assert any(row["card_count_7d"] > 5 for row in before)
    day = (now + 330 * 60_000) // DAY
    slots = state.peek(paid[0]["payment_id"]).slots.get(day, 0)

    assert rebuild(client, space=space)
    assert state.is_whole()
    assert held() == waiting
    # The topic also holds what other tests decided today.
    assert state.peek(paid[0]["payment_id"]).slots.get(day, 0) >= slots
    after = features()
    risk = {"device_reported_card_share", "merchant_fraud_rate"}
    for old, new in zip(before, after, strict=True):
        assert {k: v for k, v in old.items() if k not in risk} == {
            k: v for k, v in new.items() if k not in risk
        }

    # Now with a report of fraud. No service writes labels yet, so nobody has the right to.
    label = label_for(paid[-1], known_at_ms=now - 1_000)
    real = EventLog.read_into

    def with_label(self: EventLog, rebuilder: Rebuilder) -> int:
        rebuilder.add(label)
        return real(self, rebuilder)

    monkeypatch.setattr(EventLog, "read_into", with_label)
    assert rebuild(client, space=space)
    after = features()
    assert any(row["device_reported_card_share"] > 0 for row in after)
    assert rebuild(client, space=space)
    assert features() == after
    assert not rebuild(client, space=space, if_needed=True)
