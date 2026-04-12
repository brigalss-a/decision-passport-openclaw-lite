"""
Canonical serialization tests for OpenClaw Lite Python.

Mirrors the canonical.ts behavior exactly.
"""

from openclaw_lite.canonical import canonical_serialize, CanonicalSerializationError
import pytest


def test_null():
    assert canonical_serialize(None) == "null"


def test_booleans():
    assert canonical_serialize(True) == "true"
    assert canonical_serialize(False) == "false"


def test_integers():
    assert canonical_serialize(0) == "0"
    assert canonical_serialize(42) == "42"
    assert canonical_serialize(-7) == "-7"


def test_float_integer_value():
    assert canonical_serialize(3.0) == "3"


def test_negative_zero():
    assert canonical_serialize(-0.0) == "0"


def test_string_quoting():
    assert canonical_serialize("hello") == '"hello"'
    assert canonical_serialize('say "hi"') == '"say \\"hi\\""'


def test_array():
    assert canonical_serialize([1, 2, 3]) == "[1,2,3]"
    assert canonical_serialize([]) == "[]"


def test_object_key_sort():
    """Keys must be sorted alphabetically — critical for hash parity with TS."""
    result = canonical_serialize({"b": 2, "a": 1})
    assert result == '{"a":1,"b":2}'


def test_nested_object():
    result = canonical_serialize({"z": {"b": 2, "a": 1}, "a": 0})
    assert result == '{"a":0,"z":{"a":1,"b":2}}'


def test_no_extra_spaces():
    result = canonical_serialize({"key": "value"})
    assert " " not in result


def test_non_finite_raises():
    import math
    with pytest.raises(CanonicalSerializationError):
        canonical_serialize(math.inf)
