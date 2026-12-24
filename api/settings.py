"""What the API needs to start, and the refusal to start without it (SEC-24).

config/live.toml holds limits and times, which are the same everywhere. The environment says where
things are. Secrets come only from files, such as those of Docker or of Render.
"""

import re
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from engine.fallback import FallbackLimits
from engine.features.valkey import PUBLIC_HOST
from engine.strict import Strict

REPO = Path(__file__).resolve().parents[1]
LIVE_TOML = REPO / "config" / "live.toml"
PREFIX = "TRIPWIRE_"
SHORTEST = 32  # characters
# Values that stand in .env.example or in many tutorials.
EXAMPLES = ("example", "changeme", "change-me", "password", "secret", "not-a-real", "12345678")
Above0 = Annotated[int, Field(gt=0)]


class StartError(Exception):
    """The API must not start. The message never holds a secret."""


class Deadlines(Strict):
    total_ms: Above0
    valkey_ms: Above0
    valkey_all_ms: Above0
    kafka_ms: Above0
    postgres_ms: Above0


class Load(Strict):
    most_at_once: Above0
    body_bytes: Above0
    threads: Above0
    scoring_threads: Above0


class BreakerSettings(Strict):
    failures: Above0
    probe_ms: Above0


class Repeats(Strict):
    remember: Above0
    valkey_keep_hours: Above0
    postgres_keep_days: Above0


class SpoolSettings(Strict):
    most_megabytes: Above0
    send_every_ms: Above0


class HeldSettings(Strict):
    check_every_ms: Above0


class LiveConfig(Strict):
    deadlines: Deadlines
    load: Load
    breaker: BreakerSettings
    fallback: FallbackLimits
    repeats: Repeats
    spool: SpoolSettings
    held: HeldSettings

    @model_validator(mode="after")
    def _tighter(self) -> Self:
        if self.fallback.approve_alone_up_to_paise > self.fallback.approve_up_to_paise:
            raise ValueError("with more parts down, the limit may not be higher (FAIL-2)")
        return self


def load_live_config(path: Path = LIVE_TOML) -> LiveConfig:
    return LiveConfig.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))


class Deployment(Strict):
    """Where this copy of the API runs. Every value is a TRIPWIRE_ variable."""

    # "off" removes POST /api/v1/decisions completely. The public deployment must use it (SEC-14).
    decisions: Literal["on", "off"]
    clock: Literal["server", "pipeline"] = "server"  # API-3
    valkey_host: str = "valkey"
    valkey_user: str = "api"
    postgres_host: str = "postgres"
    postgres_user: str = "api"
    postgres_database: str = "tripwire"
    kafka_servers: str = "kafka:9092"
    space: str = "live"
    secrets: Annotated[Path, Field(strict=False)] = Path("/run/secrets")
    spool: Annotated[Path, Field(strict=False)] = Path("/spool")
    host: str = "0.0.0.0"  # noqa: S104 - inside its container. Compose publishes no port
    port: Annotated[int, Field(strict=False, ge=1, le=65_535)] = 8000


def deployment_from(environment: Mapping[str, str]) -> Deployment:
    own = {
        name.removeprefix(PREFIX).lower(): value
        for name, value in environment.items()
        if name.startswith(PREFIX)
    }
    if "decisions" not in own:
        raise StartError("set TRIPWIRE_DECISIONS to on or off")
    try:
        found = Deployment.model_validate(own)
    except ValueError as problem:
        names = re.findall(r"^(\w+)$", str(problem), re.MULTILINE)
        raise StartError(f"wrong or unknown settings: {', '.join(names)}") from None
    if environment.get(PUBLIC_HOST) and (found.decisions == "on" or found.clock == "pipeline"):
        raise StartError("the public host may neither decide payments nor set the clock")
    return found


class Secrets(Strict):
    service_token: str
    valkey: str
    postgres: str
    kafka: str

    def __repr__(self) -> str:
        return "Secrets(hidden)"

    __str__ = __repr__


def checked(name: str, value: str) -> str:
    """Return a secret that is long, not an example and not a simple pattern."""
    lower = value.lower()
    if len(value) < SHORTEST:
        raise StartError(f"the secret {name} is missing or shorter than {SHORTEST} characters")
    if any(example in lower for example in EXAMPLES):
        raise StartError(f"the secret {name} is a known example")
    if len(set(value)) < 8:
        raise StartError(f"the secret {name} is too simple")
    return value


def read_secret(folder: Path, file: str) -> str:
    try:
        return checked(file, (folder / file).read_text(encoding="utf-8").strip())
    except (OSError, UnicodeDecodeError):
        raise StartError(f"the secret {file} cannot be read") from None


def read_kafka_password(folder: Path, login: str) -> str:
    """Return the password from the client file that Kafka's own tools use too."""
    file = f"kafka-{login}.properties"
    try:
        text = (folder / file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise StartError(f"the secret {file} cannot be read") from None
    match = re.search(r'password="([^"]*)"', text)
    return checked(file, match[1] if match else "")


def load_secrets(folder: Path) -> Secrets:
    return Secrets(
        service_token=read_secret(folder, "api-service.token"),
        valkey=read_secret(folder, "valkey-api.password"),
        postgres=read_secret(folder, "postgres-api.password"),
        kafka=read_kafka_password(folder, "api"),
    )
