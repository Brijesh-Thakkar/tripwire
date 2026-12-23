"""One independent random stream for each (world seed, entity kind, entity number, purpose).

Cards and shops have numbers. An attacker's name and a payment's ID stand in for one.

A stream depends on those four values and nothing else. So a new entity or a new purpose cannot
move the numbers that another one gets. Ask for a stream where it is used, and never pass one on.
"""

import hashlib
from typing import Literal

import numpy as np

Kind = Literal["world", "card", "merchant", "household", "hostel", "attacker", "payment"]


def digest(size: int, *parts: str | int) -> bytes:
    """Hash the parts. Each carries its type and length, so no two lists look the same."""
    named = "".join([f"{type(part).__name__}:{len(str(part))}:{part}" for part in parts])
    return hashlib.blake2b(named.encode(), digest_size=size).digest()


class Streams:
    def __init__(self, seed: int) -> None:
        self.seed = seed

    def get(self, kind: Kind, number: int | str, purpose: str) -> np.random.Generator:
        """Return this stream from its beginning. The same arguments give the same numbers."""
        key = digest(16, "stream", self.seed, kind, number, purpose)
        return np.random.Generator(np.random.Philox(key=np.frombuffer(key, dtype="<u8")))
