"""One payment as the engine sees it. Every ID is a made-up token of a fixed form (API-1, SEC-17).

City tier, age band and the email domain are missing on purpose: a feature cannot use what the
engine never receives (FEAT-8).
"""

import hashlib
import re
from typing import NamedTuple

TOKEN = re.compile(r"(pay|crd|dev|mer|net)_[a-z2-7]{16}")
MAX_PAISE = 100_000_000  # API-1: ₹10,00,000


class InvalidPaymentError(ValueError):
    """The payment breaks the rules of the API. Nothing was read or recorded."""


class Payment(NamedTuple):
    payment_id: str
    amount_paise: int
    card_id: str
    device_id: str
    merchant_id: str
    address_id: str
    category: str
    channel: str
    card_age_days: int
    shipping_matches: bool


PREFIXES = (
    ("payment_id", "pay"),
    ("card_id", "crd"),
    ("device_id", "dev"),
    ("merchant_id", "mer"),
    ("address_id", "net"),
)


def check_token(text: str, prefix: str) -> str:
    """Return the token if it is one. Store keys are built only from what passes here."""
    if not isinstance(text, str) or not TOKEN.fullmatch(text) or not text.startswith(prefix):
        # The text itself is not repeated, because it could hold anything (SEC-8).
        raise InvalidPaymentError(f"expected a {prefix}_ token")
    return text


def check(payment: Payment) -> None:
    for field, prefix in PREFIXES:
        check_token(getattr(payment, field), prefix)
    if type(payment.amount_paise) is not int or not 1 <= payment.amount_paise <= MAX_PAISE:
        raise InvalidPaymentError(f"expected whole paise from 1 to {MAX_PAISE}")
    if type(payment.card_age_days) is not int or payment.card_age_days < 0:
        raise InvalidPaymentError("expected a card age of 0 or more whole days")
    if type(payment.shipping_matches) is not bool:
        raise InvalidPaymentError("expected true or false for the shipping city")


def fingerprint(payment: Payment) -> str:
    """Return a short hash of the content, to notice an ID that comes back with other content."""
    return hashlib.sha256(repr(tuple(payment)).encode()).hexdigest()[:16]
