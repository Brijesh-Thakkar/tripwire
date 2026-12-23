"""What both feature stores promise. Training, money runs and live decisions use the same calls."""

from collections.abc import Mapping
from typing import Protocol

from engine.features.measures import Observation
from engine.features.payment import Payment


class PaymentConflictError(Exception):
    """The same payment ID came back with other content (API-2). Nothing was counted."""


class UnknownPaymentError(Exception):
    """The payment was never recorded, or too long ago, so its outcome cannot be recorded."""


class ClockError(Exception):
    """The caller passed a time where only the server's clock is allowed, or the reverse (API-3)."""


class FeatureStore(Protocol):
    def observe(self, payment: Payment, at_ms: int | None = None) -> Observation:
        """Read the features of a payment and then record it, in one step.

        A payment that is sent again counts once and gets its first answer (FEAT-3).
        """

    def decline(self, payment: Payment, at_ms: int | None = None) -> None:
        """Record that this payment was refused. A second report of the same refusal is ignored."""

    def load_device_risk(self, shares: Mapping[str, float], at_ms: int | None = None) -> None:
        """Replace the table of devices with at least one card reported for fraud."""

    def load_merchant_risk(self, rates: Mapping[str, float], at_ms: int | None = None) -> None:
        """Replace the table of smoothed fraud rates."""
