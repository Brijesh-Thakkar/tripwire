"""Tokens, limits and errors of the HTTP side (API-1, SEC-1, SEC-14, SEC-16, SEC-34, PERF-2)."""

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import httpx
import pytest

from api.app import ACCESS, DECIDE
from tests.api.world import HEADERS, TOKEN, World, body, config, running

PROBLEM = "application/problem+json"


def ask(tmp_path: Path, request: Any, **options: Any) -> tuple[httpx.Response, World]:
    """Start the API, make one request, and return the answer."""

    async def go() -> tuple[httpx.Response, World]:
        async with running(tmp_path, **options) as world:
            return await request(world.client), world

    return asyncio.run(go())


def post(content: Any, headers: dict[str, str] | None = None) -> Any:
    if isinstance(content, bytes):
        more = HEADERS | {"Content-Type": "application/json"} if headers is None else headers
        return lambda client: client.post(DECIDE, content=content, headers=more)
    return lambda client: client.post(
        DECIDE, json=content, headers=HEADERS if headers is None else headers
    )


def is_problem(answer: httpx.Response, status: int) -> dict[str, Any]:
    assert answer.status_code == status, answer.text
    assert answer.headers["content-type"] == PROBLEM
    content: dict[str, Any] = answer.json()
    assert content["status"] == status
    assert content["request_id"] == answer.headers["x-request-id"]
    return content


@pytest.mark.parametrize(
    "change",
    [
        {"unknown": 1},
        {"amount_paise": 0},
        {"amount_paise": 100_000_001},
        {"amount_paise": 100.0},
        {"amount_paise": "100"},
        {"amount_paise": True},
        {"amount_paise": None},
        {"card_id": "4111111111111111"},
        {"card_id": "crd_short"},
        {"payment_id": "crd_aaaaaaaaaaaaaaaa"},
        {"payment_id": "pay_aaaaaaaaaaaaaaaa\n"},
        {"category": "weapons"},
        {"channel": "phone"},
        {"shipping_matches": "yes"},
        {"card_age_days": -1},
        {"city_tier": 4},
        {"age_band": "0-17"},
        {"client_time_ms": -1},
        {"card_limit_paise": -1},
    ],
    ids=str,
)
def test_refuses_a_wrong_field_without_repeating_it(tmp_path: Path, change: dict[str, Any]) -> None:
    answer, world = ask(tmp_path, post(body(1) | change))
    [error] = is_problem(answer, 422)["errors"]
    [name] = change
    assert error["field"] == ("body" if name == "unknown" else name)
    assert "4111" not in answer.text
    assert world.log.sent == []


@pytest.mark.parametrize("content", [b"", b"{", b"[]", b"null", b'{"amount_paise": NaN}', b"\xff"])
def test_refuses_what_is_no_payment(tmp_path: Path, content: bytes) -> None:
    answer, _ = ask(tmp_path, post(content))
    assert answer.status_code in (400, 422)
    is_problem(answer, answer.status_code)


def test_refuses_another_content_type(tmp_path: Path) -> None:
    content = json.dumps(body(1)).encode()
    answer, _ = ask(tmp_path, post(content, HEADERS | {"Content-Type": "text/plain"}))
    is_problem(answer, 422)


@pytest.mark.parametrize(
    "given",
    [
        {},
        {"Authorization": ""},
        {"Authorization": TOKEN},
        {"Authorization": "Bearer "},
        {"Authorization": f"Bearer {TOKEN}x"},
        {"Authorization": f"Bearer {TOKEN[:-1]}"},
        {"Authorization": f"Basic {TOKEN}"},
    ],
    ids=["none", "empty", "bare", "no-token", "longer", "shorter", "basic"],
)
@pytest.mark.parametrize("path", [DECIDE, "/metrics"])
def test_refuses_a_wrong_token(tmp_path: Path, path: str, given: dict[str, str]) -> None:
    method = "POST" if path == DECIDE else "GET"
    answer, world = ask(tmp_path, lambda client: client.request(method, path, headers=given))
    is_problem(answer, 401)
    assert answer.headers["www-authenticate"] == "Bearer"
    assert world.log.sent == []


def test_refuses_two_tokens(tmp_path: Path) -> None:
    headers = [("Authorization", f"Bearer {TOKEN}")] * 2
    answer, _ = ask(tmp_path, lambda client: client.post(DECIDE, json=body(1), headers=headers))
    is_problem(answer, 401)


def test_refuses_a_large_body_early(tmp_path: Path) -> None:
    sent = 0

    async def endless() -> Any:
        nonlocal sent
        while sent < 10_000_000:
            sent += 1_024
            yield b" " * 1_024

    answer, _ = ask(
        tmp_path, lambda client: client.post(DECIDE, content=endless(), headers=HEADERS)
    )
    is_problem(answer, 413)
    assert sent < 20_000


def test_a_caller_that_sends_slowly_is_cut_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("api.app.BODY_SECONDS", 0.05)

    async def slow() -> Any:
        yield b"{"
        await asyncio.sleep(1)

    answer, _ = ask(tmp_path, lambda client: client.post(DECIDE, content=slow(), headers=HEADERS))
    is_problem(answer, 408)


def test_too_many_at_once_are_refused_quickly(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path, live=config(load={"most_at_once": 4})) as world:
            world.log.wait = 0.15
            answers = await asyncio.gather(*(world.pay(number) for number in range(20)))
            codes = [answer.status_code for answer in answers]
            assert codes.count(200) == 4
            assert codes.count(503) == 16
            for answer in answers:
                if answer.status_code == 503:
                    is_problem(answer, 503)
                    assert answer.headers["retry-after"] == "1"
            assert len(world.log.sent) == 4
            world.log.wait = 0
            assert (await world.pay(19)).status_code == 200

    asyncio.run(go())


def test_every_route_has_an_access_rule(tmp_path: Path) -> None:
    _, world = ask(tmp_path, lambda client: client.get("/healthz"))
    paths = {route.path for route in world.app.routes}  # type: ignore[attr-defined]
    assert paths == set(ACCESS)


def test_the_public_deployment_has_no_decision_route(tmp_path: Path) -> None:
    answer, world = ask(tmp_path, post(body(1)), decisions=False)
    is_problem(answer, 404)
    paths = {route.path for route in world.app.routes}  # type: ignore[attr-defined]
    assert DECIDE not in paths
    assert world.log.sent == []


@pytest.mark.parametrize("path", ["/", "/docs", "/openapi.json", "/healthz/", "/api/v1/decisions/"])
def test_other_paths_do_not_exist(tmp_path: Path, path: str) -> None:
    answer, _ = ask(tmp_path, lambda client: client.get(path, headers=HEADERS))
    is_problem(answer, 404)


def test_another_method_is_refused(tmp_path: Path) -> None:
    answer, _ = ask(tmp_path, lambda client: client.get(DECIDE, headers=HEADERS))
    is_problem(answer, 405)


def test_health_touches_nothing_and_readiness_asks_everything(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            ready = await world.client.get("/readyz")
            assert ready.status_code == 200
            assert set(ready.json()["checks"]) == {
                "model", "valkey", "windows", "postgres", "kafka", "spool",
            }  # fmt: skip
            world.state.down = world.repeats.down = True
            assert (await world.client.get("/healthz")).json() == {"status": "ok"}
            ready = await world.client.get("/readyz")
            assert ready.status_code == 503
            assert ready.json()["ready"] is False
            assert not ready.json()["checks"]["valkey"]
            assert not ready.json()["checks"]["postgres"]

    asyncio.run(go())


def test_an_unexpected_error_says_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def go() -> httpx.Response:
        async with running(tmp_path) as world:

            async def fails(*_: object) -> None:
                raise RuntimeError("the password is hunter2")

            monkeypatch.setattr(world.service, "decide", fails)
            return await world.pay(1)

    with caplog.at_level(logging.INFO, "tripwire"):
        answer = asyncio.run(go())
    is_problem(answer, 500)
    assert "hunter2" not in answer.text
    assert any(record.message == "unexpected error" for record in caplog.records)


def test_metrics_count_decisions_and_memory(tmp_path: Path) -> None:
    async def go() -> None:
        async with running(tmp_path) as world:
            await world.pay(1)
            text = (await world.client.get("/metrics", headers=HEADERS)).text
            assert 'tripwire_decisions_total{kind="approve"} 1' in text
            assert "tripwire_peak_memory_bytes" in text

    asyncio.run(go())
