"""One independent random stream for each (world seed, entity kind, entity number, purpose).

A stream depends on those four values and nothing else. So a new entity or a new purpose cannot
move the numbers that another one gets. Ask for a stream where it is used, and never pass one on.
"""

import hashlib
from typing import Literal

import numpy as np

Kind = Literal["world", "card", "merchant", "household", "hostel"]


def digest(size: int, *parts: str | int) -> bytes:
    """Hash the parts. Each carries its type and length, so no two lists look the same."""
    hasher = hashlib.blake2b(digest_size=size)
    for part in parts:
        data = str(part).encode()
        hasher.update(f"{type(part).__name__}:{len(data)}:".encode())
        hasher.update(data)
    return hasher.digest()


class Streams:
    def __init__(self, seed: int) -> None:
        self.seed = seed

    def get(self, kind: Kind, number: int, purpose: str) -> np.random.Generator:
        """Return this stream from its beginning. The same arguments give the same numbers."""
        key = digest(16, "stream", self.seed, kind, number, purpose)
        return np.random.Generator(np.random.Philox(key=int.from_bytes(key, "big")))
