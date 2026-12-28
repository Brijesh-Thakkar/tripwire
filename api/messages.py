"""What the API takes and gives. The caller learns the action, and never why (SEC-1)."""

import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from engine.decisions.hard_rules import CardFacts
from engine.decisions.policy import Action
from engine.events import PaidWith
from engine.features.payment import MAX_PAISE
from engine.scoring.explain import CUSTOMER_MESSAGE

MESSAGES: dict[Action, str] = {
    "approve": "The payment is approved.",
    "review": "The payment is being checked. This can take up to 30 minutes.",
    "block": CUSTOMER_MESSAGE,
}


class PaymentRequest(PaidWith):
    """One payment to decide. Unknown fields are refused (API-1)."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    # What the bank knows about the card, for the hard rules (DEC-3).
    card_reported_stolen: bool = False
    card_limit_paise: Annotated[int, Field(ge=0, le=MAX_PAISE)] | None = None

    @property
    def facts(self) -> CardFacts:
        return CardFacts(self.card_reported_stolen, self.card_limit_paise)

    @property
    def content_hash(self) -> str:
        """Return a hash of everything but the caller's clock, which may differ in a retry."""
        content = self.model_dump(mode="json", exclude={"client_time_ms"})
        return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:32]


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    action: Action
    message: str


class FieldProblem(BaseModel):
    field: str
    problem: str


class Problem(BaseModel):
    """RFC 9457. It names what was wrong with the request, and nothing about the inside."""

    type: str = "about:blank"
    title: str
    status: Annotated[int, Field(ge=400, le=599)]
    request_id: str
    errors: list[FieldProblem] | None = None


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    ready: bool
    checks: dict[str, bool]
