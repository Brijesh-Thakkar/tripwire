"""scripts/make-local-secrets.sh must keep its secrets private and never replace old ones.

Each test runs a copy of the script in a temporary folder, never in this repo.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.commands import REPO, run

SECRET = re.compile(r"[0-9a-f]{64}")
PASSWORD_FILES = {
    "api-service.token",
    "valkey-api.password",
    "valkey-health.password",
    "postgres-superuser.password",
    "postgres-migrator.password",
    "postgres-pipeline.password",
    "postgres-api.password",
    "postgres-storage.password",
}
KAFKA_LOGINS = {"admin", "api", "storage"}


def make_secrets(root: Path, *options: str) -> subprocess.CompletedProcess[str]:
    (root / "scripts").mkdir(exist_ok=True)
    shutil.copy(REPO / "scripts/make-local-secrets.sh", root / "scripts")
    return run(root / "scripts/make-local-secrets.sh", *options, cwd=root)


@pytest.fixture
def secrets(tmp_path: Path) -> Path:
    result = make_secrets(tmp_path)
    assert result.returncode == 0, result.stderr
    assert not SECRET.search(result.stdout + result.stderr)
    return tmp_path / ".secrets"


def kafka_password(secrets: Path, login: str) -> str:
    text = (secrets / f"kafka-{login}.properties").read_text(encoding="utf-8")
    match = re.search(rf'username="{login}" password="([0-9a-f]{{64}})";', text)
    assert match
    return match[1]


def test_creates_only_the_expected_files(secrets: Path) -> None:
    assert {file.name for file in secrets.iterdir()} == PASSWORD_FILES | {
        "kafka-jaas.conf",
        "valkey-users.acl",
        *(f"kafka-{login}.properties" for login in KAFKA_LOGINS),
    }
    assert [path.name for path in secrets.parent.glob(".secrets*")] == [".secrets"]


def test_only_the_owner_can_open_the_folder(secrets: Path) -> None:
    assert secrets.stat().st_mode & 0o777 == 0o700


def test_every_password_is_random_and_different(secrets: Path, tmp_path: Path) -> None:
    passwords = [(secrets / name).read_text(encoding="utf-8") for name in PASSWORD_FILES]
    passwords += [kafka_password(secrets, login) for login in KAFKA_LOGINS]
    assert all(SECRET.fullmatch(password) for password in passwords)
    assert len(set(passwords)) == len(passwords)

    other = tmp_path / "other"
    other.mkdir()
    assert make_secrets(other).returncode == 0
    assert kafka_password(other / ".secrets", "admin") not in passwords


def test_the_broker_knows_exactly_the_kafka_logins(secrets: Path) -> None:
    jaas = (secrets / "kafka-jaas.conf").read_text(encoding="utf-8")
    assert dict(re.findall(r'user_(\w+)="(\w+)"', jaas)) == {
        login: kafka_password(secrets, login) for login in KAFKA_LOGINS
    }


def test_valkey_gets_hashes_and_no_passwords(secrets: Path) -> None:
    # That each hash matches its password is proven by the integration tests, on the real Valkey.
    acl = (secrets / "valkey-users.acl").read_text(encoding="utf-8")
    hashes = {}
    for login in ("api", "health"):
        [line] = [line for line in acl.splitlines() if line.startswith(f"user {login} ")]
        assert line.count("#") == 1
        match = re.match(rf"user {login} on #([0-9a-f]{{64}}) ", line)
        assert match
        hashes[login] = match[1]
        assert hashes[login] != (secrets / f"valkey-{login}.password").read_text(encoding="utf-8")
    assert hashes["api"] != hashes["health"]

    passwords = [(secrets / name).read_text(encoding="utf-8") for name in PASSWORD_FILES]
    passwords += [kafka_password(secrets, login) for login in KAFKA_LOGINS]
    assert not any(password in acl for password in passwords)
    assert acl.startswith("user default off ")


def test_refuses_to_replace_existing_secrets(secrets: Path) -> None:
    before = {file.name: file.read_bytes() for file in secrets.iterdir()}
    result = make_secrets(secrets.parent)
    assert result.returncode == 1
    assert "already exists" in result.stderr
    assert {file.name: file.read_bytes() for file in secrets.iterdir()} == before


def test_adds_only_what_is_missing(secrets: Path) -> None:
    """An older .secrets gets the passwords of new services, and keeps all that it has."""
    (secrets / "api-service.token").unlink()
    (secrets / "postgres-storage.password").unlink()
    before = {file.name: file.read_bytes() for file in secrets.iterdir()}
    result = make_secrets(secrets.parent, "--missing")
    assert result.returncode == 0, result.stderr
    assert not SECRET.search(result.stdout + result.stderr)
    after = {file.name: file.read_bytes() for file in secrets.iterdir()}
    assert before.items() <= after.items()
    new = {after[name].decode() for name in after.keys() - before.keys()}
    assert after.keys() - before.keys() == {"api-service.token", "postgres-storage.password"}
    assert len(new) == 2
    assert all(SECRET.fullmatch(value) for value in new)
    assert (secrets / "api-service.token").stat().st_mode & 0o777 == 0o444


def test_never_completes_a_folder_that_it_did_not_make(tmp_path: Path) -> None:
    (tmp_path / ".secrets").mkdir()
    assert make_secrets(tmp_path, "--missing").returncode == 1
    assert list((tmp_path / ".secrets").iterdir()) == []


def test_refuses_an_existing_empty_folder(tmp_path: Path) -> None:
    (tmp_path / ".secrets").mkdir()
    assert make_secrets(tmp_path).returncode == 1
    assert list((tmp_path / ".secrets").iterdir()) == []


def test_the_api_login_has_exactly_these_rights(secrets: Path) -> None:
    acl = (secrets / "valkey-users.acl").read_text(encoding="utf-8")
    [line] = [line for line in acl.splitlines() if line.startswith("user api ")]
    rights = [part for part in line.split() if not part.startswith("#")]
    assert " ".join(rights) == (
        "user api on resetchannels ~tw:* -@all +@read +@write +@scripting +@transaction "
        "+ping +time -@dangerous -@admin"
    )
