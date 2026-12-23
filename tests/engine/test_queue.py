"""The price of a review slot rises as slots are taken, and falls as the day goes on (DEC-2)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from engine.decisions.queue import Queue, SlotPrice, hour_shares
from engine.features.values import DAY, HOUR

EVEN = tuple((hour + 1) / 24 for hour in range(24))
MOMENT = st.integers(0, DAY - 1)


def slots(base: int = 10_000, number: int = 30) -> SlotPrice:
    return SlotPrice(base_paise=base, unit_paise=5_000, strength=3.0, slots=number, by_hour=EVEN)


@given(st.integers(0, 200_000), st.integers(0, 28), MOMENT)
def test_a_fuller_queue_never_makes_a_slot_cheaper(base: int, taken: int, day_ms: int) -> None:
    now, later = slots(base).price(taken, day_ms), slots(base).price(taken + 1, day_ms)
    assert now is not None and later is not None
    assert 0 <= now <= later and (later > now or later == 0)


@given(st.integers(0, 200_000), st.integers(0, 29), MOMENT, MOMENT)
def test_an_emptier_queue_never_makes_a_slot_dearer(
    base: int, taken: int, one: int, two: int
) -> None:
    early, late = sorted((one, two))
    before, after = slots(base).price(taken, early), slots(base).price(taken, late)
    assert before is not None and after is not None and before >= after


def test_a_steady_day_pays_the_base_price_and_a_full_team_takes_nobody() -> None:
    assert slots().price(15, DAY // 2) == 10_000
    assert slots(0).price(0, 0) == 0
    assert slots().price(30, DAY - 1) is None
    assert slots(number=0).price(0, 0) is None


def test_the_count_starts_again_at_midnight() -> None:
    queue = Queue(day_start_ms=1_000)
    assert queue.now(1_000 + 5 * HOUR) == 5 * HOUR
    queue.take()
    queue.now(1_000 + DAY - 1)
    assert queue.taken == 1
    assert queue.now(1_000 + DAY) == 0 and queue.taken == 0


def test_the_usual_day_is_counted_by_the_hour() -> None:
    shares = hour_shares([0, HOUR - 1, HOUR, 23 * HOUR])
    assert shares[:2] == (0.5, 0.75) and shares[22] == 0.75 and shares[23] == 1
    assert hour_shares([]) == EVEN
    price = slots().model_copy(update={"by_hour": shares})
    assert price.come(HOUR // 2) == pytest.approx(0.25)
