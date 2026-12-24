"""The hand-written rules: points add up, missing values never fit, and both ways agree."""

from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from engine.features.registry import load_registry
from engine.rules import Condition, RuleBook, Rules, TunedRules, load_rule_book

REGISTRY = load_registry()
BOOK = load_rule_book()
HAND = {rule.name: rule.points for rule in BOOK.rules}
RULES = Rules(BOOK, TunedRules(points=HAND, hold=30, block=60), REGISTRY)


def payment(**values: float) -> list[float]:
    """Return a harmless online payment, except for the given features."""
    harmless = {"hour": 15, "shipping_matches": 1}
    return [{**harmless, **values}.get(name, 0) for name in REGISTRY.names]


def test_points_of_the_rules_that_fit_are_added() -> None:
    assert RULES.score(payment()) == 0
    assert RULES.decide(payment()) == "approve"
    shared = payment(device_cards_1d=4)
    assert (RULES.score(shared), RULES.decide(shared)) == (30, "review")
    crowd = payment(device_cards_1d=4, device_cards_7d=8)
    assert (RULES.score(crowd), RULES.decide(crowd)) == (60, "block")
    assert RULES.score(payment(device_cards_1d=3)) == 0


def test_every_condition_must_hold() -> None:
    assert RULES.score(payment(amount_to_card_mean_30d=2.5)) == 0
    assert RULES.score(payment(amount_to_card_mean_30d=2.5, device_new_for_card=1)) == 35


@pytest.mark.parametrize("missing", [-1, -2])
def test_a_missing_value_never_fits_even_at_most(missing: int) -> None:
    assert RULES.score(payment(hour=missing, shipping_matches=missing)) == 0
    assert RULES.score(payment(hour=5)) == HAND["night"]


def test_a_choice_is_compared_by_its_name() -> None:
    shop = REGISTRY.settings.channels.index("shop")
    assert RULES.score(payment(channel=shop)) == HAND["paid_in_a_shop"]


@given(st.lists(st.sampled_from([-2, -1, 0, 1, 2, 3, 5, 8, 2_000_000]), min_size=63, max_size=63))
def test_one_payment_and_a_table_agree(values: list[int]) -> None:
    row = (values * 2)[: len(REGISTRY.names)]
    table = np.array([row, row], dtype=np.float32)
    assert RULES.scores(table).tolist() == [RULES.score(row)] * 2


def test_the_book_has_10_to_15_rules_and_three_about_refusals() -> None:
    first = BOOK.without_refusals()
    assert 10 <= len(first.rules) <= 15
    assert len(BOOK.rules) - len(first.rules) == 3
    assert set(BOOK.features) <= set(REGISTRY.names)


def test_exactly_the_rules_about_refusals_are_marked() -> None:
    for rule in BOOK.rules:
        looks = any(REGISTRY.by_name[one.feature].measure == "declines" for one in rule.when)
        assert looks == rule.after_refusals, rule.name


@pytest.mark.parametrize(
    "change",
    [
        {"points": 7},  # not a step of 5
        {"points": 90},  # outside the range
        {"when": [{"feature": "hour"}]},
        {"when": [{"feature": "hour", "at_least": 1.0, "at_most": 2.0}]},
        {"when": []},
        {"extra": 1},
    ],
)
def test_mistakes_in_a_rule_are_refused(change: dict[str, Any]) -> None:
    rule = {"name": "a", "when": [{"feature": "hour", "at_most": 5.0}], "points": 5}
    good = {"point_step": 5, "last_resort": "approve", "rules": [{**rule, "range": [0, 60]}]}
    RuleBook.model_validate(good)
    with pytest.raises(ValidationError):
        RuleBook.model_validate({**good, "rules": [{**rule, "range": [0, 60], **change}]})
    with pytest.raises(ValidationError):
        RuleBook.model_validate({**good, "rules": good["rules"] * 2})  # type: ignore[operator]


def test_wrong_tuning_is_refused() -> None:
    with pytest.raises(ValidationError):
        TunedRules(points=HAND, hold=61, block=60)
    with pytest.raises(ValueError, match="other rules"):
        Rules(BOOK, TunedRules(points={"night": 5}, hold=1, block=2), REGISTRY)
    unknown = BOOK.rules[0].model_copy(
        update={"when": (Condition(feature="not_a_feature", at_least=1.0),)}
    )
    book = BOOK.model_copy(update={"rules": (unknown,)})
    with pytest.raises(ValueError, match="not a feature"):
        Rules(book, TunedRules(points={"device_shared": 5}, hold=1, block=2), REGISTRY)
