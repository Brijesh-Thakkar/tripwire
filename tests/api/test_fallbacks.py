"""Every row of "When parts fail" with doubles. tests/integration stops the real services."""

import asyncio
import shutil
import time
from pathlib import Path

import pytest

from api.app import DECIDE
from engine.serving import LIVE
from tests.api.world import CONFIG, HEADERS, World, body, config, running

LIMITS = CONFIG.fallback
SMALL, LARGE = LIMITS.approve_up_to_paise, LIMITS.approve_up_to_paise + 1


async def metrics(world: World) -> str:
    return (await world.client.get("/metrics", headers=HEADERS)).text


def test_without_valkey_the_backup_model_decides_with_lower_limits(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            world.state.down = True
            assert (await world.pay(1, SMALL)).json()["action"] == "approve"
            assert (await world.pay(2, LARGE)).json()["action"] == "review"
            small, large = world.log.sent
            assert small.fallbacks == large.fallbacks == ("valkey",)
            assert small.p is not None
            assert small.features["card_count_1h"] == -2
            assert large.if_unanswered == "block"
            assert "down" in large.reasons[0]
            assert 'tripwire_fallbacks_total{kind="valkey"} 2' in await metrics(world)

    asyncio.run(go())


def test_the_main_and_the_backup_model_are_not_the_same(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            await world.pay(1)
            world.state.down = True
            await world.pay(2)
            main, backup = world.log.sent
            assert main.model_version != backup.model_version
            assert main.bundle == backup.bundle

    asyncio.run(go())


def test_a_slow_valkey_costs_little_time_and_then_none(tmp_path: Path) -> None:
    async def go() -> None:
        live = config(deadlines={"valkey_all_ms": 50})
        async with running(tmp_path, live=live) as world:
            world.state.slow = 0.3
            for number in range(4):
                assert (await world.pay(number)).status_code == 200
            assert all("valkey" in event.fallbacks for event in world.log.sent)
            assert world.service.valkey.breaker.is_open
            begin = time.monotonic()
            await world.pay(9)
            assert time.monotonic() - begin < 0.3
            world.state.slow = 0
            await world.until(lambda: not world.service.valkey.breaker.is_open)
            await world.pay(10)
            assert world.log.sent[-1].fallbacks == ()

    asyncio.run(go())


def test_payments_that_valkey_missed_are_counted_when_it_is_back(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            world.state.down = True
            for number in range(5):
                await world.pay(number)
            world.state.down = False
            windows = world.state.windows
            await world.until(lambda: len(windows.observed) == 5)  # type: ignore[attr-defined]
            await world.pay(9)
            assert world.log.sent[-1].features["card_count_1h"] == 5
            # Sent again, they are neither decided nor counted twice.
            await world.pay(0)
            assert len(world.log.sent) == 6
            assert len(windows.observed) == 6  # type: ignore[attr-defined]

    asyncio.run(go())


def test_an_empty_valkey_never_looks_like_a_card_without_history(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            world.state.wipe()
            assert (await world.pay(1, LARGE)).json()["action"] == "review"
            [event] = world.log.sent
            assert event.fallbacks == ("windows",)
            assert event.features["card_count_1h"] == -2
            ready = await world.client.get("/readyz")
            assert ready.json()["checks"]["windows"] is False

    asyncio.run(go())


@pytest.mark.parametrize("valkey_too", [False, True])
def test_without_a_bundle_the_rules_decide(tmp_path: Path, valkey_too: bool) -> None:
    async def go() -> None:
        folder = tmp_path / "live"
        shutil.copytree(LIVE, folder)
        (folder / "policy.json").write_text("{}")
        async with running(tmp_path, bundle=folder) as world:
            world.state.down = valkey_too
            assert (await world.pay(1, SMALL)).json()["action"] == "approve"
            assert (await world.pay(2, LARGE)).json()["action"] == "review"
            assert (await world.pay(3, card_reported_stolen=True)).json()["action"] == "block"
            first = world.log.sent[0]
            assert first.fallbacks == (("valkey", "model") if valkey_too else ("model",))
            assert first.decided_by == "rules"
            assert first.p is None
            assert first.bundle is None
            assert first.features

    asyncio.run(go())


def test_a_model_that_returns_a_bad_number_is_replaced_by_the_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            monkeypatch.setattr(
                "engine.decisions.engine.explain",
                lambda *_: (_ for _ in ()).throw(ValueError("not a number")),
            )
            await world.pay(1)
            assert world.log.sent[0].fallbacks == ("model",)
            assert world.log.sent[0].decided_by == "rules"

    asyncio.run(go())


@pytest.mark.parametrize("slow", [False, True])
def test_without_kafka_the_spool_has_the_decision_first(tmp_path: Path, slow: bool) -> None:
    async def go() -> None:
        async with running(tmp_path, live=config(spool={"send_every_ms": 60_000})) as world:
            world.log.works, world.log.wait = slow, 9.0 if slow else 0.0
            for number in range(5):
                assert (await world.pay(number)).status_code == 200
                assert len(world.in_spool()) == number + 1
            assert all(event.fallbacks == ("kafka",) for event in world.in_spool())
            assert world.service.kafka.is_open
            # A decision is not weaker because Kafka is down.
            assert all(event.p is not None for event in world.in_spool())
            assert 'tripwire_fallbacks_total{kind="kafka"} 5' in await metrics(world)

    asyncio.run(go())


def test_the_spool_goes_to_kafka_once_it_is_back(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path, live=config(spool={"send_every_ms": 20})) as world:
            world.log.works = False
            for number in range(5):
                await world.pay(number)
            assert world.log.sent == []
            world.log.works = True
            await world.until(lambda: len(world.log.sent) == 5 and not world.in_spool())
            await world.until(lambda: not world.service.kafka.is_open)
            await world.pay(9)
            assert world.log.sent[-1].fallbacks == ()

    asyncio.run(go())


def test_a_crash_with_a_full_spool_loses_nothing(tmp_path: Path) -> None:
    async def go() -> None:
        quiet = config(spool={"send_every_ms": 60_000})
        async with running(tmp_path, live=quiet) as world:
            world.log.works = False
            first = await world.pay(1)
        async with running(tmp_path, live=config(spool={"send_every_ms": 20})) as world:
            world.repeats.down = True  # and only the spool knows the answer
            assert (await world.pay(1)).json() == first.json()
            await world.until(lambda: len(world.log.sent) == 1)

    asyncio.run(go())


def test_without_a_spool_nothing_is_answered(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path, live=config(spool={"send_every_ms": 60_000})) as world:
            world.log.works = False
            shutil.rmtree(world.folder)
            answer = await world.pay(1)
            assert answer.status_code == 503
            assert answer.headers["retry-after"] == "1"
            assert "action" not in answer.json()
            # The same payment again is recorded and gets the decision that was made then.
            world.log.works = True
            world.service.kafka.worked()
            assert (await world.pay(1)).status_code == 200
            assert len(world.log.sent) == 1
            assert len(world.state.windows.observed) == 1  # type: ignore[attr-defined]

    asyncio.run(go())


def test_a_full_spool_counts_as_broken(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path, live=config(spool={"send_every_ms": 60_000})) as world:
            world.log.works = False
            world.spool._most = 5_000
            codes = [(await world.pay(number)).status_code for number in range(6)]
            assert codes[0] == 200
            assert codes[-1] == 503
            assert codes.count(200) == len(world.in_spool())

    asyncio.run(go())


def test_alone_it_approves_little_and_holds_the_rest(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path, live=config(spool={"send_every_ms": 60_000})) as world:
            world.state.down = world.repeats.down = True
            world.log.works = False
            world.service.kafka.trip()
            most = LIMITS.approve_alone_up_to_paise
            assert most == 50_000
            assert (await world.pay(1, most)).json()["action"] == "approve"
            assert (await world.pay(2, most + 1)).json()["action"] == "review"
            first = world.in_spool()[0]
            assert first.fallbacks == ("postgres", "valkey", "alone", "kafka")

    asyncio.run(go())


def test_the_value_approved_in_a_minute_is_capped(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            world.state.down = True
            for number in range(30):
                await world.pay(number, SMALL, card=number)
            approved = sum(
                event.payment.amount_paise for event in world.log.sent if event.action == "approve"
            )
            assert approved == LIMITS.approved_a_minute_paise
            assert {event.action for event in world.log.sent} == {"approve", "review"}

    asyncio.run(go())


def test_without_postgres_the_decision_goes_on_and_is_marked(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            world.repeats.down = True
            answer = await world.pay(1, 500_000)
            assert answer.status_code == 200
            [event] = world.log.sent
            assert event.fallbacks == ("postgres",)
            assert event.costs is not None

    asyncio.run(go())


def test_nobody_waits_longer_than_the_total_deadline(tmp_path: Path) -> None:
    """FAIL-1. Everything hangs at once, the spool included."""

    async def go() -> None:
        live = config(deadlines=CONFIG.deadlines.model_dump())
        async with running(tmp_path, live=live) as world:
            world.log.wait = 9.0
            world.state.slow = 0.3
            world.spool._lock.acquire()
            try:
                begin = time.monotonic()
                answer = await world.client.post(DECIDE, json=body(1), headers=HEADERS)
                took = time.monotonic() - begin
            finally:
                world.spool._lock.release()
            assert answer.status_code == 503
            assert took < 0.3  # 150 ms, and what a busy test computer adds

    asyncio.run(go())
