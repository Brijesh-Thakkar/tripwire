"""Short ways to write payments in tests."""

from typing import Any

from engine.features.payment import Payment

ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"


def token(prefix: str, number: int) -> str:
    """Return a valid made-up token for a number."""
    text = ""
    for _ in range(16):
        number, place = divmod(number, 32)
        text = ALPHABET[place] + text
    return f"{prefix}_{text}"


def payment(number: int, amount: int = 10_000, **changes: Any) -> Payment:
    """Return a payment. card=2 gives the second card, and so on. Fields can also be set whole."""
    parts = {"card": "crd", "device": "dev", "merchant": "mer", "address": "net"}
    ids = {f"{name}_id": token(parts[name], changes.pop(name, 1)) for name in parts}
    base: dict[str, Any] = {
        "payment_id": token("pay", number),
        "amount_paise": amount,
        **ids,
        "category": "grocery",
        "channel": "app",
        "card_age_days": 100,
        "shipping_matches": True,
    }
    return Payment(**(base | changes))
