"""The running API keeps every promise of schemas/openapi.json, whatever Schemathesis sends."""

import json
from typing import Any

import pytest
import schemathesis
from hypothesis import HealthCheck, assume, settings

from api.openapi import FILE
from tests.integration.stack import HEADERS, URL

pytestmark = pytest.mark.integration
schema = schemathesis.openapi.from_dict(json.loads(FILE.read_text(encoding="utf-8")))


@schema.parametrize()
@settings(max_examples=100, deadline=None, database=None, suppress_health_check=list(HealthCheck))
def test_every_answer_is_as_described(case: "schemathesis.Case[Any]") -> None:
    # See tests/api/test_openapi.py for this one difference.
    content = case.body if isinstance(case.body, dict) else {}
    assume(not any(isinstance(one, float) and one.is_integer() for one in content.values()))
    case.call_and_validate(base_url=URL, headers=HEADERS)
