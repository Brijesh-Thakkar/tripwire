"""The feature store in the real Valkey, with the rights of the api login only (FEAT-1 to FEAT-7).

`make parity` runs the parity test with 50,000 payments. Use `-s` to see the measured numbers.
"""

import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any
from uuid import uuid4

import pytest
from redis import Redis

from engine.features.memory import MemoryStore
from engine.features.registry import load_registry
from engine.features.store import PaymentConflictError, UnknownPaymentError
from engine.features.valkey import ValkeyStore
from engine.features.values import DAY, HOUR, MINUTE, Missing
from experiments.parity import build_workload, compare, describe
from tests.engine.payments import payment, token
from tests.integration.logins import password
from tests.integration.test_valkey import connect

pytestmark = pytest.mark.integration

REGISTRY = load_registry()
START = 1_767_551_400_000


@pytest.fixture
def client() -> Iterator[Redis]:
    with connect("api", password("valkey", "api")) as one:
        yield one


@pytest.fixture
def space(client: Redis) -> Iterator[str]:
    """Give each test its own keys, and delete them afterwards."""
    name = f"itest{uuid4().hex[:16]}"
    yield name
    batch: list[Any] = []
    for key in client.scan_iter(f"tw:{name}:*", count=1_000):
        batch.append(key)
        if len(batch) == 1_000:
            client.unlink(*batch)
            batch = []
    if batch:
        client.unlink(*batch)


@pytest.fixture
def live(client: Redis, space: str) -> ValkeyStore:
    return ValkeyStore(client, REGISTRY, space=space)


@pytest.fixture
def pipeline(client: Redis, space: str) -> ValkeyStore:
    return ValkeyStore(client, REGISTRY, space=space, clock="pipeline")


def test_both_stores_give_the_same_values(pipeline: ValkeyStore) -> None:
    count = int(os.environ.get("PARITY_PAYMENTS", "5000"))
    result = compare(MemoryStore(REGISTRY), pipeline, build_workload(count), REGISTRY)
    print(f"\n{describe(result)}")
    for name, seconds in zip(("memory", "Valkey"), result.seconds.values(), strict=True):
        print(f"{name}: {seconds / count * 1e6:,.0f} microseconds for each payment")
    assert result.payments == count
    assert result.passes


def test_200_payments_at_the_same_moment_see_every_count_once(space: str) -> None:
    """TEST-6. Each payment has its own connection, and all start together."""
    count = 200
    start = Barrier(count)

    def pay(number: int) -> float:
        with connect("api", password("valkey", "api")) as own:
            store = ValkeyStore(own, REGISTRY, space=space)
            own.ping()
            start.wait(timeout=30)
            found = store.observe(payment(number))
            assert found.answered
            return store.measures.record(found)["card_count_1h"]

    with ThreadPoolExecutor(count) as pool:
        counts = sorted(pool.map(pay, range(count)))
    print(f"\ncounts seen: {counts[0]} to {counts[-1]}, {len(set(counts))} different")
    assert counts == list(range(count))


def test_copies_arriving_together_count_once(client: Redis, space: str) -> None:
    copies = 20
    start = Barrier(copies)

    def pay(_: int) -> Any:
        with connect("api", password("valkey", "api")) as own:
            store = ValkeyStore(own, REGISTRY, space=space)
            own.ping()
            start.wait(timeout=30)
            return store.observe(payment(1))

    with ThreadPoolExecutor(copies) as pool:
        found = list(pool.map(pay, range(copies)))
    assert sum(not one.repeated for one in found) == 1
    assert len({one._replace(repeated=False) for one in found}) == 1
    after = ValkeyStore(client, REGISTRY, space=space).observe(payment(2))
    assert after.values[REGISTRY.names.index("card_count_1h")] == 1


def test_10_000_payments_from_one_device_stay_within_the_cap(
    client: Redis, live: ValkeyStore
) -> None:
    key = live.keys(payment(0))[2]
    half = 0
    begin = time.perf_counter()
    for number in range(10_000):
        live.observe(payment(number, card=number))
        if number == 499:
            half = client.memory_usage(key, samples=0) or 0
    full = client.memory_usage(key, samples=0) or 0
    each = (time.perf_counter() - begin) / 10_000 * 1e6
    print(f"\n{each:,.0f} microseconds for each payment, with a full device and address")
    print(f"device key: {half:,} bytes after 500 payments, {full:,} after 10,000")
    assert client.llen(key) == 500
    assert 0 < full <= half * 1.1
    row = live.measures.record(live.observe(payment(10_000)))
    assert (row["device_count_1d"], row["device_history_full"]) == (500, 1)


def test_every_key_expires(client: Redis, live: ValkeyStore) -> None:
    live.observe(payment(1))
    live.decline(payment(1))
    live.load_device_risk({token("dev", 1): 0.5})
    live.load_merchant_risk({token("mer", 1): 0.5})
    keys = live.keys(payment(1))
    left = [client.pttl(key) for key in keys]
    assert len(left) == 10
    assert all(0 < milliseconds <= 31 * DAY for milliseconds in left)


def test_live_windows_follow_the_servers_clock(client: Redis, live: ValkeyStore) -> None:
    seconds, _ = client.time()
    first = live.observe(payment(1))
    assert abs(first.at_ms - seconds * 1_000) < 5_000
    time.sleep(0.05)
    second = live.observe(payment(2))
    waited = live.measures.record(second)["card_since_last"]
    assert waited == second.at_ms - first.at_ms >= 50


@pytest.mark.parametrize("window", [MINUTE, 10 * MINUTE, HOUR, DAY, 7 * DAY, 30 * DAY])
def test_both_stores_agree_on_the_edge_of_a_window(pipeline: ValkeyStore, window: int) -> None:
    for place, age in enumerate((window - 1, window, window + 1)):
        ids = dict.fromkeys(("card", "device", "merchant", "address"), place)
        memory = MemoryStore(REGISTRY)
        rows = []
        for store in (memory, pipeline):
            store.observe(payment(2 * place, **ids), START)
            rows.append(store.observe(payment(2 * place + 1, **ids), START + age))
        assert rows[0] == rows[1]
        names = {MINUTE: "1m", 10 * MINUTE: "10m", HOUR: "1h", DAY: "1d", 7 * DAY: "7d"}
        if window in names:
            row = memory.measures.record(rows[1])
            assert row[f"card_count_{names[window]}"] == (age < window)


def test_repeats_conflicts_and_refusals(live: ValkeyStore) -> None:
    first = live.observe(payment(1))
    live.observe(payment(2))
    assert live.observe(payment(1)) == first._replace(repeated=True)
    for call in (live.observe, live.decline):
        with pytest.raises(PaymentConflictError):
            call(payment(1, 1))
    with pytest.raises(UnknownPaymentError):
        live.decline(payment(9))
    live.decline(payment(1))
    live.decline(payment(1))
    row = live.measures.record(live.observe(payment(3)))
    assert (row["card_count_1h"], row["card_declines_1d"]) == (2, 1)


def test_large_sums_are_exact(live: ValkeyStore) -> None:
    most = 100_000_000
    for number in range(150):
        live.observe(payment(number, most - number % 2))
    row = live.measures.record(live.observe(payment(999)))
    assert row["merchant_sum_1h"] == row["card_sum_1h"] == 150 * most - 75


def test_a_server_that_does_not_answer_is_not_a_zero() -> None:
    nowhere = Redis(host="valkey", port=1, socket_timeout=1, driver_info=None)
    found = ValkeyStore(nowhere, REGISTRY).observe(payment(1))
    assert not found.answered
    assert found.values[REGISTRY.names.index("card_count_1h")] == Missing.NO_ANSWER
