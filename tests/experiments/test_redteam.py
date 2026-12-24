"""The red-team attacker keeps to its limits and learns only from approve or decline."""

import numpy as np

from experiments.redteam import WAYS, Attacker, StolenCard
from sim.clock import DAY, HOUR

SHOPS = [("mer_a", "games"), ("mer_b", "travel")]


def attacker(number: int = 1, limit: int = 5_000_000) -> Attacker:
    cards = [StolenCard(f"crd_{n}", 400, limit) for n in range(10)]
    return Attacker(number, cards, SHOPS, ["net_crowd"], HOUR, 13 * DAY)


def play(one: Attacker, highest: int) -> list[int]:
    """Let it meet a bank that approves everything up to one amount."""
    amounts = []
    while not one.done:
        payment = one.pay(one.next_ms)
        amounts.append(payment.amount_paise)
        one.learn(payment.amount_paise, payment.amount_paise <= highest, payment.time_ms)
    return amounts


def test_it_stops_after_500_tries_and_never_goes_over_a_limit() -> None:
    one = attacker(limit=300_000)
    play(one, 100_000)
    assert 0 < one.tries <= 500 and len(one.stolen) <= 10
    assert max(one.stolen) <= 300_000


def test_it_finds_the_highest_amount_that_passes() -> None:
    one = attacker()
    amounts = play(one, 200_000)
    assert one.tries >= 300
    passed = [paise for paise in amounts if paise <= 200_000]
    assert np.mean(passed[-50:]) > 80_000 and sum(one.stolen) == sum(passed)


def test_a_bank_that_refuses_everything_loses_nothing() -> None:
    one = attacker()
    play(one, 0)
    assert sum(one.stolen) == 0 and one.declined == one.tries


def test_the_same_number_brings_the_same_attack() -> None:
    assert play(attacker(2), 150_000) == play(attacker(2), 150_000)
    assert play(attacker(2), 150_000) != play(attacker(3), 150_000)


def test_it_changes_only_what_a_fraudster_controls() -> None:
    one = attacker()
    first = one.pay(HOUR)
    one.learn(first.amount_paise, False, HOUR)
    other = one.pay(one.next_ms)
    fixed = ("card_id", "card_age_days", "age_band", "email_domain_id", "city_tier", "channel")
    assert all(getattr(first, name) == getattr(other, name) for name in fixed)
    assert len(set(WAYS)) == 32
