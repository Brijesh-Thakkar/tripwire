"""Puts the pieces of one decision together: hard rules, model, refusals, costs and reasons."""

import hashlib
import json
from collections.abc import Sequence

from engine.decisions.caution import refusals
from engine.decisions.hard_rules import HardRule
from engine.decisions.policy import Decision, PolicySettings, decide
from engine.features.measures import Observation
from engine.features.payment import Payment
from engine.features.registry import Registry
from engine.scoring.explain import explain
from engine.scoring.model import Model


class ReplayError(Exception):
    """The decision was made with another model or policy than the ones given."""


def model_version(model: Model) -> str:
    """Return a name that changes with the trees, the features or the calibration."""
    digest = hashlib.sha256(json.dumps([model.inputs.features, model.inputs.increasing]).encode())
    for part in model.parts:
        digest.update(bytes(part.booster.save_raw("ubj")) + str(part.sample_rate).encode())
    digest.update(model.calibration.model_dump_json().encode())
    return digest.hexdigest()[:16]


class DecisionEngine:
    """One model and one policy, ready to decide and to explain."""

    def __init__(
        self, model: Model, settings: PolicySettings, registry: Registry, reasons: int
    ) -> None:
        self.settings = settings
        self._model, self._registry, self._top = model, registry, reasons
        self._refusals = refusals(registry)
        self._versions = settings.version, model_version(model)

    def decide(self, payment: Payment, found: Observation, taken: int, day_ms: int) -> Decision:
        """Decide one payment from the features that the store returned for it."""
        values = tuple(float(value) for value in found.values)
        return self._decide(
            payment.payment_id, found.at_ms, payment.amount_paise, values, taken, day_ms
        )

    def _decide(
        self,
        payment_id: str,
        at_ms: int,
        amount_paise: int,
        values: Sequence[float],
        taken: int,
        day_ms: int,
    ) -> Decision:
        explained = explain(self._model, self._registry, values, self._top)
        refused = self._refusals(values)
        p, choice = decide(
            self.settings, explained.probability, amount_paise, refused, taken, day_ms
        )
        words = [reason.text for reason in explained.for_analyst]
        if p > explained.probability:
            words.insert(0, f"{refused} payments were refused within a day, which raises the risk")
        policy, model = self._versions
        return Decision(
            payment_id=payment_id,
            at_ms=at_ms,
            action=choice.action,
            if_unanswered=choice.if_unanswered,
            decided_by="policy",
            model_p=explained.probability,
            p=p,
            costs=choice.costs,
            slot_price=choice.slot_price,
            slots_taken=taken,
            day_ms=day_ms,
            amount_paise=amount_paise,
            refusals=refused,
            chance=None,
            policy_version=policy,
            model_version=model,
            values=tuple(values),
            reasons=tuple(words),
        )

    def refuse(
        self, payment: Payment, rule: HardRule, at_ms: int, taken: int, day_ms: int
    ) -> Decision:
        """Record what a hard rule refused, before any model was asked."""
        policy, model = self._versions
        return Decision(
            payment_id=payment.payment_id,
            at_ms=at_ms,
            action="block",
            if_unanswered="block",
            decided_by=rule.name,
            model_p=None,
            p=None,
            costs=None,
            slot_price=None,
            slots_taken=taken,
            day_ms=day_ms,
            amount_paise=payment.amount_paise,
            refusals=0,
            chance=None,
            policy_version=policy,
            model_version=model,
            values=(),
            reasons=(rule.reason,),
        )

    def replay(self, saved: Decision) -> Decision:
        """Work a saved decision out again, only from what was saved with it (DEC-7)."""
        if (saved.policy_version, saved.model_version) != self._versions:
            raise ReplayError("this decision needs another model or policy")
        if saved.decided_by not in ("policy", "exploration"):
            return saved  # a hard rule needs no model, and its name is the whole reason
        return self._decide(
            saved.payment_id,
            saved.at_ms,
            saved.amount_paise,
            saved.values,
            saved.slots_taken,
            saved.day_ms,
        )
