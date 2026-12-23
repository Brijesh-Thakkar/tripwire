"""TEST-2: nothing that happens after a payment can change its features, and a leak is caught."""

import random
from collections.abc import Callable, Sequence

from engine.features.memory import MemoryStore
from engine.features.payment import Payment
from engine.features.registry import load_registry
from engine.features.risk import FraudReport, RiskJob
from engine.features.values import DAY, HOUR
from tests.engine.payments import payment

REGISTRY = load_registry()
Row = tuple[int, Payment, int]  # when, what, and when it is reported as fraud, or 0
Story = Sequence[Row]
Compute = Callable[[Story], list[dict[str, float]]]


def story(seed: int, count: int) -> list[Row]:
    rng = random.Random(seed)  # noqa: S311, a test needs no secrets
    rows, now = [], 0
    for number in range(count):
        now += rng.choice([0, 1_000, 60_000, HOUR, 5 * HOUR])
        links = {name: rng.randrange(6) for name in ("card", "device", "merchant", "address")}
        one = payment(seed * 1_000_000 + number, rng.randrange(1, 90_000), **links)
        rows.append((now, one, now + rng.randrange(DAY) if rng.random() < 0.2 else 0))
    return rows


def compute(rows: Story) -> list[dict[str, float]]:
    """Return the features of every payment, with the label tables refreshed each hour and day.

    All reports are handed over at the start, so only the job itself can hold back the late ones.
    """
    store, job = MemoryStore(REGISTRY), RiskJob(REGISTRY)
    job.reported(
        FraudReport(one.payment_id, True, reported) for _, one, reported in rows if reported
    )
    found = []
    hour = day = -1
    for now, one, _ in rows:
        if now // HOUR > hour:
            hour = now // HOUR
            store.load_device_risk(job.device_shares(hour * HOUR), now)
        if now // DAY > day:
            day = now // DAY
            store.load_merchant_risk(job.merchant_rates(day * DAY), now)
        found.append(store.measures.record(store.observe(one, now)))
        job.paid(one, now)
    return found


def changed_by_the_future(features: Compute, seed: int = 1, count: int = 400) -> set[str]:
    """Replace everything after a payment, and return the names of the features that notice."""
    rows, others = story(seed, count), story(seed + 1, count)
    changed: set[str] = set()
    before = features(rows)
    for cut in (1, count // 4, count // 2, count - 1):
        now = rows[cut - 1][0]
        # Other payments follow, and reports that had not arrived yet are moved or invented.
        past = [
            (at, one, reported if 0 < reported <= now else now + 1 + place)
            for place, (at, one, reported) in enumerate(rows[:cut])
        ]
        future = [(now + at, one, now + at + 1) for at, one, _ in others]
        after = features([*past, *future])
        for old, new in zip(before[:cut], after[:cut], strict=True):
            changed |= {name for name in old if old[name] != new[name]}
    return changed


def test_the_story_reaches_every_kind_of_feature() -> None:
    rows = compute(story(1, 400))
    constant = {name for name in rows[0] if len({row[name] for row in rows}) == 1}
    # The rest never changes in a story with one shop type, few cards and no refusals.
    assert constant == {
        *("merchant_category", "channel", "shipping_matches", "card_age_days", "is_new_card"),
        *("card_history_full", "device_history_full", "address_history_full"),
        *("device_is_hub", "address_is_hub"),
        *("card_declines_1d", "device_declines_1d", "address_declines_1d"),
    }


def test_no_feature_changes_when_the_future_does() -> None:
    for seed in (1, 5):
        assert changed_by_the_future(compute, seed) == set()


def test_the_test_catches_a_feature_that_counts_later_payments() -> None:
    def leaky(rows: Story) -> list[dict[str, float]]:
        found = compute(rows)
        for (now, one, _), row in zip(rows, found, strict=True):
            row["leaky_card_count_next_hour"] = sum(
                other.card_id == one.card_id and now < at <= now + HOUR for at, other, _ in rows
            )
        return found

    assert changed_by_the_future(leaky) == {"leaky_card_count_next_hour"}


def test_the_test_catches_a_label_that_has_not_arrived() -> None:
    def leaky(rows: Story) -> list[dict[str, float]]:
        found = compute(rows)
        for (_, _, reported), row in zip(rows, found, strict=True):
            row["leaky_label"] = float(reported > 0)
        return found

    assert changed_by_the_future(leaky) == {"leaky_label"}
