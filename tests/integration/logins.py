"""Reads the passwords that Compose gives the itest container."""

import re
from pathlib import Path

SECRETS = Path("/run/secrets")


def password(service: str, login: str) -> str:
    return (SECRETS / f"{service}-{login}.password").read_text(encoding="utf-8")


def kafka_password(login: str) -> str:
    text = (SECRETS / f"kafka-{login}.properties").read_text(encoding="utf-8")
    match = re.search(r'password="(\w+)"', text)
    assert match, f"no password in the client file for {login}"
    return match[1]
