"""Where the consumers find their services. Secrets come from files, as for the API (SEC-24)."""

import os
from pathlib import Path
from typing import Any

from psycopg.conninfo import make_conninfo

from api.settings import read_kafka_password, read_secret


def _value(name: str, default: str) -> str:
    return os.environ.get(f"TRIPWIRE_{name}", default)


def secrets() -> Path:
    return Path(_value("SECRETS", "/run/secrets"))


def valkey_host() -> str:
    return _value("VALKEY_HOST", "valkey")


def kafka_login() -> dict[str, Any]:
    return {
        "bootstrap.servers": _value("KAFKA_SERVERS", "kafka:9092"),
        "security.protocol": "SASL_PLAINTEXT",
        "sasl.mechanism": "PLAIN",
        "sasl.username": "storage",
        "sasl.password": read_kafka_password(secrets(), "storage"),
    }


def postgres_login() -> str:
    return make_conninfo(
        host=_value("POSTGRES_HOST", "postgres"),
        dbname=_value("POSTGRES_DATABASE", "tripwire"),
        user="storage",
        password=read_secret(secrets(), "postgres-storage.password"),
        connect_timeout=5,
        require_auth="scram-sha-256",
        options="-c statement_timeout=10000",
        application_name="tripwire-storage",
    )
