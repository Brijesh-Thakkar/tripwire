"""The local stack must stay closed to the outside (SEC-23) and hardened (SEC-30).

These tests only read files, so they need no Docker. tests/integration/ checks the real services.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.commands import REPO

COMPOSE = yaml.safe_load((REPO / "compose.yaml").read_text(encoding="utf-8"))
SERVICES: dict[str, dict[str, Any]] = COMPOSE["services"]
PINNED = re.compile(r"[\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}")

each_service = pytest.mark.parametrize("service", SERVICES.values(), ids=SERVICES.keys())


def base_images(dockerfile: Path) -> list[str]:
    """Every image that a Dockerfile starts from or copies from, except its own stages."""
    text = dockerfile.read_text(encoding="utf-8")
    stages = set(re.findall(r"^FROM\s.+\sAS\s+(\S+)", text, re.MULTILINE | re.IGNORECASE))
    images = re.findall(r"^FROM\s+(?:--\S+\s+)*(\S+)", text, re.MULTILINE | re.IGNORECASE)
    images += re.findall(r"--from=(\S+)", text)
    return [image for image in images if image not in stages]


def test_compose_reads_only_this_file() -> None:
    assert "include" not in COMPOSE
    assert not any("extends" in service for service in SERVICES.values())
    assert [file.name for file in REPO.glob("*compose*.y*ml")] == ["compose.yaml"]


def test_every_network_is_internal() -> None:
    assert COMPOSE["networks"] == {"internal": {"internal": True}}


@each_service
def test_service_is_closed_to_the_outside(service: dict[str, Any]) -> None:
    assert service["networks"] == ["internal"]
    assert "ports" not in service
    assert "network_mode" not in service


@each_service
def test_service_has_no_extra_powers(service: dict[str, Any]) -> None:
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert service["read_only"] is True
    assert "mem_limit" in service
    for setting in ("privileged", "cap_add", "devices", "pid", "ipc", "userns_mode"):
        assert setting not in service


@each_service
def test_service_mounts_only_this_repo_and_named_volumes(service: dict[str, Any]) -> None:
    for volume in service.get("volumes", []):
        source, _, target = volume.partition(":")
        assert "docker.sock" not in volume
        if source in COMPOSE["volumes"]:
            continue
        assert source.startswith("./")
        assert ".." not in source
        assert target.endswith(":ro")


@each_service
def test_every_image_has_a_digest(service: dict[str, Any]) -> None:
    if "build" in service:
        assert "image" not in service
        images = base_images(REPO / service["build"]["dockerfile"])
    else:
        images = [service["image"]]
    assert images
    assert all(PINNED.fullmatch(image) for image in images), images


def test_images_we_build_do_not_run_as_root() -> None:
    dockerfiles = [REPO / s["build"]["dockerfile"] for s in SERVICES.values() if "build" in s]
    assert dockerfiles
    for service in (s for s in SERVICES.values() if "build" in s):
        stages = stages_of(REPO / service["build"]["dockerfile"])
        stage = stages[service["build"].get("target", list(stages)[-1])]
        assert re.findall(r"^USER (.+)$", stage, re.MULTILINE)[-1:] == ["10001:10001"]


def stages_of(dockerfile: Path) -> dict[str, str]:
    """Return the lines of each stage. A stage without a name gets its number."""
    parts = re.split(r"^FROM ", dockerfile.read_text(encoding="utf-8"), flags=re.MULTILINE)[1:]
    found = {}
    for number, part in enumerate(parts):
        name = re.match(r"\S+ AS (\S+)", part)
        found[name[1] if name else str(number)] = part
    return found


def test_the_images_of_the_engine_have_no_tools_to_build_or_install() -> None:
    """SEC-30: what runs starts from `base`, and takes only finished packages from a build."""
    stages = stages_of(REPO / "Dockerfile")
    for name in ("migrate", "store", "serve"):
        assert stages[name].startswith("base AS ")
        assert not re.search(r"\b(uv|pip|apt|apt-get|gcc)\b", stages[name])
    assert "pip uninstall" in stages["base"]


def test_only_the_spool_and_the_databases_keep_files() -> None:
    volumes = {name: s.get("volumes", []) for name, s in SERVICES.items() if "build" in s}
    assert {name: found for name, found in volumes.items() if found} == {
        "api": ["spool:/spool"],
        "itest": ["load:/load"],  # the load test, which never runs in production
    }


def test_k6_gets_only_the_token_of_the_api() -> None:
    assert SERVICES["k6"]["secrets"] == ["api-service.token"]
    assert SERVICES["k6"]["profiles"] == ["load"]


def test_k6_gets_the_address_of_the_api_from_compose() -> None:
    script = (REPO / "tests/load/decide.js").read_text(encoding="utf-8")
    [name] = re.findall(r"__ENV\.(\w+)", script)
    assert SERVICES["k6"]["environment"][name] == "http://api:8000"


def test_the_api_has_the_memory_that_the_requirement_allows() -> None:
    assert SERVICES["api"]["mem_limit"] == "350m"  # HOST-9


def test_kafka_refuses_by_default() -> None:
    lines = (REPO / "config/kafka/server.properties").read_text(encoding="utf-8").splitlines()
    settings = dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))
    assert settings["allow.everyone.if.no.acl.found"] == "false"
    assert settings["auto.create.topics.enable"] == "false"
    assert settings["super.users"] == "User:admin"
    protocols = settings["listener.security.protocol.map"].split(",")
    assert {protocol.split(":")[1] for protocol in protocols} == {"SASL_PLAINTEXT"}
    assert "CONTROLLER://127.0.0.1:9093" in settings["listeners"].split(",")
