"""The HTTP side: who may ask what, limits on a request, and errors that say nothing (SEC-34).

Every route is in ACCESS. A path that is not listed there does not exist (SEC-14).
"""

import asyncio
import hashlib
import hmac
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, MutableMapping
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.security import HTTPBearer
from starlette.exceptions import HTTPException

from api.log import say
from api.messages import (
    MESSAGES,
    Answer,
    FieldProblem,
    Health,
    PaymentRequest,
    Problem,
    Readiness,
)
from api.service import ConflictError, DecisionService, NotNowError
from api.settings import LiveConfig

DECIDE = "/api/v1/decisions"
Access = Literal["open", "service"]
ACCESS: dict[str, Access] = {
    "/healthz": "open",
    "/readyz": "open",
    "/metrics": "service",
    DECIDE: "service",
}
BODY_SECONDS = 2.0  # a caller may take this long to send a request
RETRY = {"Retry-After": "1"}
Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]

TITLES = {
    400: "The request cannot be read",
    401: "A valid service token is needed",
    404: "Not found",
    405: "This method is not allowed here",
    408: "The request took too long to arrive",
    409: "This payment ID was already used with other content",
    413: "The request is too large",
    422: "The request is not valid",
    500: "Something went wrong",
    503: "No decision was made. Try again with the same payment ID",
}


def problem(
    status: int,
    request_id: str,
    errors: list[FieldProblem] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = Problem(
        title=TITLES.get(status, "The request failed"),
        status=status,
        request_id=request_id,
        errors=errors,
    )
    return JSONResponse(
        body.model_dump(exclude_none=True),
        status,
        headers=headers,
        media_type="application/problem+json",
    )


class Gate:
    """Stands before every route: request ID, token, load, size and time of the body."""

    def __init__(self, app: App, token: str, config: LiveConfig, service: DecisionService) -> None:
        self._app, self._config, self._service = app, config, service
        self._token = hashlib.sha256(token.encode()).digest()
        self._active = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":
            return
        request_id = uuid.uuid4().hex  # ours, never the caller's
        scope.setdefault("state", {})["request_id"] = request_id
        started = False

        async def reply(message: MutableMapping[str, Any]) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                message["headers"] = [
                    *message.get("headers", ()),
                    (b"x-request-id", request_id.encode()),
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                ]
            await send(message)

        try:
            await self._checked(scope, receive, reply, request_id)
        except Exception:  # noqa: BLE001 - whatever it is, the caller learns nothing about it
            say("unexpected error", level=logging.ERROR, error=True, request_id=request_id)
            self._service.counters.add("errors", "unexpected")
            if not started:
                await problem(500, request_id)(scope, receive, reply)

    async def _checked(self, scope: Scope, receive: Receive, send: Send, request_id: str) -> None:
        async def refuse(status: int, headers: dict[str, str] | None = None) -> None:
            self._service.counters.add("refused", str(status))
            await problem(status, request_id, headers=headers)(scope, receive, send)

        access = ACCESS.get(scope["path"])
        if access is None:
            return await refuse(404)
        if access == "service" and not self._knows(scope):
            return await refuse(401, {"WWW-Authenticate": "Bearer"})
        if scope["path"] != DECIDE:
            return await self._app(scope, _nothing, send)
        if self._active >= self._config.load.most_at_once:
            # PERF-2: nobody waits in a line that only gets longer.
            return await refuse(503, RETRY)
        self._active += 1
        try:
            try:
                async with asyncio.timeout(BODY_SECONDS):
                    body = await _read(receive, self._config.load.body_bytes)
            except TimeoutError:
                return await refuse(408)
            if body is None:
                return await refuse(413)
            scope["state"]["begin"] = asyncio.get_running_loop().time()
            return await self._app(scope, _again(body, receive), send)
        finally:
            self._active -= 1

    def _knows(self, scope: Scope) -> bool:
        """Compare the token in constant time. Hashing first hides its length too (SEC-34)."""
        given = [value for name, value in scope["headers"] if name == b"authorization"]
        if len(given) != 1:
            return False
        kind, _, token = given[0].partition(b" ")
        good = hmac.compare_digest(hashlib.sha256(token.strip()).digest(), self._token)
        return good and kind.lower() == b"bearer"


async def _nothing() -> MutableMapping[str, Any]:
    return {"type": "http.request", "body": b"", "more_body": False}


async def _read(receive: Receive, most: int) -> bytes | None:
    """Return the whole body, or None as soon as it is too large."""
    body: bytes = b""
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return b""
        body += bytes(message.get("body", b""))
        if len(body) > most:
            return None
        if not message.get("more_body", False):
            return body


def _again(body: bytes, receive: Receive) -> Receive:
    given = False

    async def replay() -> MutableMapping[str, Any]:
        nonlocal given
        if given:
            return await receive()
        given = True
        return {"type": "http.request", "body": body, "more_body": False}

    return replay


def _described(*statuses: int) -> dict[int | str, dict[str, Any]]:
    schema = {"schema": {"$ref": "#/components/schemas/Problem"}}
    return {
        status: {
            "model": Problem,
            "description": TITLES[status],
            "content": {"application/problem+json": schema},
        }
        for status in statuses
    }


def create_app(
    service: DecisionService, token: str, config: LiveConfig, *, decisions: bool, pipeline: bool
) -> FastAPI:
    """Return the application. Without `decisions`, that route does not exist (SEC-14)."""

    @asynccontextmanager
    async def life(_: FastAPI) -> AsyncIterator[None]:
        await service.start()
        yield
        await service.stop()

    app = FastAPI(
        title="Tripwire",
        version="1",
        description="Decides simulated payments. No real payment, card or person is involved.",
        lifespan=life,
        openapi_url=None,  # schemas/openapi.json has it
        redirect_slashes=False,
    )

    @app.get("/healthz")
    async def healthz() -> Health:
        """Say that the program runs. Asks nothing else (HOST-2)."""
        return Health()

    @app.get(
        "/readyz",
        response_model=Readiness,
        responses={503: {"model": Readiness, "description": "Not ready"}},
    )
    async def readyz() -> JSONResponse:
        """Ask every dependency. Only a deployment calls it."""
        checks = await service.ready()
        ready = all(checks.values())
        body = Readiness(ready=ready, checks=checks)
        return JSONResponse(body.model_dump(), 200 if ready else 503)

    # Gate checks the token. This only describes it in the OpenAPI file.
    bearer = Security(HTTPBearer(auto_error=False))

    @app.get(
        "/metrics",
        dependencies=[bearer],
        responses=_described(401),
        response_class=PlainTextResponse,
    )
    async def metrics() -> PlainTextResponse:
        """Return counters and memory use, in the text format of Prometheus."""
        return PlainTextResponse(service.counters.text(service.gauges()))

    if decisions:

        @app.post(
            DECIDE,
            dependencies=[bearer],
            responses=_described(400, 401, 408, 409, 413, 422, 500, 503),
        )
        async def decide(paid: PaymentRequest, request: Request) -> Answer:
            """Decide one payment. Sending it again returns the same answer (API-2)."""
            at_ms = paid.client_time_ms if pipeline else None
            if pipeline and at_ms is None:
                raise HTTPException(422)
            state = request.state
            action = await service.decide(paid, state.request_id, state.begin, at_ms)
            return Answer(action=action, message=MESSAGES[action])

    def refuse(request: Request, status: int, **more: Any) -> JSONResponse:
        service.counters.add("refused", str(status))
        return problem(status, request.state.request_id, **more)

    @app.exception_handler(ConflictError)
    async def conflict(request: Request, _: Exception) -> JSONResponse:
        return refuse(request, 409)

    @app.exception_handler(NotNowError)
    async def not_now(request: Request, _: Exception) -> JSONResponse:
        return refuse(request, 503, headers=RETRY)

    @app.exception_handler(HTTPException)
    async def http(request: Request, error: HTTPException) -> JSONResponse:
        headers = dict(error.headers) if error.headers else None
        return refuse(request, error.status_code, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        # The place and the rule, but never the value, which could be anything. A name that the
        # caller invented is not repeated either.
        known = PaymentRequest.model_fields
        errors = []
        for one in error.errors()[:20]:
            name = str(one["loc"][1]) if len(one["loc"]) > 1 else "body"
            errors.append(
                FieldProblem(field=name if name in known else "body", problem=str(one["type"]))
            )
        return refuse(request, 422, errors=errors)

    app.add_middleware(Gate, token=token, config=config, service=service)
    return app
