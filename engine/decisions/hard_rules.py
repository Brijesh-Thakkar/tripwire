"""The hard rules: few, before the model, and each with an owner and an end (DEC-3)."""

import datetime
from pathlib import Path
from typing import Annotated, Literal, NamedTuple, Self

import yaml
from pydantic import Field, model_validator

from engine.features.payment import InvalidPaymentError, Payment
from engine.features.registry import Registry
from engine.features.values import MINUTE
from engine.strict import Strict

HARD_RULES = Path(__file__).resolve().parents[2] / "config" / "hard-rules.yaml"
Name = Literal["card_reported_stolen", "above_card_limit", "invalid_data"]
Words = Annotated[str, Field(min_length=5)]


class HardRule(Strict):
    name: Name
    owner: Words
    reason: Words
    expires: datetime.date


class HardRuleList(Strict):
    rules: Annotated[tuple[HardRule, ...], Field(min_length=1, max_length=5, strict=False)]

    @model_validator(mode="after")
    def _once(self) -> Self:
        if len({rule.name for rule in self.rules}) != len(self.rules):
            raise ValueError("two hard rules have the same name")
        return self


class CardFacts(NamedTuple):
    """What the bank knows about a card besides its payments."""

    reported_stolen: bool = False
    limit_paise: int | None = None  # None: not known


NOTHING_KNOWN = CardFacts()


def load_hard_rules(path: Path = HARD_RULES) -> HardRuleList:
    return HardRuleList.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


class HardRules:
    def __init__(self, listed: HardRuleList, registry: Registry) -> None:
        self._rules = {rule.name: rule for rule in listed.rules}
        self._categories = set(registry.settings.categories)
        self._channels = set(registry.settings.channels)
        self._offset = registry.settings.utc_offset_minutes * MINUTE

    def _works(self, name: Name, at_ms: int) -> HardRule | None:
        """Return the rule if it has not expired. It still works on its last day, in India."""
        rule = self._rules.get(name)
        if rule is None:
            return None
        seconds = (at_ms + self._offset) // 1_000
        today = datetime.datetime.fromtimestamp(seconds, tz=datetime.UTC).date()
        return rule if today <= rule.expires else None

    def check(
        self, payment: Payment, at_ms: int, facts: CardFacts = NOTHING_KNOWN
    ) -> HardRule | None:
        """Return the first hard rule that refuses this payment, or None."""
        if facts.reported_stolen and (rule := self._works("card_reported_stolen", at_ms)):
            return rule
        over = facts.limit_paise is not None and payment.amount_paise > facts.limit_paise
        if over and (rule := self._works("above_card_limit", at_ms)):
            return rule
        return None

    def invalid(self, problem: InvalidPaymentError, at_ms: int) -> HardRule:
        """Return the rule for a payment that the feature store refused to read.

        If the rule has expired the error goes on: a broken payment is never scored.
        """
        if rule := self._works("invalid_data", at_ms):
            return rule
        raise problem
