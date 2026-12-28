"""One payment through the whole API: the answer, the record, and the same payment again (API-2)."""

import asyncio
from pathlib import Path

import pytest

from api.messages import MESSAGES
from engine.decisions.engine import DecisionEngine
from engine.live_state import Stored
from engine.scoring.explain import CUSTOMER_MESSAGE
from engine.serving import LIVE, load_live
from tests.api.world import REGISTRY, FakeRepeats, FakeState, config, running


def test_the_caller_learns_only_the_action(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            answer = await world.pay(1)
            assert answer.status_code == 200
            assert answer.json() == {"action": "approve", "message": MESSAGES["approve"]}
            assert len(answer.headers["x-request-id"]) == 32
            [event] = world.log.sent
            assert event.request_id == answer.headers["x-request-id"]

    asyncio.run(go())


def test_the_record_holds_everything_and_replays_exactly(tmp_path: Path) -> None:
    """DEC-7, WHY-3: action, p, three costs, versions, features and reasons."""

    async def go() -> None:
        async with running(tmp_path) as world:
            await world.pay(1, 500_000)
            [event] = world.log.sent
            assert event.fallbacks == ()
            assert event.in_windows
            assert event.costs is not None
            assert event.p is not None
            assert event.reasons
            assert set(event.features) == set(REGISTRY.names)
            live = load_live(LIVE, REGISTRY)
            assert event.bundle == live.sha256
            policy = live.policy
            engine = DecisionEngine(live.models.main, policy.settings, REGISTRY, policy.reasons)
            saved = event.decision(REGISTRY)
            assert engine.replay(saved) == saved

    asyncio.run(go())


def test_a_hard_rule_refuses_before_any_window_counts(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            answer = await world.pay(1, card_reported_stolen=True)
            assert answer.json() == {"action": "block", "message": CUSTOMER_MESSAGE}
            answer = await world.pay(2, 10_001, card_limit_paise=10_000)
            assert answer.json()["action"] == "block"
            stolen, limit = world.log.sent
            assert stolen.decided_by == "card_reported_stolen"
            assert limit.decided_by == "above_card_limit"
            assert not stolen.in_windows
            assert world.state.windows.observed == []  # type: ignore[attr-defined]

    asyncio.run(go())


def test_the_same_payment_again_gets_the_stored_decision(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            first = await world.pay(1, client_time_ms=1)
            again = await world.pay(1, client_time_ms=2)  # the caller's clock is no content
            assert again.json() == first.json()
            other = await world.pay(1, 10_001)
            assert other.status_code == 409
            assert other.headers["content-type"] == "application/problem+json"
            assert len(world.log.sent) == 1
            assert len(world.state.windows.observed) == 1  # type: ignore[attr-defined]

    asyncio.run(go())


def test_two_hundred_copies_at_once_make_one_decision(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path, live=config(load={"most_at_once": 500})) as world:
            answers = await asyncio.gather(*(world.pay(1) for _ in range(200)))
            assert {answer.status_code for answer in answers} == {200}
            assert len({answer.text for answer in answers}) == 1
            assert len(world.log.sent) == 1

    asyncio.run(go())


def test_two_contents_at_once_give_one_decision_and_one_conflict(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            answers = await asyncio.gather(world.pay(1, 100), world.pay(1, 200))
            assert sorted(answer.status_code for answer in answers) == [200, 409]
            assert len(world.log.sent) == 1

    asyncio.run(go())


def test_a_repeat_after_a_wipe_and_a_restart_is_not_decided_again(tmp_path: Path) -> None:
    """Postgres still knows the answer when Valkey and the program have forgotten it."""

    async def go() -> None:
        async with running(tmp_path / "a") as world:
            first = await world.pay(1)
            [event] = world.log.sent
        rows = {event.payment.payment_id: Stored(event.content_hash, event.action)}
        async with running(tmp_path / "b", repeats=FakeRepeats(rows=rows)) as world:
            assert (await world.pay(1)).json() == first.json()
            assert (await world.pay(1, 10_001)).status_code == 409
            assert world.log.sent == []
            assert world.state.windows.observed == []  # type: ignore[attr-defined]

    asyncio.run(go())


def test_a_program_that_wiped_only_valkey_remembers_by_itself(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            await world.pay(1)
            world.state.wipe()
            world.repeats.down = True
            assert (await world.pay(1)).status_code == 200
            assert len(world.log.sent) == 1

    asyncio.run(go())


def test_an_answer_that_was_claimed_but_never_recorded_is_recorded_by_the_retry(
    tmp_path: Path,
) -> None:
    """The program stopped between the claim and Kafka. The retry must not decide again."""

    async def go() -> None:
        state = FakeState()
        async with running(tmp_path / "a", state=state) as world:
            await world.pay(1)
            [event] = world.log.sent
        name = event.payment.payment_id
        state.answers[name] = Stored(event.content_hash, event.action, event.model_dump_json())
        async with running(tmp_path / "b", state=state) as world:
            assert (await world.pay(1)).json()["action"] == event.action
            assert world.log.sent == [event]
            await world.until(lambda: state.answers[name].event is None)
            await world.pay(1)
            assert len(world.log.sent) == 1

    asyncio.run(go())


def test_another_copy_of_the_api_that_was_faster_wins(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            await world.pay(1)
            [event] = world.log.sent
            name = event.payment.payment_id
            state = world.state
            async with running(tmp_path / "b", state=state) as other:
                # It looks before the first one claims, and claims after it.
                peek = state.peek
                state.peek = lambda payment_id: peek(payment_id)._replace(stored=None)  # type: ignore[method-assign]
                state.answers[name] = Stored(event.content_hash, "block")
                assert (await other.pay(1)).json()["action"] == "block"
                assert other.log.sent == []

    asyncio.run(go())


def test_the_last_review_slot_is_given_once(tmp_path: Path) -> None:
    """Payments that are decided at the same moment cannot share one slot (DEC-2)."""

    async def go() -> None:
        async with running(tmp_path, live=config(load={"most_at_once": 500})) as world:
            slots = 30
            await asyncio.gather(
                *(
                    world.pay(number, 9_000_000, card=number, device=number % 5, address=3)
                    for number in range(150)
                )
            )
            assert len(world.log.sent) == 150
            held = [event for event in world.log.sent if event.action == "review"]
            assert sum(world.state.slots.values()) == len(held)
            assert 0 < len(held) <= slots
            for event in held:
                assert event.answer_by_ms == event.at_ms + 30 * 60_000
                assert event.slots_taken < slots

    asyncio.run(go())


def test_a_held_payment_that_nobody_answers_counts_as_refused(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path, live=config(held={"check_every_ms": 10})) as world:
            await world.pay(1)
            [event] = world.log.sent
            paid = event.payment.payment()
            world.state.hold(paid, event.at_ms + 10**9)
            await asyncio.sleep(0.6)
            assert world.state.windows.declined == []  # type: ignore[attr-defined]
            world.state.hold(paid, event.at_ms)
            await world.until(lambda: not world.state.held)
            assert world.state.windows.declined == [paid.payment_id]  # type: ignore[attr-defined]

    asyncio.run(go())


def test_only_a_pipeline_sets_the_clock(tmp_path: Path) -> None:
    """API-3: the caller's time decides nothing in the live mode."""

    async def go() -> None:
        async with running(tmp_path / "live") as world:
            await world.pay(1, client_time_ms=86_400_000)
            assert world.log.sent[0].at_ms > 86_400_000 * 1_000
            assert world.log.sent[0].payment.client_time_ms == 86_400_000
        async with running(tmp_path / "pipeline", pipeline=True) as world:
            await world.pay(1, client_time_ms=86_400_000)
            assert world.log.sent[0].at_ms == 86_400_000
            assert (await world.pay(2)).status_code == 422

    asyncio.run(go())


@pytest.mark.parametrize("copies", [1, 2])
def test_a_caller_who_hangs_up_does_not_stop_the_decision(tmp_path: Path, copies: int) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            world.log.wait = 0.1
            tasks = [asyncio.create_task(world.pay(1)) for _ in range(copies)]
            await world.until(lambda: world.state.answers)
            tasks[0].cancel()
            for other in tasks[1:]:
                assert (await other).status_code == 200
            await world.until(lambda: world.log.sent)

    asyncio.run(go())
