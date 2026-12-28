"""Writes events to Postgres so that a repeat changes nothing (STR-3).

Delivery is at least once, with repeat-safe writes. It is not "exactly once".
"""

import json
from collections.abc import Sequence
from typing import NamedTuple

import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from engine.events import TOPICS, DecisionEvent, LabelEvent

Event = DecisionEvent | LabelEvent
Connection = psycopg.Connection[tuple[object, ...]]

# Without a target, so that `storage` needs no right to read. Each table has one unique key.
DECISION = """
INSERT INTO decisions (
    payment_id, request_id, at_ms, amount_paise, card_id, device_id, merchant_id, address_id,
    category, channel, card_age_days, shipping_matches, city_tier, age_band, client_time_ms,
    action, if_unanswered, answer_by_ms, decided_by, fallbacks, model_p, p,
    cost_approve_paise, cost_block_paise, cost_review_paise, slot_price_paise, slots_taken,
    day_ms, refusals, chance, policy_version, model_version, bundle, in_windows, reasons
) VALUES (
    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
) ON CONFLICT DO NOTHING
"""
FEATURES = "INSERT INTO decision_features VALUES (%s, %s) ON CONFLICT DO NOTHING"
KEY = "INSERT INTO idempotency_keys VALUES (%s, %s, %s) ON CONFLICT DO NOTHING"
LABEL = """
INSERT INTO labels (
    label_id, payment_id, card_id, value, source, given_by, happened_at_ms, known_at_ms
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING
"""
STORED = "SELECT payment_id, request_id FROM decisions WHERE payment_id = ANY(%s)"
AUDIT = "INSERT INTO audit_log (actor, action, details) VALUES (%s, %s, %s)"
# A problem with the event itself. Anything else, such as a lost connection, is worth a retry.
BAD_EVENT = (psycopg.DataError, psycopg.IntegrityError)


class BadEventError(Exception):
    """The event can never be stored as it is. The message is the reason, without its content."""


class Refused(NamedTuple):
    place: int  # in the list that was given
    reason: str


def read(topic: str, value: bytes | None) -> Event:
    """Return a valid event, or say why it is none."""
    model = TOPICS.get(topic)
    if model is None:
        raise BadEventError("an unknown topic")
    if not value:
        raise BadEventError("an empty event")
    try:
        return model.model_validate_json(value)
    except ValidationError as problem:
        # The places and the rules, but never what was in there.
        parts = [
            f"{'.'.join(map(str, one['loc'])) or 'event'}: {one['type']}"
            for one in problem.errors(include_url=False, include_input=False)[:5]
        ]
        raise BadEventError("; ".join(parts)) from None


def store(connection: Connection, events: Sequence[Event]) -> list[Refused]:
    """Store all good events in one transaction, and return the bad ones."""
    try:
        with connection.transaction():
            return _store(connection, events)
    except BAD_EVENT:
        pass
    # One of them is bad. Find it, and let the others through.
    refused = []
    with connection.transaction():
        for place, event in enumerate(events):
            try:
                with connection.transaction():
                    refused += [Refused(place, one.reason) for one in _store(connection, [event])]
            except BAD_EVENT as problem:
                rule = problem.diag.constraint_name or problem.sqlstate or "a value"
                refused.append(Refused(place, f"the database refuses it: {rule}"))
    return refused


def audit(connection: Connection, actor: str, action: str, details: dict[str, object]) -> None:
    connection.execute(AUDIT, (actor, action, Jsonb(details)))


def _store(connection: Connection, events: Sequence[Event]) -> list[Refused]:
    decisions = [event for event in events if isinstance(event, DecisionEvent)]
    labels = [event for event in events if isinstance(event, LabelEvent)]
    with connection.cursor() as cursor:
        if decisions:
            cursor.executemany(DECISION, [_row(event) for event in decisions])
            cursor.executemany(
                FEATURES,
                [
                    (event.payment.payment_id, Jsonb(event.features, dumps=json.dumps))
                    for event in decisions
                ],
            )
            cursor.executemany(
                KEY,
                [
                    (event.payment.payment_id, event.content_hash, event.action)
                    for event in decisions
                ],
            )
        if labels:
            cursor.executemany(
                LABEL,
                [
                    (
                        event.label_id, event.payment_id, event.card_id, event.value,
                        event.source, event.given_by, event.happened_at_ms, event.known_at_ms,
                    )
                    for event in labels
                ],
            )  # fmt: skip
        if not decisions:
            return []
        # A repeat has the same request ID. Another one is a second decision for one payment,
        # which must never happen, so nobody may overlook it.
        cursor.execute(STORED, ([event.payment.payment_id for event in decisions],))
        stored = {name: request for name, request in cursor.fetchall()}
    return [
        Refused(place, "another decision for this payment is stored already")
        for place, event in enumerate(events)
        if isinstance(event, DecisionEvent) and stored[event.payment.payment_id] != event.request_id
    ]


def _row(event: DecisionEvent) -> tuple[object, ...]:
    paid, costs = event.payment, event.costs
    return (
        paid.payment_id, event.request_id, event.at_ms, paid.amount_paise, paid.card_id,
        paid.device_id, paid.merchant_id, paid.address_id, paid.category, paid.channel,
        paid.card_age_days, paid.shipping_matches, paid.city_tier, paid.age_band,
        paid.client_time_ms, event.action, event.if_unanswered, event.answer_by_ms,
        event.decided_by, list(event.fallbacks), event.model_p, event.p,
        costs and costs.approve_paise, costs and costs.block_paise, costs and costs.review_paise,
        event.slot_price_paise, event.slots_taken, event.day_ms, event.refusals, event.chance,
        event.policy_version, event.model_version, event.bundle, event.in_windows,
        list(event.reasons),
    )  # fmt: skip
