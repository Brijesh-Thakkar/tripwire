"""Kafka refuses wrong logins, and each login has only its own rights (SEC-23).

Every refusal must carry Kafka's own access error, so a timeout or a stopped broker fails the test.
"""

import socket
import struct
import time
from uuid import uuid4

import pytest
from confluent_kafka import Consumer, KafkaError, Message, Producer, TopicPartition

from tests.integration.logins import kafka_password

pytestmark = pytest.mark.integration

BROKER = ("kafka", 9092)
WAIT_SECONDS = 20.0


def settings(login: str, password: str | None = None) -> dict[str, str | int | float | bool]:
    return {
        "bootstrap.servers": f"{BROKER[0]}:{BROKER[1]}",
        "security.protocol": "SASL_PLAINTEXT",
        "sasl.mechanism": "PLAIN",
        "sasl.username": login,
        "sasl.password": password or kafka_password(login),
    }


def write(login: str, topic: str, value: str, *, idempotent: bool = False) -> Message:
    """Send one event, and return it with its position or its error."""
    delivered: list[Message] = []
    producer = Producer(
        settings(login)
        | {
            "acks": "all",
            "enable.idempotence": idempotent,
            "message.timeout.ms": int(WAIT_SECONDS * 1000),
        }
    )
    producer.produce(
        topic,
        key="itest",
        value=value,
        on_delivery=lambda _error, message: delivered.append(message),
    )
    producer.flush(WAIT_SECONDS + 5)
    assert delivered, "the client gave no answer"
    return delivered[0]


def first_result(consumer: Consumer) -> Message:
    message = consumer.poll(WAIT_SECONDS)
    assert message is not None, "nothing arrived"
    return message


def error_code(message: Message) -> int:
    error = message.error()
    assert error is not None, "Kafka allowed it"
    return error.code()


def test_api_writes_and_storage_reads_it_back() -> None:
    value = str(uuid4())
    # The API will use an idempotent producer (STR-1), so prove that its one right is enough.
    sent = write("api", "decisions.v1", value, idempotent=True)
    assert sent.error() is None
    partition, offset = sent.partition(), sent.offset()
    assert partition is not None
    assert offset is not None

    consumer = Consumer(
        settings("storage") | {"group.id": f"storage-itest-{value}", "enable.auto.commit": False}
    )
    try:
        consumer.assign([TopicPartition("decisions.v1", partition, offset)])
        message = first_result(consumer)
        assert message.error() is None
        assert message.value() == value.encode()
        committed = consumer.commit(message=message, asynchronous=False)
        assert committed is not None
        assert [part.offset for part in committed] == [offset + 1]
    finally:
        consumer.close()


@pytest.mark.parametrize(
    ("login", "password"),
    [
        pytest.param("api", "wrong", id="wrong-password"),
        pytest.param("nobody", "wrong", id="unknown-login"),
    ],
)
def test_refuses_a_wrong_login(login: str, password: str) -> None:
    errors: list[KafkaError] = []
    producer = Producer(settings(login, password) | {"error_cb": errors.append})
    deadline = time.monotonic() + WAIT_SECONDS
    codes: set[int] = set()
    while KafkaError._AUTHENTICATION not in codes and time.monotonic() < deadline:
        producer.poll(0.2)
        codes = {error.code() for error in errors}
    assert KafkaError._AUTHENTICATION in codes, errors
    assert any("Invalid username or password" in error.str() for error in errors)


API_VERSIONS = 18
METADATA = 3


def request(api_key: int, version: int, body: bytes = b"") -> bytes:
    """One Kafka request with no client name. https://kafka.apache.org/protocol"""
    payload = struct.pack(">hhih", api_key, version, 1, -1) + body
    return struct.pack(">i", len(payload)) + payload


def receive(connection: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = connection.recv(size - len(data))
        assert chunk, "Kafka closed the connection too early"
        data += chunk
    return data


def test_refuses_a_missing_login() -> None:
    """Kafka has no error code for this. It hangs up, but only on the request that needs a login."""
    with socket.create_connection(BROKER, timeout=WAIT_SECONDS) as connection:
        # Anyone may ask which requests exist. The answer proves that a working broker is there.
        connection.sendall(request(API_VERSIONS, 0))
        (size,) = struct.unpack(">i", receive(connection, 4))
        answer = receive(connection, size)
        _, error, count = struct.unpack_from(">ihi", answer)
        assert error == 0
        versions = {
            key: (low, high)
            for key, low, high in struct.iter_unpack(">hhh", answer[10 : 10 + 6 * count])
        }
        # Check that the next request is valid, so that it can only fail for lack of a login.
        low, high = versions[METADATA]
        assert low <= 4 <= high

        all_topics = struct.pack(">i?", -1, False)
        connection.sendall(request(METADATA, 4, all_topics))
        try:
            answer = connection.recv(1)
        except ConnectionResetError:
            answer = b""
        assert answer == b"", "Kafka answered without a login"


@pytest.mark.parametrize(
    ("login", "topic"),
    [
        pytest.param("storage", "decisions.v1", id="storage-writes"),
        pytest.param("storage", "labels.v1", id="storage-writes-labels"),
        pytest.param("api", "storage-dead.v1", id="api-writes-dead-letters"),
        pytest.param("api", "labels.v1", id="api-writes-another-topic"),
        pytest.param("api", "model-control.v1", id="api-changes-the-model"),
        pytest.param("api", "unknown.v1", id="unknown-topic"),
    ],
)
def test_refuses_to_write(login: str, topic: str) -> None:
    code = error_code(write(login, topic, "refused"))
    assert code == KafkaError.TOPIC_AUTHORIZATION_FAILED


def test_api_cannot_read() -> None:
    # Reading from a fixed position uses no group, so the topic rule alone is tested.
    # No automatic commits, or the client asks for the group too, and either error can be first.
    consumer = Consumer(
        settings("api") | {"group.id": "storage-itest", "enable.auto.commit": False}
    )
    try:
        consumer.assign([TopicPartition("decisions.v1", 0, 0)])
        assert error_code(first_result(consumer)) == KafkaError.TOPIC_AUTHORIZATION_FAILED
    finally:
        consumer.close()


def test_storage_cannot_read_another_topic() -> None:
    # The group is allowed, so only the topic can be refused.
    consumer = Consumer(settings("storage") | {"group.id": f"storage-itest-{uuid4()}"})
    try:
        consumer.subscribe(["model-control.v1"])
        assert error_code(first_result(consumer)) == KafkaError.TOPIC_AUTHORIZATION_FAILED
    finally:
        consumer.close()


def test_refuses_another_consumer_group() -> None:
    consumer = Consumer(settings("storage") | {"group.id": "itest"})
    try:
        consumer.subscribe(["decisions.v1"])
        assert error_code(first_result(consumer)) == KafkaError.GROUP_AUTHORIZATION_FAILED
    finally:
        consumer.close()
