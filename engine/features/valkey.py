"""The live store: one Lua script reads and records a payment in Valkey in one step (FEAT-2).

Windows use the server's clock. A pipeline that replays old payments may pass its own time, but
only if it was opened with clock="pipeline", which the public deployment refuses (API-3).
"""

import json
import os
import re
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from redis import Redis
from redis.exceptions import (
    BusyLoadingError,
    ConnectionError,
    OutOfMemoryError,
    ReadOnlyError,
    TimeoutError,
)

from engine.features.measures import Measures, Observation, Raw
from engine.features.payment import Payment, check_token, fingerprint
from engine.features.registry import Registry
from engine.features.store import ClockError, PaymentConflictError, UnknownPaymentError

SCRIPT = Path(__file__).with_name("observe.lua")
SPACE = re.compile(r"[a-z0-9]{1,32}")
# The host of the public site sets this itself: https://render.com/docs/environment-variables
PUBLIC_HOST = "RENDER"
# The store is down, too slow, starting or full. Any other error is a mistake and must be seen.
NO_ANSWER = (ConnectionError, TimeoutError, BusyLoadingError, OutOfMemoryError, ReadOnlyError)


class ValkeyStore:
    """A FeatureStore in Valkey. The caller sets the timeouts on the client."""

    def __init__(
        self,
        client: Redis,
        registry: Registry,
        *,
        space: str = "live",
        clock: Literal["server", "pipeline"] = "server",
    ) -> None:
        if not SPACE.fullmatch(space):
            raise ValueError("a key space is 1 to 32 small letters and digits")
        if clock == "pipeline" and os.environ.get(PUBLIC_HOST):
            raise ClockError("the public deployment always uses the server's clock")
        self.measures = Measures(registry)
        self._client = client
        self._prefix = f"tw:{space}:"
        self._pipeline = clock == "pipeline"
        self._script = client.register_script(SCRIPT.read_text(encoding="utf-8"))
        self._settings = registry.settings
        self._plan = _plan_text(registry)

    def observe(self, payment: Payment, at_ms: int | None = None) -> Observation:
        """Read and record. If Valkey does not answer, only the request's own values are known.

        Then nobody can say whether the payment was recorded. Sending it again is always safe.
        """
        self.measures.check(payment)
        when = self._time(at_ms)
        try:
            status, text = self._run("observe", payment, when)
        except NO_ANSWER:
            now = at_ms if at_ms is not None else time.time_ns() // 1_000_000
            return self.measures.unanswered(payment, now)
        if status == "conflict":
            raise PaymentConflictError(payment.payment_id)
        return self.measures.observe(payment, _read(text), repeated=status == "repeated")

    def decline(self, payment: Payment, at_ms: int | None = None) -> None:
        self.measures.check(payment)
        status, _ = self._run("decline", payment, self._time(at_ms))
        if status == "conflict":
            raise PaymentConflictError(payment.payment_id)
        if status == "unknown":
            raise UnknownPaymentError(payment.payment_id)

    def load_device_risk(self, shares: Mapping[str, float], at_ms: int | None = None) -> None:
        self._load("dev", shares, at_ms, self._settings.device_risk_max_age)

    def load_merchant_risk(self, rates: Mapping[str, float], at_ms: int | None = None) -> None:
        self._load("mer", rates, at_ms, self._settings.merchant_risk_max_age)

    def keys(self, payment: Payment) -> list[str]:
        """Return the keys of one payment, in the order that the script expects."""
        entities = (
            check_token(payment.card_id, "crd"),
            check_token(payment.device_id, "dev"),
            check_token(payment.address_id, "net"),
        )
        prefix = self._prefix
        return [
            f"{prefix}answer:{check_token(payment.payment_id, 'pay')}",
            *(f"{prefix}events:{token}" for token in entities),
            f"{prefix}minutes:{check_token(payment.merchant_id, 'mer')}",
            *(f"{prefix}declines:{token}" for token in entities),
            f"{prefix}risk:dev",
            f"{prefix}risk:mer",
        ]

    def _run(self, action: str, payment: Payment, when: str) -> tuple[str, str]:
        arguments: list[str | int] = [
            action,
            self._plan,
            when,
            fingerprint(payment),
            payment.amount_paise,
            payment.card_id,
            payment.device_id,
            payment.merchant_id,
            payment.address_id,
            payment.category,
        ]
        reply = self._script(self.keys(payment), arguments)
        status, *rest = (part.decode("ascii") for part in reply)
        return status, rest[0] if rest else ""

    def _time(self, at_ms: int | None) -> str:
        if self._pipeline:
            if type(at_ms) is not int or at_ms < 0:
                raise ClockError("a pipeline must pass its time, in whole milliseconds")
            return str(at_ms)
        if at_ms is not None:
            raise ClockError("live windows use the server's clock, so no time may be passed")
        return ""

    def _load(self, name: str, table: Mapping[str, float], at_ms: int | None, age: int) -> None:
        now = self._time(at_ms)
        if not now:
            seconds, microseconds = self._client.time()
            now = str(seconds * 1_000 + microseconds // 1_000)
        # repr() gives back exactly the same float. The old table is replaced in one step.
        rows: dict[Any, Any] = {"at": now}
        rows |= {check_token(token, name): repr(float(value)) for token, value in table.items()}
        key = f"{self._prefix}risk:{name}"
        with self._client.pipeline(transaction=True) as transaction:
            transaction.delete(key)
            transaction.hset(key, mapping=rows)
            transaction.pexpire(key, age + self._settings.expire_grace)
            transaction.execute()


def _plan_text(registry: Registry) -> str:
    """Write the registry's plan for the script, which has no window or limit of its own."""
    settings, plan = registry.settings, registry.plan
    return json.dumps(
        {
            "cap": settings.event_cap,
            "keep": settings.keep,
            "answer_keep": settings.answer_keep,
            "grace": settings.expire_grace,
            "expire": settings.keep + settings.expire_grace,
            "tiny": settings.tiny_paise,
            "risk_max_age": [settings.device_risk_max_age, settings.merchant_risk_max_age],
            "merchant": plan.merchant,
            "entities": [
                {
                    "windows": entity.windows,
                    "tiny": entity.tiny,
                    "largest": entity.largest,
                    "seen": entity.seen,
                    "links": entity.links,
                    "declines": entity.declines,
                }
                for entity in plan.entities
            ],
        },
        separators=(",", ":"),
    )


def _read(text: str) -> Raw:
    at, *numbers, device_risk, merchant_risk = text.split(" ")
    return Raw(int(at), list(map(int, numbers)), float(device_risk), float(merchant_risk))
