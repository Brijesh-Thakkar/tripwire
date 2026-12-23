"""The in-memory store: known answers, limits, and random histories against a simple reference."""

from collections.abc import Callable
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from engine.features.memory import SPARE, MemoryStore
from engine.features.payment import MAX_PAISE, InvalidPaymentError, Payment
from engine.features.registry import FEATURES, Registry, load_registry, parse_registry
from engine.features.store import ClockError, PaymentConflictError, UnknownPaymentError
from engine.features.values import DAY, HOUR, MINUTE, Missing, Value
from tests.engine.payments import payment, token
from tests.engine.reference import Reference

REGISTRY = load_registry()
NO_HISTORY, NO_ANSWER = Missing.NO_HISTORY, Missing.NO_ANSWER
START = 1_767_551_400_000  # Monday 5 January 2026, midnight in India


def small_registry() -> Registry:
    """Return the real features with tiny limits, so that short histories reach them."""
    text = FEATURES.read_text(encoding="utf-8")
    for old, new in (
        ("event_cap: 500", "event_cap: 6"),
        ("device: 50", "device: 3"),
        ("address: 20", "address: 2"),
    ):
        assert old in text
        text = text.replace(old, new)
    return parse_registry(text)


SMALL = small_registry()


def features(store: MemoryStore, one: Payment, at: int) -> dict[str, float]:
    return store.measures.record(store.observe(one, at))


def test_known_answers_worked_out_by_hand() -> None:
    """TEST-3. Card 1 is an ordinary customer. Then somebody tests card 2 on the same device."""
    store = MemoryStore(REGISTRY)
    store.load_device_risk({}, START)
    store.load_merchant_risk({token("mer", 1): 0.004}, START)
    history = [
        (START + 9 * HOUR, payment(1, 20_000)),
        (START + DAY + 9 * HOUR, payment(2, 40_000, merchant=2, category="food")),
        (START + 2 * DAY, payment(3, 100, card=2, address=2, merchant=2, category="food")),
        (START + 2 * DAY + 30_000, payment(4, 200, card=2, address=2, merchant=2, category="food")),
    ]
    for at, one in history:
        store.observe(one, at)
    store.decline(history[3][1], START + 2 * DAY + 31_000)
    store.load_device_risk({}, START + 2 * DAY + 32_000)  # the hourly job ran again

    now = START + 2 * DAY + 90_000  # Wednesday, 90 seconds after midnight
    last = payment(5, 60_000, address=2, card_age_days=12, shipping_matches=False, channel="web")
    assert features(store, last, now) == {
        # The payment itself
        "amount_paise": 60_000,
        "hour": 0,
        "weekday": 2,
        "merchant_category": 0,
        "channel": 1,
        "shipping_matches": 0,
        "card_age_days": 12,
        "is_new_card": 1,
        # Card 1 paid 200 rupees 39 hours ago and 400 rupees 15 hours ago
        "card_count_1m": 0,
        "card_count_10m": 0,
        "card_count_1h": 0,
        "card_count_1d": 1,
        "card_count_7d": 2,
        "card_sum_10m": 0,
        "card_sum_1h": 0,
        "card_sum_1d": 40_000,
        "card_sum_7d": 60_000,
        # The device made all four. Payment 4 is exactly 1 minute old, so it just left that window
        "device_count_1m": 0,
        "device_count_10m": 2,
        "device_count_1h": 2,
        "device_count_1d": 3,
        "device_count_7d": 4,
        "device_sum_10m": 300,
        "device_sum_1h": 300,
        "device_sum_1d": 40_300,
        "device_sum_7d": 60_300,
        # Address 2 made the two tests
        "address_count_1m": 0,
        "address_count_10m": 2,
        "address_count_1h": 2,
        "address_count_1d": 2,
        "address_count_7d": 2,
        "address_sum_1h": 300,
        "address_sum_1d": 300,
        # Merchant 1 was paid once, 39 hours ago
        "merchant_count_10m": 0,
        "merchant_count_1h": 0,
        "merchant_count_1d": 0,
        "merchant_sum_1h": 0,
        "merchant_sum_1d": 0,
        "card_history_full": 0,
        "device_history_full": 0,
        "address_history_full": 0,
        # 60,000 against a mean of 30,000 and a largest of 40,000
        "amount_to_card_mean_30d": 2.0,
        "amount_to_card_max_30d": 1.5,
        "card_since_last": 15 * HOUR + 90_000,
        "device_new_for_card": 0,
        "merchant_new_for_card": 0,
        "address_new_for_card": 1,
        "category_new_for_card": 0,
        "card_tiny_share_1h": NO_HISTORY,
        "device_tiny_share_1h": 1.0,
        "card_declines_1d": 0,
        "device_declines_1d": 1,
        "address_declines_1d": 1,
        "device_cards_1d": 2,
        "device_cards_7d": 2,
        "address_cards_1d": 1,
        "address_cards_7d": 1,
        "card_devices_1d": 1,
        "card_devices_7d": 1,
        "card_merchants_1d": 1,
        "card_merchants_7d": 2,
        "device_is_hub": 0,
        "address_is_hub": 0,
        # The table lists no card of this device, and gives a rate for this merchant
        "device_reported_card_share": 0.0,
        "merchant_fraud_rate": 0.004,
    }


def test_no_history_is_not_zero() -> None:
    store = MemoryStore(REGISTRY)
    store.load_device_risk({}, START)
    store.load_merchant_risk({}, START)
    first = features(store, payment(1), START)
    missing = {name for name, value in first.items() if value == NO_HISTORY}
    assert missing == {f.name for f in REGISTRY.features if f.default is NO_HISTORY}
    assert first["card_count_7d"] == 0


def test_a_table_that_never_came_or_is_too_old_did_not_answer() -> None:
    store = MemoryStore(REGISTRY)
    names = "device_reported_card_share", "merchant_fraud_rate"
    row = features(store, payment(1), START)
    assert [row[name] for name in names] == [NO_ANSWER, NO_ANSWER]
    store.load_device_risk({token("dev", 1): 0.25}, START)
    store.load_merchant_risk({token("mer", 1): 0.01}, START)
    row = features(store, payment(2), START + DAY - 1)
    assert [row[name] for name in names] == [0.25, 0.01]
    row = features(store, payment(3), START + DAY)
    assert [row[name] for name in names] == [NO_ANSWER, 0.01]
    row = features(store, payment(4), START + 7 * DAY)
    assert [row[name] for name in names] == [NO_ANSWER, NO_ANSWER]


def test_when_the_store_does_not_answer_only_the_request_is_known() -> None:
    measures = MemoryStore(REGISTRY).measures
    row = measures.record(measures.unanswered(payment(1, 777), START + 5 * HOUR))
    for feature in REGISTRY.features:
        assert (row[feature.name] == NO_ANSWER) == (feature.group != "request")
    assert (row["amount_paise"], row["hour"]) == (777, 5)
    assert not measures.unanswered(payment(1), START).answered


@pytest.mark.parametrize(
    ("window", "size"),
    [("1m", MINUTE), ("10m", 10 * MINUTE), ("1h", HOUR), ("1d", DAY), ("7d", 7 * DAY)],
)
def test_a_payment_leaves_a_window_when_it_is_exactly_that_old(window: str, size: int) -> None:
    for age, inside in ((size - 1, 1), (size, 0)):
        store = MemoryStore(REGISTRY)
        store.observe(payment(1), START)
        assert features(store, payment(2), START + age)[f"card_count_{window}"] == inside


def test_the_30_day_habit_ends_after_exactly_30_days() -> None:
    for age, seen in ((30 * DAY - 1, True), (30 * DAY, False)):
        store = MemoryStore(REGISTRY)
        store.observe(payment(1), START)
        row = features(store, payment(2), START + age)
        assert (row["amount_to_card_mean_30d"] == 1.0) is seen
        assert (row["device_new_for_card"] == NO_HISTORY) is not seen


def test_merchant_counters_are_off_by_less_than_a_minute() -> None:
    # Wherever in its minute a payment falls, it leaves when that minute is 10 minutes old.
    for into_the_minute in (0, MINUTE - 1):
        for now, inside in ((START + 10 * MINUTE - 1, 1), (START + 10 * MINUTE, 0)):
            store = MemoryStore(REGISTRY)
            store.observe(payment(1), START + into_the_minute)
            assert features(store, payment(2), now)["merchant_count_10m"] == inside


def test_the_same_payment_counts_once_and_gets_its_first_answer() -> None:
    store = MemoryStore(REGISTRY)
    first = store.observe(payment(1), START)
    store.observe(payment(2), START + 1)
    again = store.observe(payment(1), START + DAY - 1)
    assert again == first._replace(repeated=True)
    assert features(store, payment(3), START + DAY - 1)["card_count_1d"] == 2


def test_an_answer_is_kept_for_exactly_a_day() -> None:
    store = MemoryStore(REGISTRY)
    store.observe(payment(1), START)
    late = store.observe(payment(1), START + DAY)
    assert not late.repeated
    assert store.sizes["answer"] == 1


def test_one_id_with_other_content_is_refused_and_not_counted() -> None:
    store = MemoryStore(REGISTRY)
    store.observe(payment(1), START)
    for call in (store.observe, store.decline):
        with pytest.raises(PaymentConflictError):
            call(payment(1, 10_001), START + 1)
    row = features(store, payment(2), START + 1)
    assert (row["card_count_1d"], row["card_declines_1d"]) == (1, 0)


def test_a_refusal_counts_once_and_only_for_a_known_payment() -> None:
    store = MemoryStore(REGISTRY)
    with pytest.raises(UnknownPaymentError):
        store.decline(payment(1), START)
    store.observe(payment(1), START)
    store.decline(payment(1), START)
    store.decline(payment(1), START + 1)
    assert features(store, payment(2), START + DAY - 1)["card_declines_1d"] == 1
    assert features(store, payment(3), START + DAY)["card_declines_1d"] == 0
    with pytest.raises(UnknownPaymentError):
        store.decline(payment(1), START + DAY)


def test_the_newest_500_payments_count_and_a_flag_says_so() -> None:
    store = MemoryStore(REGISTRY)
    for number in range(2 * SPARE + 700):
        row = features(store, payment(number, card=number % 9), START + number)
        assert row["device_count_1h"] == min(number, 500)
        assert row["device_sum_1h"] == min(number, 500) * 10_000
        assert row["device_history_full"] == (number >= 500)
        assert row["merchant_count_1h"] == number  # counters have no such limit


def test_memory_stays_within_the_limits() -> None:
    store = MemoryStore(REGISTRY)
    for number in range(10_000):
        store.observe(payment(number, card=number), START + number)
    [history] = store._device.histories.values()
    assert len(history.times) <= 500 + SPARE + 1
    assert len(history.latest[0]) <= 500 + SPARE + 1


def test_every_key_expires() -> None:
    store = MemoryStore(REGISTRY)
    for number in range(50):
        everyone = {name: number for name in ("card", "device", "merchant", "address")}
        store.observe(payment(number, **everyone), START)
    assert set(store.sizes.values()) == {50}
    store.observe(payment(99, card=99, device=99, merchant=99, address=99), START + 31 * DAY)
    assert set(store.sizes.values()) == {1}


def test_a_hub_is_dropped_from_the_links() -> None:
    store = MemoryStore(REGISTRY)
    for card in range(21):
        store.observe(payment(card, card=card), START + card)
    row = features(store, payment(99), START + 99)
    assert row["address_is_hub"] == 1  # 21 cards, and 20 are allowed
    assert row["address_cards_1d"] == row["address_cards_7d"] == NO_HISTORY
    assert row["device_is_hub"] == 0  # a device may have 50
    assert row["device_cards_1d"] == 21
    # A week later the crowd is gone.
    row = features(store, payment(100), START + 99 + 7 * DAY)
    assert (row["address_is_hub"], row["address_cards_7d"]) == (0, 0)


def test_a_hub_gets_no_reported_share() -> None:
    store = MemoryStore(REGISTRY)
    store.load_device_risk({token("dev", 1): 0.5}, START)
    for card in range(51):
        assert features(store, payment(card, card=card), START)["device_reported_card_share"] == 0.5
    row = features(store, payment(99), START)
    assert (row["device_is_hub"], row["device_reported_card_share"]) == (1, NO_HISTORY)


def test_the_caller_must_pass_a_time_that_never_runs_backwards() -> None:
    store = MemoryStore(REGISTRY)
    with pytest.raises(ClockError):
        store.observe(payment(1))
    store.observe(payment(1), START)
    with pytest.raises(ClockError):
        store.observe(payment(2), START - 1)


@pytest.mark.parametrize(
    "changes",
    [
        {"card_id": "crd_short"},
        {"card_id": token("dev", 1)},
        {"device_id": "dev_aaaaaaaaaaaaaaa*"},
        {"merchant_id": "mer_aaaaaaaaaaaaaaaa\n"},
        {"payment_id": 7},
        {"amount_paise": 0},
        {"amount_paise": MAX_PAISE + 1},
        {"amount_paise": 10.0},
        {"amount_paise": True},
        {"card_age_days": -1},
        {"shipping_matches": 1},
        {"category": "weapons"},
        {"channel": "fax"},
    ],
)
def test_an_invalid_payment_is_refused_and_not_recorded(changes: dict[str, Any]) -> None:
    store = MemoryStore(REGISTRY)
    with pytest.raises(InvalidPaymentError) as error:
        store.observe(payment(1, **changes), START)
    assert "weapons" not in str(error.value)
    assert set(store.sizes.values()) == {0}


# Random histories. Gaps often land exactly on the edge of a window, and many are zero.
GAPS = st.one_of(
    st.sampled_from([0, 0, 1, MINUTE - 1, MINUTE, 10 * MINUTE, HOUR, DAY, 7 * DAY, 30 * DAY]),
    st.integers(0, 40 * DAY),
)
STEPS = st.lists(
    st.tuples(
        GAPS,
        st.integers(1, MAX_PAISE),
        st.sampled_from([1, 2, 3, 4]),  # card
        st.sampled_from([1, 1, 2]),  # device
        st.sampled_from([1, 2]),  # merchant
        st.sampled_from([1, 1, 1, 2]),  # address
        st.sampled_from(["grocery", "food"]),
        st.booleans(),  # refused
    ),
    max_size=40,
)


@settings(max_examples=150, deadline=None)
@given(STEPS, st.integers(0, DAY))
def test_every_window_matches_a_simple_count(steps: list[tuple[int, ...]], start: int) -> None:
    store, reference = MemoryStore(SMALL), Reference(SMALL)
    now = START + start
    for number, (gap, amount, card, device, merchant, address, category, refused) in enumerate(
        steps
    ):
        now += gap
        links = {"card": card, "device": device, "merchant": merchant, "address": address}
        one = payment(number, amount, category=category, **links)
        found, wanted = features(store, one, now), reference.observe(one, now)
        compared = {name: value for name, value in found.items() if name in wanted}
        assert len(compared) == 55
        assert compared == pytest.approx({name: wanted[name] for name in compared}, rel=1e-9)
        if refused:
            store.decline(one, now)
            reference.decline(one, now)


# Nothing gives the time or an ID away.


def replay(change: Callable[[int, Payment], tuple[int, Payment]]) -> list[tuple[Value, ...]]:
    store = MemoryStore(REGISTRY)
    found = []
    for number in range(300):
        links = {
            "card": number % 7,
            "device": number % 5,
            "merchant": number % 3,
            "address": number % 4,
        }
        one = payment(number, 1_000 + number, **links)
        at, one = change(START + number * 5 * HOUR, one)
        if number % 24 == 0:
            store.load_device_risk({}, at)
            store.load_merchant_risk({}, at)
        found.append(store.observe(one, at).values)
    return found


def test_no_feature_is_the_time_or_the_day_number() -> None:
    """The same story some weeks later gives the same features, so none can tell the date."""
    base = replay(lambda at, one: (at, one))
    for weeks in (1, 11, 12 * 52):
        assert replay(lambda at, one, w=weeks: (at + w * 7 * DAY, one)) == base  # type: ignore[misc]


def test_no_feature_is_an_id() -> None:
    """New names for every card, device, merchant and address change nothing."""

    def rename(at: int, one: Payment) -> tuple[int, Payment]:
        names = {
            field: value[:4] + value[4:].translate(str.maketrans("abcdefgh", "hgfedcba"))
            for field, value in one._asdict().items()
            if field.endswith("_id")
        }
        return at, one._replace(**names)

    assert replay(rename) == replay(lambda at, one: (at, one))
