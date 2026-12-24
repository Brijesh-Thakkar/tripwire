"""The API refuses to start without good secrets, or with a dangerous setting (SEC-24, API-3)."""

import re
from pathlib import Path

import pytest

from api.settings import (
    REPO,
    LiveConfig,
    StartError,
    deployment_from,
    load_live_config,
    load_secrets,
)

GOOD = "0f1e2d3c4b5a69788796a5b4c3d2e1f0" * 2
EXAMPLE = "example-service-token-do-not-use-0123456789"
FILES = ("api-service.token", "valkey-api.password", "postgres-api.password")


@pytest.fixture
def secrets(tmp_path: Path) -> Path:
    for name in FILES:
        (tmp_path / name).write_text(GOOD)
    (tmp_path / "kafka-api.properties").write_text(f'x required username="api" password="{GOOD}";')
    return tmp_path


def test_good_secrets_load_and_never_print(secrets: Path) -> None:
    found = load_secrets(secrets)
    assert found.kafka == found.service_token == GOOD
    assert GOOD not in f"{found} {found!r}"


@pytest.mark.parametrize("name", [*FILES, "kafka-api.properties"])
@pytest.mark.parametrize("value", [None, "", "a1b2c3", EXAMPLE, "a" * 64, "changeme" * 8])
def test_refuses_a_missing_short_or_known_secret(
    secrets: Path, name: str, value: str | None
) -> None:
    file = secrets / name
    if value is None:
        file.unlink()
    else:
        file.write_text(f'password="{value}"' if name.startswith("kafka") else value)
    with pytest.raises(StartError) as problem:
        load_secrets(secrets)
    assert name in str(problem.value)
    if value:
        assert value not in str(problem.value)


def test_the_example_file_holds_no_usable_secret_and_only_known_settings(secrets: Path) -> None:
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    pairs = dict(re.findall(r"^(TRIPWIRE_\w+)=(\S*)", text, re.MULTILINE))
    assert deployment_from(pairs).decisions == "off"
    for line in re.findall(r"^# (\S{32,})$", text, re.MULTILINE):
        (secrets / "api-service.token").write_text(line)
        with pytest.raises(StartError):
            load_secrets(secrets)


def test_the_decision_route_needs_a_choice() -> None:
    with pytest.raises(StartError, match="TRIPWIRE_DECISIONS"):
        deployment_from({})
    assert deployment_from({"TRIPWIRE_DECISIONS": "on", "PATH": "/bin"}).clock == "server"


@pytest.mark.parametrize(
    "more",
    [{"TRIPWIRE_DECISIONS": "yes"}, {"TRIPWIRE_SPOOOL": "/x"}, {"TRIPWIRE_PORT": "0"}],
    ids=str,
)
def test_refuses_wrong_or_unknown_settings(more: dict[str, str]) -> None:
    with pytest.raises(StartError, match="wrong or unknown"):
        deployment_from({"TRIPWIRE_DECISIONS": "off"} | more)


@pytest.mark.parametrize(
    "more", [{"TRIPWIRE_DECISIONS": "on"}, {"TRIPWIRE_CLOCK": "pipeline"}], ids=str
)
def test_the_public_host_can_neither_decide_nor_set_the_clock(more: dict[str, str]) -> None:
    public = {"RENDER": "true", "TRIPWIRE_DECISIONS": "off"}
    deployment_from(public)
    with pytest.raises(StartError, match="public host"):
        deployment_from(public | more)


def test_a_fallback_cannot_be_looser_with_more_parts_down() -> None:
    live = load_live_config().model_dump()
    live["fallback"]["approve_alone_up_to_paise"] = live["fallback"]["approve_up_to_paise"] + 1
    with pytest.raises(ValueError, match="FAIL-2"):
        LiveConfig.model_validate(live)


def test_the_limits_that_the_requirements_name() -> None:
    live = load_live_config()
    assert live.deadlines.total_ms == 150  # FAIL-1
    assert live.deadlines.valkey_ms == 20
    assert live.deadlines.kafka_ms == 50
    assert live.load.body_bytes == 16 * 1024  # SEC-20
    assert live.fallback.approve_alone_up_to_paise == 500 * 100
