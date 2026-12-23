"""Made-up tokens for the outside world: a fixed prefix and 16 letters or digits.

A token is a hash of the world seed and the entity's number, so it says nothing about order, type,
age, household or behaviour. Anyone with the seed could work the numbers out, so seeds stay in sim/.
"""

import base64
from typing import Literal

from sim.streams import digest

Prefix = Literal["pay", "crd", "dev", "mer", "net", "dom"]

ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"
TOKEN_LENGTH = 16  # 80 bits, so two equal tokens in one world are not expected
ID_LENGTH = 4 + TOKEN_LENGTH


class Ids:
    def __init__(self, seed: int) -> None:
        self.seed = seed

    def get(self, prefix: Prefix, *number: int | str) -> str:
        """Return the token of one entity. Several numbers or names stand for one inside another."""
        token = base64.b32encode(digest(TOKEN_LENGTH * 5 // 8, "id", self.seed, prefix, *number))
        return f"{prefix}_{token.decode().lower()}"
