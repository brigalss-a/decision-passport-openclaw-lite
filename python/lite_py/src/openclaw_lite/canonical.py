"""
Canonical serialization for OpenClaw Lite bundles.

Mirrors src/canonical.ts: canonicalSerialize().

Rules:
- null/undefined → "null"
- bool → "true"/"false"
- number → integer string or JSON double; rejects non-finite
- string → JSON-quoted
- array → "[v1,v2,...]"
- object → "{\"k1\":v1,...}" with keys sorted alphabetically
"""

from __future__ import annotations

import json
import math
from typing import Any


class CanonicalSerializationError(ValueError):
    pass


def _serialize_number(value: int | float) -> str:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CanonicalSerializationError(f"Non-finite number: {value}")
        if value == 0.0:
            return "0"
        if value.is_integer():
            return str(int(value))
        return json.dumps(value, separators=(",", ":"), ensure_ascii=True)
    return str(value)


def _serialize_value(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return _serialize_number(value)
    if isinstance(value, str):
        return json.dumps(value, separators=(",", ":"), ensure_ascii=True)
    if isinstance(value, list):
        return "[" + ",".join(_serialize_value(v) for v in value) + "]"
    if isinstance(value, dict):
        keys = sorted(value.keys())
        parts = []
        for key in keys:
            if not isinstance(key, str):
                raise CanonicalSerializationError("Object keys must be strings")
            parts.append(f"{json.dumps(key, ensure_ascii=True)}:{_serialize_value(value[key])}")
        return "{" + ",".join(parts) + "}"
    raise CanonicalSerializationError(f"Unsupported type: {type(value).__name__}")


def canonical_serialize(input_value: Any) -> str:
    """Canonical deterministic JSON serialization. Matches TS canonicalSerialize()."""
    return _serialize_value(input_value)
