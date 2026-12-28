"""The live API decides as the evaluated code does: same action, same p, same three costs.

At least 5,000 payments of a development world go through both, with the same review queue and
prices. The API runs whole, with the real Valkey. Its records are caught here instead of in Kafka
and Postgres, because neither has a part in the decision, and a second run would find the answers
of the first.
"""

import asyncio
from collections import Counter
from pathlib import Path

import pytest
from redis import Redis

from api.app import DECIDE, create_app
from api.build import load_engine
from api.service import DecisionService
from api.spool import Spool
from engine.live_state import LiveState
from engine.serving import LIVE, load_live
from experiments.replay import Expected, record
from tests.api.world import REGISTRY, TOKEN, FakeLog, FakeRepeats, caller, config
from tests.integration.test_features import client, space

__all__ = ["client", "space"]  # fixtures
pytestmark = pytest.mark.integration
AT_LEAST = 5_000


def test_the_live_api_decides_as_the_evaluated_code(
    client: Redis, space: str, tmp_path: Path
) -> None:
    live = load_live(LIVE, REGISTRY)
    steps, expected = record(live, REGISTRY, 220, tmp_path / "bank")
    assert len(expected) >= AT_LEAST
    state = LiveState(client, REGISTRY, space=space, clock="pipeline")
    state.mark_whole(0)
    log = FakeLog()
    limits = config()
    service = DecisionService(
        load_engine(limits, REGISTRY),
        REGISTRY,
        state,
        FakeRepeats(),
        log,
        Spool(tmp_path / "spool", 1_000_000),
        limits,
        pipeline=True,
    )
    app = create_app(service, TOKEN, limits, decisions=True, pipeline=True)

    async def replay() -> None:
        await service.start()
        async with caller(app) as http:
            for step in steps:
                if step.kind == "pay":
                    assert step.payment
                    more = {"client_time_ms": step.at_ms, "city_tier": 1, "age_band": "26-35"}
                    answer = await http.post(DECIDE, json=step.payment._asdict() | more)
                    assert answer.status_code == 200
                elif step.kind == "decline":
                    # An analyst's refusal, or a held payment that nobody answered.
                    assert step.payment
                    state.windows.decline(step.payment, step.at_ms)
                elif step.kind == "devices":
                    state.windows.load_device_risk(step.table or {}, step.at_ms)
                else:
                    state.windows.load_merchant_risk(step.table or {}, step.at_ms)
        await service.stop()

    asyncio.run(replay())

    found = [
        Expected(
            event.action,
            event.if_unanswered,
            event.p if event.p is not None else -1,
            (event.costs.approve_paise, event.costs.block_paise, event.costs.review_paise)
            if event.costs
            else (-1, -1, -1),
            event.slot_price_paise,
            event.slots_taken,
        )
        for event in log.sent
    ]
    assert not any(event.fallbacks for event in log.sent)
    different = [pair for pair in zip(expected, found, strict=True) if pair[0] != pair[1]]
    actions = Counter(one.action for one in expected)
    print(f"\n{len(expected):,} payments, {dict(actions)}, {len(different)} different")
    assert set(actions) == {"approve", "review", "block"}
    assert different == []
