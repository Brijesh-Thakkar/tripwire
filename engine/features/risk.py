"""The job that turns fraud reports into two tables: risky devices (hourly), merchants (daily).

Labels come in as data, each with the time at which the bank learned it. The job itself drops any
label that has not arrived yet, so a caller cannot leak one by mistake (SIM-4, ML-4). A payment's
newest label counts, because a report can be overturned.
"""

from collections.abc import Iterable
from typing import NamedTuple

from engine.features.payment import Payment
from engine.features.registry import Registry


class FraudReport(NamedTuple):
    payment_id: str
    is_fraud: bool
    known_at_ms: int


class _Past(NamedTuple):
    at_ms: int
    card_id: str
    device_id: str
    merchant_id: str


class RiskJob:
    """Remembers who paid with what, and which of it was reported."""

    def __init__(self, registry: Registry) -> None:
        by_name = registry.by_name
        self._device_window = by_name["device_reported_card_share"].window or 0
        self._merchant_window = by_name["merchant_fraud_rate"].window or 0
        if self._merchant_window < self._device_window:
            raise ValueError("merchants must look back at least as far as devices")
        self._prior = registry.settings.merchant_prior_payments
        # Payments are kept for the longer window, so all that are kept count for their merchant.
        self._keep = self._merchant_window
        self._payments: dict[str, _Past] = {}  # oldest first
        self._counts: dict[str, int] = {}  # merchant -> its payments among them
        self._waiting: list[FraudReport] = []
        self._fraud: dict[str, int] = {}  # reported payments, and when the bank learned it
        self._last_used: dict[str, dict[str, int]] = {}  # device -> card -> latest payment
        self._devices: dict[str, set[str]] = {}  # card -> its devices, the same pairs

    def paid(self, payment: Payment, at_ms: int) -> None:
        """Remember one payment. Payments come in order of time."""
        self._payments[payment.payment_id] = _Past(
            at_ms, payment.card_id, payment.device_id, payment.merchant_id
        )
        self._counts[payment.merchant_id] = self._counts.get(payment.merchant_id, 0) + 1
        self._last_used.setdefault(payment.device_id, {})[payment.card_id] = at_ms
        self._devices.setdefault(payment.card_id, set()).add(payment.device_id)

    def reported(self, reports: Iterable[FraudReport]) -> None:
        """Add new reports, in the order in which they were learned."""
        self._waiting.extend(reports)

    def device_shares(self, now_ms: int) -> dict[str, float]:
        """Return, for each device with a reported card, the share of its cards that are reported.

        A device that is not in the result has none.
        """
        self._learn(now_ms)
        payments, old = self._payments, now_ms - self._device_window
        cards = {payments[name].card_id for name in self._fraud}
        shares = {}
        for device in {device for card in cards for device in self._devices.get(card, ())}:
            used = self._last_used[device]
            recent = {card for card, at in used.items() if at > old}
            if found := len(recent & cards):
                shares[device] = found / len(recent)
        return shares

    def merchant_rates(self, now_ms: int) -> dict[str, float]:
        """Return the smoothed share of each merchant's payments that were reported as fraud.

        A merchant with few payments stays close to the average of all merchants.
        """
        self._learn(now_ms)
        counts, frauds = self._counts, dict[str, int]()
        for name in self._fraud:
            merchant = self._payments[name].merchant_id
            frauds[merchant] = frauds.get(merchant, 0) + 1
        if not counts:
            return {}
        average = sum(frauds.values()) / sum(counts.values())
        return {
            merchant: (frauds.get(merchant, 0) + self._prior * average) / (count + self._prior)
            for merchant, count in counts.items()
        }

    def _learn(self, now_ms: int) -> None:
        """Take in the reports that have arrived, and forget payments that are too old."""
        later = []
        for report in self._waiting:
            if report.known_at_ms > now_ms:
                later.append(report)
            elif not report.is_fraud:
                self._fraud.pop(report.payment_id, None)
            elif report.payment_id in self._payments:
                self._fraud[report.payment_id] = report.known_at_ms
        self._waiting = later

        old = now_ms - self._keep
        expired = []
        for name, past in self._payments.items():
            if past.at_ms > old:
                break
            expired.append(name)
        for name in expired:
            past = self._payments.pop(name)
            self._fraud.pop(name, None)
            self._counts[past.merchant_id] -= 1
            if not self._counts[past.merchant_id]:
                del self._counts[past.merchant_id]
            used = self._last_used.get(past.device_id, {})
            if used.get(past.card_id, now_ms) <= old:
                del used[past.card_id]
                self._devices[past.card_id].discard(past.device_id)
                if not self._devices[past.card_id]:
                    del self._devices[past.card_id]
                if not used:
                    del self._last_used[past.device_id]
