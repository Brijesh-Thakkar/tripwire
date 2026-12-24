"""The events in Kafka: what the API writes and what the consumers read (STR-4).

schemas/ holds the JSON Schema of every version that was ever used. scripts and tests refuse a
change that an old reader could not read. A reader ignores fields that it does not know, so a new
field with a default is allowed, and nothing else is. Anything else needs a new topic, such as
decisions.v2.
"""

from typing import Annotated, Literal, Self

from pydantic import AllowInfNan, BaseModel, ConfigDict, Field, model_validator

from engine.decisions.costs import Costs
from engine.decisions.policy import Action, Decision, Final
from engine.fallback import Fallback
from engine.features.payment import MAX_PAISE, Payment
from engine.features.registry import Registry

TOKEN = "[a-z2-7]{16}$"  # noqa: S105 - the form of a made-up ID, no secret
PaymentId = Annotated[str, Field(pattern=f"^pay_{TOKEN}")]
CardId = Annotated[str, Field(pattern=f"^crd_{TOKEN}")]
DeviceId = Annotated[str, Field(pattern=f"^dev_{TOKEN}")]
MerchantId = Annotated[str, Field(pattern=f"^mer_{TOKEN}")]
AddressId = Annotated[str, Field(pattern=f"^net_{TOKEN}")]
Category = Literal[
    "grocery", "food", "fuel", "fashion", "electronics",
    "travel", "health", "recharge", "digital", "home",
]  # fmt: skip
Channel = Literal["app", "web", "shop"]
AgeBand = Literal["18-25", "26-35", "36-50", "51+"]
Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{16,64}$")]
Milliseconds = Annotated[int, Field(ge=0, le=2**53 - 1)]
Paise = Annotated[int, Field(ge=0, le=2**53 - 1)]
Share = Annotated[float, Field(ge=0, le=1), AllowInfNan(False)]
Finite = Annotated[float, AllowInfNan(False)]


class Event(BaseModel):
    """Strict about what it knows, and silent about what a newer writer added."""

    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)


class PaidWith(Event):
    """One payment, as the caller sent it."""

    payment_id: PaymentId
    amount_paise: Annotated[int, Field(ge=1, le=MAX_PAISE)]
    card_id: CardId
    device_id: DeviceId
    merchant_id: MerchantId
    address_id: AddressId
    category: Category
    channel: Channel
    card_age_days: Annotated[int, Field(ge=0, le=36_500)]
    shipping_matches: bool
    # Kept for fairness checks and never a feature (FEAT-8, WHY-4).
    city_tier: Annotated[int, Field(ge=1, le=3)]
    age_band: AgeBand
    # The caller's own clock, for information only (API-3).
    client_time_ms: Milliseconds | None = None

    def payment(self) -> Payment:
        """Return what the engine may see of it."""
        return Payment(**{name: getattr(self, name) for name in Payment._fields})


class ExpectedCosts(Event):
    approve_paise: Paise
    block_paise: Paise
    review_paise: Paise


class DecisionEvent(Event):
    """One decision with everything it depended on, so that it can be worked out again (DEC-7)."""

    type: Literal["decision"] = "decision"
    version: Literal[1] = 1
    request_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    content_hash: Hash  # of the request, to notice the same ID with other content (API-2)
    payment: PaidWith
    at_ms: Milliseconds
    action: Action
    if_unanswered: Final
    answer_by_ms: Milliseconds | None  # a held payment gets `if_unanswered` at this time
    decided_by: Annotated[str, Field(pattern=r"^[a-z_]{1,40}$")]
    fallbacks: tuple[Fallback, ...] = Field(max_length=6, strict=False)
    model_p: Share | None
    p: Share | None
    costs: ExpectedCosts | None
    slot_price_paise: Paise | None
    slots_taken: Annotated[int, Field(ge=0, le=1_000_000)]
    day_ms: Annotated[int, Field(ge=0, lt=86_400_000)]
    refusals: Annotated[int, Field(ge=0, le=1_000)]
    chance: Share | None
    policy_version: Hash
    model_version: Hash
    bundle: Hash | None  # none if it did not load, and the rules of config/ decided
    in_windows: bool  # False: a hard rule refused it before any window counted it
    features: Annotated[dict[str, Finite], Field(max_length=80)]
    reasons: tuple[Annotated[str, Field(max_length=300)], ...] = Field(max_length=20, strict=False)

    @model_validator(mode="after")
    def _fits_together(self) -> Self:
        if (self.p is None) != (self.costs is None) or (self.p is None) != (self.model_p is None):
            raise ValueError("a probability and the costs belong together")
        if (self.action == "review") != (self.answer_by_ms is not None):
            raise ValueError("a held payment, and no other, has a time to answer by")
        return self

    @property
    def key(self) -> str:
        """Return the card, so that its events stay in order (STR-2)."""
        return self.payment.card_id

    def decision(self, registry: Registry) -> Decision:
        """Return the engine's own record, ready for DecisionEngine.replay."""
        given = self.costs
        costs = None
        if given is not None:
            costs = Costs(given.approve_paise, given.block_paise, given.review_paise)
        return Decision(
            payment_id=self.payment.payment_id,
            at_ms=self.at_ms,
            action=self.action,
            if_unanswered=self.if_unanswered,
            decided_by=self.decided_by,
            model_p=self.model_p,
            p=self.p,
            costs=costs,
            slot_price=self.slot_price_paise,
            slots_taken=self.slots_taken,
            day_ms=self.day_ms,
            amount_paise=self.payment.amount_paise,
            refusals=self.refusals,
            chance=self.chance,
            policy_version=self.policy_version,
            model_version=self.model_version,
            values=tuple(self.features[name] for name in registry.names) if self.features else (),
            reasons=self.reasons,
        )


class LabelEvent(Event):
    """What somebody said about a payment, and who it was (LAB-1, SEC-7)."""

    type: Literal["label"] = "label"
    version: Literal[1] = 1
    label_id: Annotated[str, Field(pattern=f"^lbl_{TOKEN}")]
    payment_id: PaymentId
    card_id: CardId  # the key, so that a label follows its payment
    value: Literal["genuine", "fraud"]
    source: Literal["customer", "analyst"]
    given_by: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{2,39}$")]  # a made-up name or a role
    happened_at_ms: Milliseconds
    known_at_ms: Milliseconds

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.known_at_ms < self.happened_at_ms:
            raise ValueError("nobody can know a label before it happened")
        return self

    @property
    def key(self) -> str:
        return self.card_id


EVENTS: dict[str, type[Event]] = {
    "decision": DecisionEvent,
    "label": LabelEvent,
}
TOPICS: dict[str, type[DecisionEvent | LabelEvent]] = {
    "decisions.v1": DecisionEvent,
    "labels.v1": LabelEvent,
}


def event_of(
    paid: PaidWith,
    decision: Decision,
    *,
    request_id: str,
    content_hash: str,
    answer_minutes: int,
    fallbacks: tuple[Fallback, ...],
    bundle: str | None,
    in_windows: bool,
    names: tuple[str, ...],
) -> DecisionEvent:
    costs = decision.costs
    return DecisionEvent(
        request_id=request_id,
        content_hash=content_hash,
        payment=paid,
        at_ms=decision.at_ms,
        action=decision.action,
        if_unanswered=decision.if_unanswered,
        answer_by_ms=decision.at_ms + answer_minutes * 60_000
        if decision.action == "review"
        else None,
        decided_by=decision.decided_by,
        fallbacks=fallbacks,
        model_p=decision.model_p,
        p=decision.p,
        costs=costs
        and ExpectedCosts(
            approve_paise=costs.approve, block_paise=costs.block, review_paise=costs.review
        ),
        slot_price_paise=decision.slot_price,
        slots_taken=decision.slots_taken,
        day_ms=decision.day_ms,
        refusals=decision.refusals,
        chance=decision.chance,
        policy_version=decision.policy_version,
        model_version=decision.model_version,
        bundle=bundle,
        in_windows=in_windows,
        features=dict(zip(names, decision.values, strict=True)) if decision.values else {},
        reasons=decision.reasons,
    )
