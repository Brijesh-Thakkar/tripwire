"""An attacker takes Valkey down and pays with stolen cards. The caps limit the loss (SEC-5).

The numbers are simulated. Time is simulated too: the outage lasts 15 minutes. The ordinary
payments are those of a development world, at its usual 8,000 a day.
"""

import asyncio
import random
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest
from redis import Redis

from api.settings import LiveConfig
from engine.features.payment import Payment
from engine.serving import LIVE, load_live
from experiments.replay import record
from tests.api.world import CONFIG, REGISTRY, config
from tests.integration.local_api import local_api
from tests.integration.proxy import Proxy
from tests.integration.stack import fresh
from tests.integration.test_features import client, space

__all__ = ["client", "space"]  # fixtures
pytestmark = pytest.mark.integration

MINUTES = 15
START = 1_767_600_000_000  # 13:30 in India
EVERY_MS = 2_000  # one stolen payment every two seconds
CARDS, DEVICES = 90, 5
NO_CAPS = {
    "approve_up_to_paise": 100_000_000,
    "approve_alone_up_to_paise": 100_000_000,
    "approved_a_minute_paise": 10**12,
}


class Result(NamedTuple):
    stolen: int  # paise, approved
    frauds: int
    held: int  # ordinary payments that would have been approved, in percent


def ordinary(folder: Path) -> list[Payment]:
    live = load_live(LIVE, REGISTRY)
    steps, _ = record(live, REGISTRY, 200, folder)
    return [step.payment for step in steps if step.payment and step.kind == "pay"]


def stolen(amount: Callable[[random.Random], int]) -> list[Payment]:
    rng = random.Random(5)  # noqa: S311, a simulated attack
    cards, devices = [fresh("crd") for _ in range(CARDS)], [fresh("dev") for _ in range(DEVICES)]
    return [
        Payment(
            payment_id=fresh("pay"),
            amount_paise=amount(rng),
            card_id=cards[number % CARDS],
            device_id=devices[number % DEVICES],
            merchant_id=fresh("mer"),
            address_id=fresh("net"),
            category="electronics",
            channel="web",
            card_age_days=400,
            shipping_matches=True,
        )
        for number in range(MINUTES * 60_000 // EVERY_MS)
    ]


async def attack(
    folder: Path, space: str, limits: LiveConfig, frauds: list[Payment], usual: list[Payment],
    down: bool,
) -> Result:  # fmt: skip
    every = 86_400_000 // 8_000
    sent = [(START + place * EVERY_MS, one) for place, one in enumerate(frauds)]
    mine = {one.payment_id for one in frauds}
    sent += [(START + place * every + 1, one) for place, one in enumerate(usual)]
    end = START + MINUTES * 60_000
    with Proxy("valkey", 6379) as line:
        async with local_api(folder, space, limits, valkey_port=line.port, clock="pipeline") as api:
            if down:
                line.set("down")
            for at_ms, one in sorted(sent):
                if at_ms < end:
                    more = {"client_time_ms": at_ms, "city_tier": 1, "age_band": "26-35"}
                    assert (await api.pay(one._asdict() | more)).status_code == 200
            events = api.log.sent
    approved = [event for event in events if event.action == "approve"]
    if down:
        assert all("valkey" in event.fallbacks for event in events)
    others = [event for event in events if event.payment.payment_id not in mine]
    held = sum(event.action != "approve" for event in others)
    lost = [one.payment.amount_paise for one in approved if one.payment.payment_id in mine]
    return Result(sum(lost), len(lost), round(100 * held / len(others)))


@pytest.mark.parametrize(
    ("name", "amount"),
    [
        ("takes 20,000 rupees each time", lambda rng: rng.randint(1_800_000, 2_200_000)),
        ("knows the limit of 2,000 rupees", lambda rng: rng.randint(190_000, 200_000)),
    ],
    ids=["greedy", "informed"],
)
def test_the_caps_limit_what_an_outage_costs(
    client: Redis, space: str, tmp_path: Path, name: str, amount: Callable[[random.Random], int]
) -> None:
    usual = ordinary(tmp_path / "bank")
    # The limits of the fallback stay as they are, or go. Only the waiting times are longer.
    capped, open_ = config(), config(fallback=NO_CAPS)
    assert capped.fallback == CONFIG.fallback
    results: dict[str, Result] = {}
    for label, limits, down in (
        ("Valkey up", capped, False),
        ("Valkey down, no caps", open_, True),
        ("Valkey down, with caps", capped, True),
    ):
        part = f"{space[:20]}{len(results)}"
        frauds = stolen(amount)
        results[label] = asyncio.run(attack(tmp_path / part, part, limits, frauds, usual, down))
        for key in client.scan_iter(f"tw:{part}:*", count=1_000):
            client.unlink(key)
    print(f"\nThe attacker {name}. {MINUTES} minutes, simulated")
    for label, one in results.items():
        print(f"  {label:24} {one.stolen / 100:>12,.0f} rupees stolen in {one.frauds:>3} payments, "
              f"{one.held}% of ordinary payments not approved")  # fmt: skip
    most = CONFIG.fallback.approved_a_minute_paise * (MINUTES + 1)
    assert results["Valkey down, with caps"].stolen <= most
    assert results["Valkey down, with caps"].stolen < results["Valkey down, no caps"].stolen
