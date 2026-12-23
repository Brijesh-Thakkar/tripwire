"""Freezes everything that decides the final evaluation, before the test seeds are opened.

config/eval-freeze.json holds the SHA-256 of the engine, learning and experiments code, of all
settings and of the locked packages, and names the chosen policy. Whoever changes a part afterwards
must add a row to docs/eval-changes.md with the date, the part, its new hash and the reason. A test
and `make final-eval` both check it.
"""

import argparse
import datetime
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

from experiments.freeze import ROW, fingerprint
from experiments.pieces import REPO

FROZEN = "config/eval-freeze.json"
CHANGES = "docs/eval-changes.md"
SETTINGS = (
    "chosen.json",
    "economics.yaml",
    "features.yaml",
    "gates.toml",
    "hard-rules.yaml",
    "learning.toml",
    "policy.toml",
    "rules.yaml",
    "seeds.toml",
    "sim-freeze.json",
    "sim.toml",
    "test-seeds.sha256",
    "worlds/*.toml",
)
PARTS = {
    "engine": ("engine/**/*.py",),
    "learning": ("learning/**/*.py",),
    "experiments": ("experiments/**/*.py",),
    "settings": tuple(f"config/{name}" for name in SETTINGS),
    "packages": ("uv.lock",),
}
CHOSEN = {
    "main": "D3: the cheapest of approve, block and review, with M3",
    "compared_with": ["nothing", "D0", "D1", "D2", "oracle"],
    "for_information": ["D1R"],
    "late_labels": "LC",
    "exploration": "off, except in one extra run of D3",
}


def fingerprints(root: Path) -> dict[str, str]:
    return {part: fingerprint(root, patterns) for part, patterns in PARTS.items()}


def digest_of(prints: dict[str, str]) -> str:
    """Return one hash for all parts, to name the state that a run used."""
    return hashlib.sha256(json.dumps(prints, sort_keys=True).encode()).hexdigest()


def newest_reasons(root: Path) -> dict[str, str]:
    """Return for each part the hash of its newest explained change. Later rows win."""
    file = root / CHANGES
    rows = ROW.findall(file.read_text(encoding="utf-8")) if file.exists() else []
    for date, *_ in rows:
        datetime.date.fromisoformat(date)
    return {part: digest for _, part, digest, _ in rows}


def unexplained(root: Path) -> list[str]:
    """Return one message for each part that is neither as frozen nor as last explained."""
    frozen = json.loads((root / FROZEN).read_text(encoding="utf-8"))["parts"]
    allowed = frozen | newest_reasons(root)
    return [
        f"{part} changed after the freeze. Add its new hash, {digest}, with a dated reason "
        f"to {CHANGES}."
        for part, digest in fingerprints(root).items()
        if digest != allowed.get(part)
    ]


def freeze(root: Path, today: datetime.date) -> str:
    """Write the hashes. This happens once."""
    content = {"frozen_on": today.isoformat(), "chosen": CHOSEN, "parts": fingerprints(root)}
    text = json.dumps(content, indent=2) + "\n"
    try:
        with (root / FROZEN).open("x", encoding="utf-8") as file:
            file.write(text)
    except FileExistsError:
        raise SystemExit(f"Refused: {FROZEN} exists. Explain changes in {CHANGES}.") from None
    return text


def main(arguments: Sequence[str] | None = None, root: Path = REPO) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true", help="write the hashes, once")
    if parser.parse_args(arguments).freeze:
        print(freeze(root, datetime.date.today()))
    else:
        print(json.dumps(fingerprints(root), indent=2))


if __name__ == "__main__":
    main()
