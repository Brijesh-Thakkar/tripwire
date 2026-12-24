"""One payment in the live engine: hard rules, then the best model that still works, then limits.

    everything works                    the main model and D3, as in the evaluation
    no live windows (Valkey)            the backup model, and the limits of a fallback
    no model, or a bad number from it   the tuned rules (D0), and the limits of a fallback

Nothing here reads a clock, a file or a network, so tests and simulations use the same code.
"""

import hashlib
import json
from typing import NamedTuple

from engine.decisions.engine import DecisionEngine
from engine.decisions.hard_rules import CardFacts, HardRules
from engine.decisions.policy import Decision
from engine.economics import Economics
from engine.fallback import WEAKER, Fallback, FallbackLimits, Tightener
from engine.features.measures import Measures, Observation
from engine.features.payment import Payment
from engine.features.registry import Registry
from engine.features.values import DAY, MINUTE
from engine.rules import Rules
from engine.serving import Live


class Decided(NamedTuple):
    decision: Decision
    fallbacks: tuple[Fallback, ...]


class LiveEngine:
    def __init__(
        self,
        live: Live | None,
        spare_rules: Rules,
        hard_rules: HardRules,
        economics: Economics,
        limits: FallbackLimits,
        registry: Registry,
    ) -> None:
        """`spare_rules` and `economics` are used only if the bundle did not load."""
        self.live = live
        self.economics = live.policy.settings.economics if live else economics
        self.slots = self.economics.reviews_per_day
        self.measures = Measures(registry)
        self._hard = hard_rules
        self._offset = registry.settings.utc_offset_minutes * MINUTE
        self._rules = live.rules if live else spare_rules
        self._rules_version = _version(self._rules)
        self._tightener = Tightener(limits)
        self._main = self._backup = None
        if live:
            settings, top = live.policy.settings, live.policy.reasons
            self._main = DecisionEngine(live.models.main, settings, registry, top)
            self._backup = DecisionEngine(live.models.backup, settings, registry, top)

    def day_of(self, at_ms: int) -> tuple[int, int]:
        """Return the number of the Indian day, and the milliseconds since its midnight."""
        return divmod(at_ms + self._offset, DAY)

    def hard_rule(self, payment: Payment, facts: CardFacts, at_ms: int) -> Decision | None:
        """Return the refusal of the first hard rule that fits. No model or window is asked."""
        rule = self._hard.check(payment, at_ms, facts)
        if rule is None:
            return None
        _, day_ms = self.day_of(at_ms)
        if self._main:
            return self._main.refuse(payment, rule, at_ms, 0, day_ms)
        return self._without_model(payment, at_ms, (), "block", rule.name, (rule.reason,), 0)

    def decide(self, payment: Payment, found: Observation, taken: int) -> Decided:
        """Decide from the features. `taken` is the number of review slots used today."""
        _, day_ms = self.day_of(found.at_ms)
        engine = self._main if found.answered else self._backup
        if not found.answered:
            taken = self.slots  # nobody knows how many are left, so there is none
        missing: tuple[Fallback, ...] = () if found.answered else ("valkey",)
        if engine:
            try:
                return Decided(engine.decide(payment, found, taken, day_ms), missing)
            except Exception:  # noqa: BLE001, S110 - whatever is wrong with a model, the rules decide
                pass
        values = tuple(float(value) for value in found.values)
        fits = [
            f"The rule {name.replace('_', ' ')} fits"
            for name, fit in zip(self._rules.book.names, self._rules.fitting(values), strict=True)
            if fit
        ]
        by_rules = self._without_model(
            payment, found.at_ms, values, self._rules.decide(values), "rules", tuple(fits), taken
        )
        return Decided(by_rules, (*missing, "model"))

    def limit(self, decided: Decided, now_ms: int) -> Decision:
        """Apply the limits of a fallback, if this is one. `now_ms` never runs backwards."""
        if not WEAKER.intersection(decided.fallbacks):
            return decided.decision
        return self._tightener.tighten(decided.decision, "alone" in decided.fallbacks, now_ms)

    def _without_model(
        self,
        payment: Payment,
        at_ms: int,
        values: tuple[float, ...],
        action: str,
        decided_by: str,
        reasons: tuple[str, ...],
        taken: int,
    ) -> Decision:
        return Decision(
            payment_id=payment.payment_id,
            at_ms=at_ms,
            action="block" if action == "block" else "review" if action == "review" else "approve",
            if_unanswered="approve" if action == "approve" else "block",
            decided_by=decided_by,
            model_p=None,
            p=None,
            costs=None,
            slot_price=None,
            slots_taken=taken,
            day_ms=self.day_of(at_ms)[1],
            amount_paise=payment.amount_paise,
            refusals=0,
            chance=None,
            policy_version=self._rules_version,
            model_version=self._rules_version,
            values=values,
            reasons=reasons,
        )


def _version(rules: Rules) -> str:
    content = [rules.book.model_dump(mode="json"), rules.tuned.model_dump(mode="json")]
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:16]
