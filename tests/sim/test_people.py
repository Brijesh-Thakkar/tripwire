import math

import numpy as np
import pytest

from sim.clock import DAY
from sim.people import Card, Group, build_cards, build_groups
from sim.streams import Streams
from tests.sim.worlds import small

CONFIG = small(6_000, 120)


@pytest.fixture(scope="module")
def groups() -> tuple[list[Group], list[Group]]:
    return build_groups(CONFIG, Streams(1))


@pytest.fixture(scope="module")
def cards(groups: tuple[list[Group], list[Group]]) -> tuple[Card, ...]:
    return build_cards(CONFIG, Streams(1), *groups)


def close(count: int, total: int, share: float) -> bool:
    """Within four standard errors, which chance alone breaks about once in 16,000 times."""
    return abs(count / total - share) <= 4 * math.sqrt(share * (1 - share) / total)


def test_nobody_is_in_two_groups(groups: tuple[list[Group], list[Group]]) -> None:
    members = [card for kind in groups for group in kind for card in group.cards]
    assert len(members) == len(set(members))
    assert set(members) <= set(range(6_000))


def test_group_sizes(groups: tuple[list[Group], list[Group]]) -> None:
    hostels, households = groups
    assert len(hostels) == 2
    assert all(150 <= len(hostel.cards) <= 200 for hostel in hostels)
    assert {len(home.cards) for home in households} == {2, 3, 4}
    # The last family can add up to three cards more than needed.
    assert 900 <= sum(len(home.cards) for home in households) <= 903


def test_people_who_live_together_share_a_city(
    groups: tuple[list[Group], list[Group]], cards: tuple[Card, ...]
) -> None:
    hostels, households = groups
    for number, group in enumerate(hostels):
        assert all((cards[n].hostel, cards[n].city) == (number, group.city) for n in group.cards)
    for number, group in enumerate(households):
        assert all((cards[n].household, cards[n].city) == (number, group.city) for n in group.cards)
    assert sum(card.hostel is not None for card in cards) == sum(len(h.cards) for h in hostels)


def test_new_cards_start_during_the_world(cards: tuple[Card, ...]) -> None:
    new = [card.opened_ms for card in cards if card.is_new]
    assert close(len(new), len(cards), 0.12)
    assert max(new) < 120 * DAY
    # Evenly spread, so the mean is the middle. The standard error is 120 / sqrt(12 n) days.
    assert abs(np.mean(new) / DAY - 60) < 4 * 120 / math.sqrt(12 * len(new))
    assert all(-3_650 * DAY <= card.opened_ms <= -DAY for card in cards if not card.is_new)


def test_limits_leave_room_and_are_whole_steps(cards: tuple[Card, ...]) -> None:
    for card in cards:
        assert card.limit_paise % 100_000 == 0
        assert card.limit_paise <= CONFIG.amounts.max_paise
        assert card.limit_paise >= min(60 * card.usual_paise - 60, CONFIG.amounts.max_paise)


def test_activity_is_very_uneven(cards: tuple[Card, ...]) -> None:
    rates = np.array([card.sessions_per_day for card in cards])
    assert np.median(rates) * 30 < 12  # many pay a few times a month
    assert 0.005 < np.mean(rates > 2) < 0.10  # a few pay several times a day
    assert rates.max() <= CONFIG.activity.max_per_day


def test_city_and_age_barely_matter(cards: tuple[Card, ...]) -> None:
    for group in ("city", "age_band"):
        values = {getattr(card, group) for card in cards}
        medians = [
            np.median([c.amount_factor for c in cards if getattr(c, group) == v]) for v in values
        ]
        assert max(medians) / min(medians) < 1.4


def test_one_card_does_not_depend_on_the_others(cards: tuple[Card, ...]) -> None:
    fewer = small(600, 120, {"world": {"payments_per_day": 400}})
    alone = build_cards(fewer, Streams(1), [], [])
    loner = next(card for card in cards if card.hostel is None and card.household is None)
    assert alone[loner.number] == loner
