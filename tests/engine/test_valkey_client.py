"""The Valkey client without a server: clocks, keys and failures. Real Valkey is in itest."""

import json
from typing import Any

import pytest
from redis import Redis
from redis.exceptions import (
    BusyLoadingError,
    ConnectionError,
    NoPermissionError,
    OutOfMemoryError,
    TimeoutError,
)

from engine.features.payment import InvalidPaymentError
from engine.features.registry import load_registry
from engine.features.store import ClockError, PaymentConflictError, UnknownPaymentError
from engine.features.valkey import SCRIPT, ValkeyStore
from engine.features.values import Missing
from tests.engine.payments import payment, token

REGISTRY = load_registry()
NOW = 1_767_551_400_000


class Server:
    """Stands in for Valkey: returns a fixed reply, or fails."""

    def __init__(self, reply: object) -> None:
        self.reply = reply
        self.calls: list[tuple[list[str], list[Any]]] = []

    def register_script(self, text: str) -> "Server":
        assert text == SCRIPT.read_text(encoding="utf-8")
        return self

    def __call__(self, keys: list[str], arguments: list[Any]) -> object:
        self.calls.append((keys, arguments))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def store(reply: object = None, **options: Any) -> tuple[ValkeyStore, Server]:
    server = Server(reply)
    client: Redis = server  # type: ignore[assignment]
    return ValkeyStore(client, REGISTRY, **options), server


def test_live_windows_never_take_the_callers_time() -> None:
    live, server = store()
    for call in (live.observe, live.decline):
        with pytest.raises(ClockError):
            call(payment(1), NOW)
    with pytest.raises(ClockError):
        live.load_device_risk({}, NOW)
    assert not server.calls


def test_a_pipeline_must_be_asked_for_and_must_pass_its_time() -> None:
    pipeline, server = store([b"conflict"], clock="pipeline")
    for time in (None, -1, 1.5):
        with pytest.raises(ClockError):
            pipeline.observe(payment(1), time)  # type: ignore[arg-type]
    assert not server.calls
    with pytest.raises(PaymentConflictError):
        pipeline.observe(payment(1), NOW)
    assert server.calls[0][1][2] == str(NOW)


def test_the_public_deployment_refuses_a_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(ClockError, match="public"):
        store(clock="pipeline")
    store()  # the server's clock is always allowed


def test_keys_hold_only_checked_tokens() -> None:
    live, server = store([b"conflict"])
    with pytest.raises(PaymentConflictError):
        live.observe(payment(1))
    [(keys, _)] = server.calls
    assert len(keys) == len(set(keys)) == 10
    assert all(key.startswith("tw:live:") for key in keys)
    for bad in ("crd_x", "crd_aaaaaaaaaaaaaaaa:x", "*", token("dev", 1)):
        with pytest.raises(InvalidPaymentError):
            live.observe(payment(1, card_id=bad))
    assert len(server.calls) == 1
    for space in ("", "a:b", "Live", "a" * 33):
        with pytest.raises(ValueError, match="key space"):
            store(space=space)


@pytest.mark.parametrize(
    "error", [ConnectionError(), TimeoutError(), BusyLoadingError(), OutOfMemoryError()]
)
@pytest.mark.parametrize("clock", ["server", "pipeline"])
def test_a_store_that_fails_is_not_a_store_that_says_zero(error: Exception, clock: str) -> None:
    broken, _ = store(error, clock=clock)
    found = broken.observe(payment(1, 777), NOW if clock == "pipeline" else None)
    row = broken.measures.record(found)
    assert not found.answered
    assert row["card_count_1h"] == row["merchant_fraud_rate"] == Missing.NO_ANSWER
    assert row["amount_paise"] == 777


def test_a_mistake_is_not_hidden_as_an_outage() -> None:
    broken, _ = store(NoPermissionError("no"))
    with pytest.raises(NoPermissionError):
        broken.observe(payment(1))


def test_a_refusal_needs_a_known_payment() -> None:
    live, _ = store([b"unknown"])
    with pytest.raises(UnknownPaymentError):
        live.decline(payment(1))
    live, _ = store([b"conflict"])
    with pytest.raises(PaymentConflictError):
        live.decline(payment(1))
    live, _ = store([b"ok"])
    live.decline(payment(1))


def test_the_script_holds_no_window_or_limit_of_its_own() -> None:
    live, server = store([b"ok"])
    live.decline(payment(1))
    plan = json.loads(server.calls[0][1][1])
    assert plan["cap"] == 500
    assert plan["merchant"] == [10, 60, 1440]
    text = SCRIPT.read_text(encoding="utf-8")
    for number in ("500", "86400000", "604800000", "5000", "1440"):
        assert number not in text
