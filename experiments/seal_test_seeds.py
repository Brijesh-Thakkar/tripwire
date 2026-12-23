"""Makes the 20 secret seeds of the test worlds. THE OWNER RUNS THIS, ONCE: make seal-test-seeds.

It prints only the SHA-256 of the file. Committing that hash proves later that the seeds were
chosen before the results. Nobody looks at the seeds, and nothing prints them.
"""

import argparse
import hashlib
import os
import secrets
from collections.abc import Sequence
from pathlib import Path

SEALED = Path(__file__).resolve().parents[1] / ".sealed" / "test-seeds.toml"
COUNT = 20


def seal(path: Path) -> str:
    """Write new seeds and return the file's SHA-256. Refuse to replace existing ones."""
    seeds: set[int] = set()
    while len(seeds) < COUNT:
        seeds.add(secrets.randbelow(2**63))
    lines = [f"    {seed}," for seed in seeds]
    text = "\n".join(["# Secret until the final evaluation (SIM-7).", "test = [", *lines, "]", ""])
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # O_EXCL fails if the file exists, even if two commands start at the same moment.
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(text.encode())
    return hashlib.sha256(text.encode()).hexdigest()


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=SEALED)
    path = parser.parse_args(arguments).file
    try:
        print(seal(path))
    except FileExistsError:
        print(f"Refused: {path} exists. The test seeds are chosen once.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
