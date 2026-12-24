"""Hard rules are few, come first, and end on their day (DEC-3)."""

import datetime

import pytest
from pydantic import ValidationError

from engine.decisions.hard_rules import CardFacts, HardRuleList, HardRules, load_hard_rules
from engine.features.payment import InvalidPaymentError
from engine.features.registry import load_registry
from tests.engine.payments import payment as make

LISTED = load_hard_rules()
RULES = HardRules(LISTED, load_registry())
INDIA = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def at(*moment: int) -> int:
    return int(datetime.datetime(*moment, tzinfo=INDIA).timestamp() * 1_000)  # type: ignore[arg-type, misc]


NOW = at(2026, 12, 23)


def test_each_rule_has_an_owner_a_reason_and_an_end() -> None:
    assert {rule.name for rule in LISTED.rules} == {
        "card_reported_stolen",
        "above_card_limit",
        "invalid_data",
    }
    assert all(rule.owner and rule.reason and rule.expires for rule in LISTED.rules)
    with pytest.raises(ValidationError):
        HardRuleList(rules=(LISTED.rules[0], LISTED.rules[0]))


def test_a_stolen_card_and_an_amount_above_the_limit_are_refused() -> None:
    payment = make(1, 50_000)
    assert RULES.check(payment, NOW) is None
    stolen = RULES.check(payment, NOW, CardFacts(reported_stolen=True))
    assert stolen is not None and stolen.name == "card_reported_stolen"
    assert RULES.check(payment, NOW, CardFacts(limit_paise=50_000)) is None
    over = RULES.check(payment, NOW, CardFacts(limit_paise=49_999))
    assert over is not None and over.name == "above_card_limit"


def test_a_rule_works_through_its_last_day_in_india() -> None:
    payment, stolen = make(1), CardFacts(reported_stolen=True)
    assert RULES.check(payment, at(2027, 12, 31, 23, 59), stolen) is not None
    assert RULES.check(payment, at(2028, 1, 1), stolen) is None


def test_invalid_data_is_refused_and_never_scored() -> None:
    problem = InvalidPaymentError("expected a pay_ token")
    assert RULES.invalid(problem, NOW).name == "invalid_data"
    with pytest.raises(InvalidPaymentError):
        RULES.invalid(problem, at(2028, 1, 1))
