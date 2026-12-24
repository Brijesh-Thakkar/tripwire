"""Cuts, slows and hangs the lines to the real Valkey and Postgres during traffic (FAIL-3).

`make drill` stops the containers themselves, Kafka included.
"""

import asyncio
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from redis import Redis

from tests.api.world import CONFIG
from tests.integration.local_api import LocalApi, local_api
from tests.integration.proxy import Proxy
from tests.integration.stack import fresh, request
from tests.integration.test_features import client, space

__all__ = ["client", "space"]  # fixtures
pytestmark = pytest.mark.integration

FAILURES: dict[str, Callable[[Proxy], None]] = {
    "down": lambda line: line.set("down"),
    "slow": lambda line: line.set(delay=0.1),
    "hangs": lambda line: line.set("hangs"),
}


async def traffic(api: LocalApi, bodies: list[dict[str, Any]]) -> list[float]:
    """Send one payment every 20 ms. Whoever gets no answer tries again. Return the times."""
    took: list[float] = []

    async def one(place: int, body: dict[str, Any]) -> None:
        await asyncio.sleep(place * 0.02)
        for _ in range(50):
            begin = time.monotonic()
            answer = await api.pay(body)
            took.append(time.monotonic() - begin)
            if answer.status_code == 200:
                return
            assert answer.status_code == 503
            await asyncio.sleep(0.05)
        raise AssertionError("never answered")

    await asyncio.gather(*(one(place, body) for place, body in enumerate(bodies)))
    return took


async def until(true: Callable[[], bool], seconds: float = 20) -> None:
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "it never happened"
        await asyncio.sleep(0.02)


@pytest.mark.parametrize("how", FAILURES)
def test_valkey_fails_during_traffic(client: Redis, space: str, tmp_path: Path, how: str) -> None:
    card = fresh("crd")
    bodies = [request(card_id=card) for _ in range(150)]

    async def go() -> None:
        with Proxy("valkey", 6379) as line:
            async with local_api(tmp_path, space, CONFIG, valkey_port=line.port) as api:
                await traffic(api, bodies[:40])
                FAILURES[how](line)
                took = await traffic(api, bodies[40:110])
                line.set("up")
                await until(lambda: not api.service.valkey.breaker.is_open)
                await until(lambda: api.service.gauges()["uncounted_payments"] == 0)
                await traffic(api, bodies[110:])

                sent = api.log.sent
                decided = {(event.payment.payment_id, event.request_id) for event in sent}
                names = sorted(name for name, _ in decided)
                assert names == sorted(body["payment_id"] for body in bodies)
                during = [event for event in sent if "valkey" in event.fallbacks]
                assert len(during) >= 60
                assert all(event.features["card_count_1h"] == -2 for event in during)
                assert sent[-1].fallbacks == ()
                # Each payment is in the windows once, also those that Valkey missed.
                assert client.llen(f"tw:{space}:events:{card}") == len(bodies)
                # The API gives up at 150 ms. The rest is what a busy test computer adds.
                assert max(took) < 0.4
                print(f"\nValkey {how}: {len(during)} decided without it, "
                      f"slowest answer {max(took) * 1000:.0f} ms")  # fmt: skip

    asyncio.run(go())


@pytest.mark.parametrize("how", FAILURES)
def test_postgres_fails_during_traffic(client: Redis, space: str, tmp_path: Path, how: str) -> None:
    bodies = [request() for _ in range(90)]

    async def go() -> None:
        with Proxy("valkey", 6379) as valkey, Proxy("postgres", 5432) as line:
            async with local_api(
                tmp_path, space, CONFIG, valkey_port=valkey.port, postgres_port=line.port
            ) as api:
                await asyncio.sleep(1)  # the pool connects in the background
                await traffic(api, bodies[:20])
                assert api.log.sent[-1].fallbacks == ()
                FAILURES[how](line)
                await traffic(api, bodies[20:70])
                line.set("up")
                await asyncio.sleep(2)
                await traffic(api, bodies[70:])
                sent = api.log.sent
                # A record can be written twice, which changes nothing, but never decided twice.
                decided = {(event.payment.payment_id, event.request_id) for event in sent}
                assert len(decided) == len({name for name, _ in decided}) == 90
                during = [event for event in sent if "postgres" in event.fallbacks]
                assert len(during) >= 45
                # Nobody gets a weaker decision for it.
                only = [event for event in during if event.fallbacks == ("postgres",)]
                assert len(only) >= 40
                assert all(event.features["card_count_1h"] == 0 for event in only)
                assert sent[-1].fallbacks == ()

    asyncio.run(go())
