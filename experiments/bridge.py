"""Turns what the simulator says into what the engine understands. engine/ cannot import sim/."""

from datetime import datetime, timedelta, timezone

from engine.features.payment import Payment
from engine.features.risk import FraudReport
from sim.clock import DAY
from sim.config import SimConfig
from sim.labels import Label
from sim.records import PublicPayment

INDIA = timezone(timedelta(hours=5, minutes=30))
# Any Monday would do. No feature can tell which one it is, and a test proves that.
MONDAY_MS = int(datetime(2026, 1, 5, tzinfo=INDIA).timestamp()) * 1_000


def first_day_ms(config: SimConfig) -> int:
    """Return when day 0 of a world begins on the engine's clock, so that weekdays agree."""
    return MONDAY_MS + config.world.start_weekday * DAY


def to_payment(payment: PublicPayment) -> Payment:
    """Leave out city tier, age band and email domain, which are never features (FEAT-8)."""
    return Payment(
        payment_id=payment.payment_id,
        amount_paise=payment.amount_paise,
        card_id=payment.card_id,
        device_id=payment.device_id,
        merchant_id=payment.merchant_id,
        address_id=payment.address_id,
        category=payment.merchant_category,
        channel=payment.channel,
        card_age_days=payment.card_age_days,
        shipping_matches=payment.shipping_city_matches,
    )


def to_report(label: Label, start_ms: int) -> FraudReport:
    return FraudReport(label.payment_id, label.value == "fraud", start_ms + label.label_known_at)
