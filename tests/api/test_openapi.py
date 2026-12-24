"""The OpenAPI file is current, and the API keeps what it promises there, whatever is sent.

Schemathesis makes the requests from the file: good ones, and ones that break each rule of it.
tests/integration does the same against the running stack.
"""

import json
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
import schemathesis
import uvicorn
from hypothesis import HealthCheck, assume, settings

from api.app import create_app
from api.build import load_engine
from api.openapi import FILE, content
from api.service import DecisionService
from api.spool import Spool
from tests.api.world import HEADERS, REGISTRY, TOKEN, FakeLog, FakeRepeats, FakeState, config

schema = schemathesis.openapi.from_dict(json.loads(FILE.read_text(encoding="utf-8")))


def test_the_file_is_current() -> None:
    """If this fails, run: uv run python -m api.openapi"""
    assert json.loads(FILE.read_text(encoding="utf-8")) == content()


@pytest.fixture(scope="module")
def address(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Serve the API on this computer only, on a free port."""
    live = config()
    service = DecisionService(
        load_engine(live, REGISTRY),
        REGISTRY,
        FakeState(),
        FakeRepeats(),
        FakeLog(),
        Spool(tmp_path_factory.mktemp("spool"), 1_000_000),
        live,
    )
    app = create_app(service, TOKEN, live, decisions=True, pipeline=False)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_config=None))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@schema.parametrize()
@settings(max_examples=60, deadline=None, suppress_health_check=list(HealthCheck))
def test_every_answer_is_as_described(case: "schemathesis.Case[Any]", address: str) -> None:
    # The one known difference: JSON Schema calls 1.0 an integer, and strict mode refuses it on
    # purpose (API-1). tests/api/test_gate.py checks that refusal.
    content = case.body if isinstance(case.body, dict) else {}
    assume(not any(isinstance(one, float) and one.is_integer() for one in content.values()))
    case.call_and_validate(base_url=address, headers=HEADERS)
