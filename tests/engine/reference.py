"""A slow and simple feature store: it keeps every payment and counts with plain loops.

It is written from the definitions and not from the stores, so a shared mistake is unlikely. It
only knows the newest 500 payments of the last 30 days because the definition says so (FEAT-7).
"""

from collections.abc import Callable
from typing import NamedTuple

from engine.features.payment import Payment
from engine.features.registry import Registry
from engine.features.values import Missing, Value

NO_HISTORY = Missing.NO_HISTORY
MINUTE, HOUR, DAY = 60_000, 3_600_000, 86_400_000
WINDOWS = {"1m": MINUTE, "10m": 10 * MINUTE, "1h": HOUR, "1d": DAY, "7d": 7 * DAY}


class Row(NamedTuple):
    at: int
    payment: Payment


class Reference:
    """Payments must have different IDs. Risk tables are not covered here."""

    def __init__(self, registry: Registry) -> None:
        self.settings = registry.settings
        self.rows: list[Row] = []
        self.declined: list[Row] = []

    def observe(self, payment: Payment, at: int) -> dict[str, Value]:
        settings, amount = self.settings, payment.amount_paise
        found: dict[str, Value] = {}
        kept: dict[str, list[Row]] = {}
        for entity in ("card", "device", "address"):
            rows = kept[entity] = self._kept(entity, payment, at)
            for name, window in WINDOWS.items():
                inside = [row.payment.amount_paise for row in rows if at - row.at < window]
                found[f"{entity}_count_{name}"] = len(inside)
                found[f"{entity}_sum_{name}"] = sum(inside)
            found[f"{entity}_history_full"] = int(len(rows) == settings.event_cap)
            hour = [row.payment.amount_paise for row in rows if at - row.at < HOUR]
            tiny = [one for one in hour if one < settings.tiny_paise]
            found[f"{entity}_tiny_share_1h"] = len(tiny) / len(hour) if hour else NO_HISTORY
            key = f"{entity}_id"
            refused = [
                row
                for row in self.declined
                if at - row.at < DAY and getattr(row.payment, key) == getattr(payment, key)
            ]
            found[f"{entity}_declines_1d"] = min(len(refused), settings.event_cap)
        card = kept["card"]
        amounts = [row.payment.amount_paise for row in card]
        found["amount_to_card_mean_30d"] = (
            amount / (sum(amounts) / len(amounts)) if card else NO_HISTORY
        )
        found["amount_to_card_max_30d"] = amount / max(amounts) if card else NO_HISTORY
        found["card_since_last"] = at - card[-1].at if card else NO_HISTORY
        fields: dict[str, Callable[[Payment], str]] = {
            "device": lambda one: one.device_id,
            "merchant": lambda one: one.merchant_id,
            "address": lambda one: one.address_id,
            "category": lambda one: one.category,
        }
        for other, get in fields.items():
            before = {get(row.payment) for row in card}
            is_new = int(get(payment) not in before)
            found[f"{other}_new_for_card"] = is_new if card else NO_HISTORY
            for name in ("1d", "7d"):
                inside_ = {get(row.payment) for row in card if at - row.at < WINDOWS[name]}
                found[f"card_{other}s_{name}"] = len(inside_)
        for entity, limit in (("device", settings.hubs.device), ("address", settings.hubs.address)):
            cards = {
                name: len({r.payment.card_id for r in kept[entity] if at - r.at < WINDOWS[name]})
                for name in ("1d", "7d")
            }
            is_hub = cards["7d"] > limit
            found[f"{entity}_is_hub"] = int(is_hub)
            for name, number in cards.items():
                found[f"{entity}_cards_{name}"] = NO_HISTORY if is_hub else number
        for name in ("10m", "1h", "1d"):
            inside = [
                row.payment.amount_paise
                for row in self.rows
                if row.payment.merchant_id == payment.merchant_id
                and at // MINUTE - row.at // MINUTE < WINDOWS[name] // MINUTE
            ]
            found[f"merchant_count_{name}"] = len(inside)
            found[f"merchant_sum_{name}"] = sum(inside)
        self.rows.append(Row(at, payment))
        return found

    def decline(self, payment: Payment, at: int) -> None:
        self.declined.append(Row(at, payment))

    def _kept(self, entity: str, payment: Payment, at: int) -> list[Row]:
        key = f"{entity}_id"
        name = getattr(payment, key)
        newest = [row for row in self.rows if getattr(row.payment, key) == name]
        newest = newest[-self.settings.event_cap :]
        return [row for row in newest if at - row.at < self.settings.keep]
