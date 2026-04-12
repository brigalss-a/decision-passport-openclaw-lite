"""
Hashing utilities for OpenClaw Lite.

Mirrors src/hashing.ts: sha256Hex(), hashCanonical().
"""

from __future__ import annotations

import hashlib
from typing import Any

from .canonical import canonical_serialize

GENESIS_HASH = "GENESIS_0000000000000000000000000000000000000000000000000000000000000000"


def sha256_hex(text: str) -> str:
    """SHA-256 of UTF-8 encoded text, hex-encoded. Matches TS sha256Hex()."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def hash_canonical(input_value: Any) -> str:
    """Canonical hash of any JSON-serialisable value. Matches TS hashCanonical()."""
    return sha256_hex(canonical_serialize(input_value))
