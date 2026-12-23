"""Turns what a store returns into feature values. Both stores share this code.

A store only counts, adds and remembers. Every division and every "no history" is decided here, so
the two stores cannot disagree about one.
"""

from collections.abc import Callable, Sequence
from typing import NamedTuple

from engine.features.payment import InvalidPaymentError, Payment, check
from engine.features.registry import Feature, Registry, Slot
from engine.features.values import DAY, HOUR, MINUTE, Missing, Value

NO_HISTORY, NO_ANSWER = Missing.NO_HISTORY, Missing.NO_ANSWER
THURSDAY = 3  # 1 January 1970, counted from Monday


class Raw(NamedTuple):
    """What a store returns for one payment: whole numbers, in the order of the registry's plan.

    A risk is a share, or NO_HISTORY if the job's table does not list it, or NO_ANSWER if the
    table is missing or too old.
    """

    at_ms: int  # when the payment was recorded, by the store's clock
    numbers: Sequence[int]
    device_risk: float
    merchant_risk: float


class Observation(NamedTuple):
    """The features of one payment, exactly as the decision sees them (FEAT-5)."""

    payment_id: str
    at_ms: int
    values: tuple[Value, ...]  # in the order of the registry
    answered: bool = True  # False if the store did not answer
    repeated: bool = False  # True if this payment was seen before, and this is its first answer


Rule = Callable[[Payment, Raw], Value]


class Measures:
    """The features of a registry, ready to compute."""

    def __init__(self, registry: Registry) -> None:
        self.registry = registry
        self._slots = registry.plan.slots
        settings = registry.settings
        self._categories = {name: place for place, name in enumerate(settings.categories)}
        self._channels = {name: place for place, name in enumerate(settings.channels)}
        self._offset = settings.utc_offset_minutes * MINUTE
        self._rules = tuple(self._rule(feature) for feature in registry.features)
        self._from_store = tuple(feature.group != "request" for feature in registry.features)

    def check(self, payment: Payment) -> None:
        """Refuse a payment that breaks a rule, before anything is recorded."""
        check(payment)
        if payment.category not in self._categories or payment.channel not in self._channels:
            raise InvalidPaymentError("unknown category or channel")

    def observe(self, payment: Payment, raw: Raw, repeated: bool = False) -> Observation:
        values = tuple([rule(payment, raw) for rule in self._rules])
        return Observation(payment.payment_id, raw.at_ms, values, True, repeated)

    def unanswered(self, payment: Payment, at_ms: int) -> Observation:
        """Return the features when the store did not answer. The payment itself is still known."""
        raw = Raw(at_ms, (), NO_ANSWER, NO_ANSWER)
        values = tuple(
            NO_ANSWER if from_store else rule(payment, raw)
            for rule, from_store in zip(self._rules, self._from_store, strict=True)
        )
        return Observation(payment.payment_id, at_ms, values, answered=False)

    def record(self, observation: Observation) -> dict[str, float]:
        """Return the values by name, ready to save. Missing values keep their own numbers."""
        pairs = zip(self.registry.names, observation.values, strict=True)
        return {name: int(v) if isinstance(v, Missing) else v for name, v in pairs}

    def _rule(self, feature: Feature) -> Rule:
        if feature.group == "request":
            return self._request(feature.measure)
        of, window = feature.of or "", feature.window or 0
        match feature.measure:
            case "count" | "sum" | "declines":
                return self._number((of, feature.measure, window))
            case "full":
                return self._number((of, "full"))
            case "amount_to_mean":
                return self._amount_to_mean(of, window)
            case "amount_to_max":
                return self._amount_to_max(of)
            case "since_last":
                return self._since_last(of)
            case "unseen":
                return self._unseen(of, feature.other or "")
            case "tiny_share":
                return self._tiny_share(of, window)
            case "distinct":
                return self._distinct(of, feature.other or "", window)
            case "hub":
                return self._hub(of, feature.other or "")
            case "reported_share":
                return self._reported_share(of, feature.other or "")
            case _:
                return lambda payment, raw: raw.merchant_risk

    def _request(self, measure: str) -> Rule:
        offset, categories, channels = self._offset, self._categories, self._channels
        new_card_days = self.registry.settings.new_card_days
        rules: dict[str, Rule] = {
            "amount": lambda payment, raw: payment.amount_paise,
            "hour": lambda payment, raw: (raw.at_ms + offset) % DAY // HOUR,
            "weekday": lambda payment, raw: ((raw.at_ms + offset) // DAY + THURSDAY) % 7,
            "category": lambda payment, raw: categories[payment.category],
            "channel": lambda payment, raw: channels[payment.channel],
            "shipping_match": lambda payment, raw: int(payment.shipping_matches),
            "card_age": lambda payment, raw: payment.card_age_days,
            "new_card": lambda payment, raw: int(payment.card_age_days < new_card_days),
        }
        return rules[measure]

    # Each rule looks its places up once, here, and not again for every payment.

    def _number(self, slot: Slot) -> Rule:
        place = self._slots[slot]
        return lambda payment, raw: raw.numbers[place]

    def _amount_to_mean(self, of: str, window: int) -> Rule:
        count, total = self._slots[of, "count", window], self._slots[of, "sum", window]

        def rule(payment: Payment, raw: Raw) -> Value:
            numbers = raw.numbers
            if not numbers[count]:
                return NO_HISTORY
            return payment.amount_paise * numbers[count] / numbers[total]

        return rule

    def _amount_to_max(self, of: str) -> Rule:
        largest = self._slots[of, "largest"]

        def rule(payment: Payment, raw: Raw) -> Value:
            most = raw.numbers[largest]
            return payment.amount_paise / most if most else NO_HISTORY

        return rule

    def _since_last(self, of: str) -> Rule:
        last = self._slots[of, "last"]

        def rule(payment: Payment, raw: Raw) -> Value:
            time = raw.numbers[last]
            # The server's clock can step back a little. A payment is never from the future.
            return max(raw.at_ms - time, 0) if time >= 0 else NO_HISTORY

        return rule

    def _unseen(self, of: str, other: str) -> Rule:
        last, seen = self._slots[of, "last"], self._slots[of, "seen", other]

        def rule(payment: Payment, raw: Raw) -> Value:
            # On a card's first payment everything is new, which says nothing.
            return 1 - raw.numbers[seen] if raw.numbers[last] >= 0 else NO_HISTORY

        return rule

    def _tiny_share(self, of: str, window: int) -> Rule:
        count, tiny = self._slots[of, "count", window], self._slots[of, "tiny", window]

        def rule(payment: Payment, raw: Raw) -> Value:
            total = raw.numbers[count]
            return raw.numbers[tiny] / total if total else NO_HISTORY

        return rule

    def _is_hub(self, of: str, other: str) -> Callable[[Raw], bool]:
        """Say whether more is linked than the limit, in the window that decides about hubs."""
        if of == "card":
            return lambda raw: False
        links = self._slots[of, "distinct", other, self.registry.settings.hubs.window]
        limit = self.registry.hub_limit(of)
        return lambda raw: raw.numbers[links] > limit

    def _distinct(self, of: str, other: str, window: int) -> Rule:
        place, is_hub = self._slots[of, "distinct", other, window], self._is_hub(of, other)
        return lambda payment, raw: NO_HISTORY if is_hub(raw) else raw.numbers[place]

    def _hub(self, of: str, other: str) -> Rule:
        is_hub = self._is_hub(of, other)
        return lambda payment, raw: int(is_hub(raw))

    def _reported_share(self, of: str, other: str) -> Rule:
        last, is_hub = self._slots[of, "last"], self._is_hub(of, other)

        def rule(payment: Payment, raw: Raw) -> Value:
            risk = raw.device_risk
            if risk == NO_ANSWER:
                return NO_ANSWER
            if is_hub(raw):
                return NO_HISTORY
            if risk == NO_HISTORY and raw.numbers[last] >= 0:
                return 0.0  # the job lists only devices with a reported card
            return risk

        return rule
