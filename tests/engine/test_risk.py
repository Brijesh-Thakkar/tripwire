"""The label job uses only reports that have arrived (ML-4), worked out by hand."""

import numpy as np
import pytest

from engine.features.registry import load_registry
from engine.features.risk import FraudReport, RiskJob
from engine.features.values import DAY, HOUR
from tests.engine.payments import payment, token

DEVICE, MERCHANT = token("dev", 1), token("mer", 1)


def job(payments: int = 4) -> RiskJob:
    """Four cards pay once each, an hour apart, on one device at one merchant."""
    one = RiskJob(load_registry())
    for number in range(payments):
        one.paid(payment(number, card=number), number * HOUR)
    return one


def report(number: int, known_at: int, is_fraud: bool = True) -> FraudReport:
    return FraudReport(token("pay", number), is_fraud, known_at)


def test_the_share_of_reported_cards() -> None:
    one = job()
    assert one.device_shares(4 * HOUR) == {}
    one.reported([report(0, 5 * HOUR), report(1, 6 * HOUR)])
    assert one.device_shares(6 * HOUR) == {DEVICE: 0.5}


def test_a_report_counts_only_once_it_has_arrived() -> None:
    one = job()
    one.reported([report(0, 5 * HOUR)])
    assert one.device_shares(5 * HOUR - 1) == {}
    assert one.merchant_rates(5 * HOUR - 1) == {MERCHANT: 0.0}
    assert one.device_shares(5 * HOUR) == {DEVICE: 0.25}


def test_an_overturned_report_no_longer_counts() -> None:
    one = job()
    one.reported([report(0, 5 * HOUR), report(0, 9 * HOUR, is_fraud=False)])
    assert one.device_shares(8 * HOUR) == {DEVICE: 0.25}
    assert one.device_shares(9 * HOUR) == {}


def test_only_cards_of_the_last_30_days_count() -> None:
    one = job()
    one.reported([report(0, 5 * HOUR), report(3, 5 * HOUR)])
    assert one.device_shares(30 * DAY - 1) == {DEVICE: 0.5}
    assert one.device_shares(30 * DAY) == {DEVICE: pytest.approx(1 / 3)}  # card 0 has left
    assert one.device_shares(30 * DAY + 3 * HOUR) == {}


def by_hand(paid: list[tuple[int, int, int]], known: set[int], now: int) -> dict[str, float]:
    """The same share, by looking through every device and every payment."""
    recent = [(card, device) for at, card, device in paid if now - 30 * DAY < at]
    bad = {
        card for number, (at, card, _) in enumerate(paid) if number in known and at > now - 90 * DAY
    }
    found = {}
    for device in {device for _, device in recent}:
        cards = {card for card, other in recent if other == device}
        if cards & bad:
            found[token("dev", device)] = len(cards & bad) / len(cards)
    return found


def rates_by_hand(
    paid: list[tuple[int, int, int]], known: set[int], now: int, prior: int
) -> dict[str, float]:
    """The same rates, by counting every payment."""
    recent = [(n, device) for n, (at, _, device) in enumerate(paid) if at > now - 90 * DAY]
    average = sum(n in known for n, _ in recent) / len(recent)
    found = {}
    for merchant in {merchant for _, merchant in recent}:
        mine = [n in known for n, other in recent if other == merchant]
        found[token("mer", merchant)] = (sum(mine) + prior * average) / (len(mine) + prior)
    return found


def test_both_risks_agree_with_a_search_through_everything() -> None:
    rng = np.random.default_rng(8)
    one, paid, known = RiskJob(load_registry()), list[tuple[int, int, int]](), set[int]()
    filled = 0
    for day in range(200):
        for _ in range(5):
            card, device = int(rng.integers(40)), int(rng.integers(25))
            one.paid(payment(len(paid), card=card, device=device, merchant=device), day * DAY)
            paid.append((day * DAY, card, device))
        if rng.random() < 0.3:
            number = len(paid) - 1 - int(rng.integers(min(len(paid), 100)))
            one.reported([report(number, day * DAY)])
            known.add(number)
        shares = one.device_shares(day * DAY + HOUR)
        assert shares == by_hand(paid, known, day * DAY + HOUR)
        rates = one.merchant_rates(day * DAY + HOUR)
        prior = load_registry().settings.merchant_prior_payments
        assert rates == rates_by_hand(paid, known, day * DAY + HOUR, prior)
        filled += bool(shares)
    assert filled > 100


def test_a_small_merchant_stays_near_the_average() -> None:
    one = RiskJob(load_registry())
    for number in range(800):
        one.paid(payment(number, merchant=1), 0)
    for number in range(800, 1_000):
        one.paid(payment(number, merchant=2), 0)
    one.reported([report(number, HOUR) for number in range(800, 810)])
    # The average is 10 in 1,000. Merchant 2 has 10 in 200, so it is pulled halfway: 6 in 200.
    assert one.merchant_rates(HOUR) == {
        MERCHANT: pytest.approx((0 + 200 * 0.01) / 1_000),
        token("mer", 2): pytest.approx((10 + 200 * 0.01) / 400),
    }


def test_old_payments_are_forgotten() -> None:
    one = job()
    one.reported([report(0, HOUR)])
    assert set(one.merchant_rates(90 * DAY - 1)) == {MERCHANT}
    assert one.merchant_rates(90 * DAY + 3 * HOUR) == {}
    assert one.device_shares(90 * DAY + 3 * HOUR) == {}
    assert (
        not one._payments
        and not one._fraud
        and not one._last_used
        and not one._devices
        and not one._counts
    )
    one.reported([report(0, 91 * DAY)])  # a report about a forgotten payment
    assert one.device_shares(91 * DAY) == {}
