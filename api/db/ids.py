"""Identifiers that are shown to people: UUID version 7 (RFC 9562).

The first 48 bits are the time in milliseconds, so new rows are added at the end of the index
(a random UUID spreads them everywhere), and the rest is random, so nothing says how many rows
there are. The standard library only has `uuid7` from Python 3.14.
"""

import os
import time
import uuid


def uuid7(milliseconds: int | None = None) -> uuid.UUID:
    now = time.time_ns() // 1_000_000 if milliseconds is None else milliseconds
    random_bits = int.from_bytes(os.urandom(10), "big")  # 80 random bits, 74 of them used
    value = (now & (2**48 - 1)) << 80  # 48 bits: the time
    value |= 0x7 << 76  # 4 bits: the version
    value |= ((random_bits >> 64) & 0xFFF) << 64  # 12 random bits
    value |= 0b10 << 62  # 2 bits: the variant
    value |= random_bits & (2**62 - 1)  # 62 random bits
    return uuid.UUID(int=value)
