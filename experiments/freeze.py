"""Freezes the simulator before any model is trained (SIM-5).

config/sim-freeze.json holds the SHA-256 of the spec, the settings and the code in sim/. Whoever
changes one of them must add a row to docs/simulator-changes.md with the date, the part, its new
hash and the reason, and then rerun every result. tests/experiments/test_freeze.py enforces it.
"""

import argparse
import datetime
import hashlib
import json
import re
from collections.abc import Sequence
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FROZEN = "config/sim-freeze.json"
CHANGES = "docs/simulator-changes.md"
SPEC = "docs/simulator-spec.md"
PARTS = {
    "spec": (SPEC,),
    "settings": (
        "config/sim.toml",
        "config/seeds.toml",
        "config/economics.yaml",
        "config/worlds/*.toml",
    ),
    "code": ("sim/**/*.py",),
}
ROW = re.compile(
    r"^\| (\d{4}-\d{2}-\d{2}) \| (\w+) \| `([0-9a-f]{64})` \| (.*\w.*) \|$", re.MULTILINE
)


def fingerprint(root: Path, patterns: Sequence[str]) -> str:
    """Hash the names and contents of all matching files, so that a rename counts too."""
    hasher = hashlib.sha256()
    for file in sorted({file for pattern in patterns for file in root.glob(pattern)}):
        content = hashlib.sha256(file.read_bytes()).hexdigest()
        hasher.update(f"{file.relative_to(root).as_posix()} {content}\n".encode())
    return hasher.hexdigest()


def fingerprints(root: Path) -> dict[str, str]:
    return {part: fingerprint(root, patterns) for part, patterns in PARTS.items()}


def reasons(root: Path) -> set[tuple[str, str]]:
    """Return the part and hash of each change that has a real date and a reason."""
    found = set()
    for date, part, digest, _ in ROW.findall((root / CHANGES).read_text(encoding="utf-8")):
        datetime.date.fromisoformat(date)
        found.add((part, digest))
    return found


def unexplained(root: Path) -> list[str]:
    """Return one message for each frozen part that changed without a reason."""
    frozen = json.loads((root / FROZEN).read_text(encoding="utf-8"))
    explained = reasons(root)
    return [
        f"{part} changed after the freeze. Add its new hash, {digest}, with a dated reason "
        f"to {CHANGES}, and rerun every result."
        for part, digest in fingerprints(root).items()
        if digest != frozen[part] and (part, digest) not in explained
    ]


def freeze(root: Path, today: datetime.date) -> str:
    """Write the hashes. This happens once."""
    if "**FROZEN" not in (root / SPEC).read_text(encoding="utf-8"):
        raise SystemExit(f"Refused: {SPEC} is not marked FROZEN.")
    text = json.dumps({"frozen_on": today.isoformat(), **fingerprints(root)}, indent=2) + "\n"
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
