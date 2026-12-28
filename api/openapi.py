"""Writes schemas/openapi.json, which describes the API: uv run python -m api.openapi"""

import json
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI

from api.app import create_app
from api.log import Counters
from api.service import DecisionService
from api.settings import REPO, load_live_config

FILE = REPO / "schemas" / "openapi.json"


class _Nothing:
    counters = Counters()


def describe() -> FastAPI:
    """Return the application with every route, and nothing behind it."""
    service = cast(DecisionService, _Nothing())
    return create_app(service, "", load_live_config(), decisions=True, pipeline=False)


def content() -> dict[str, Any]:
    found = describe().openapi()
    for path in found["paths"].values():
        for operation in path.values():
            # FastAPI adds its own form of an error, which this API never sends.
            answers = operation["responses"]
            if "HTTPValidationError" in json.dumps(answers.get("422", "")):
                del answers["422"]
            for status, answer in answers.items():
                kinds = answer.get("content", {})
                if int(status) >= 400 and "application/problem+json" in kinds:
                    kinds.pop("application/json", None)
    for unused in ("HTTPValidationError", "ValidationError"):
        found["components"]["schemas"].pop(unused, None)
    return found


def write(file: Path = FILE) -> None:
    file.write_text(json.dumps(content(), indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    write()
