"""
OpenClaw Lite bundle verifier tests.

These tests verify Python parity with the TypeScript verifier (src/bundle.ts)
without requiring the Node.js TS stack to be running.

We build bundles using the same hashing functions so that the chain and
manifest hashes are cryptographically valid and exactly match what the TS
implementation would produce.
"""

import hashlib
import json
import uuid
from copy import deepcopy
from datetime import datetime, timezone

import pytest

from openclaw_lite.hashing import hash_canonical, GENESIS_HASH
from openclaw_lite.verifier import verify_lite_bundle


# ---------------------------------------------------------------------------
# Bundle construction helpers (mirrors TS SessionRecorderLite logic)
# ---------------------------------------------------------------------------

def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _make_record(chain_id: str, sequence: int, prev_hash: str,
                 actor_id: str, payload: dict) -> dict:
    payload_hash = hash_canonical(payload)
    record_without_hash = {
        "id": str(uuid.uuid4()),
        "chain_id": chain_id,
        "sequence": sequence,
        "timestamp_utc": "2026-01-01T00:00:00.000Z",
        "actor_id": actor_id,
        "actor_type": "ai_agent",
        "action_type": "AI_RECOMMENDATION",
        "payload": payload,
        "payload_hash": payload_hash,
        "prev_hash": prev_hash,
    }
    return {**record_without_hash, "record_hash": hash_canonical(record_without_hash)}


def build_valid_bundle(record_count: int = 3) -> dict:
    chain_id = str(uuid.uuid4())
    records = []
    prev_hash = GENESIS_HASH
    for i in range(record_count):
        payload = {"type": "reasoning_summary", "summary": f"step {i}"}
        rec = _make_record(chain_id, i, prev_hash, "agent-1", payload)
        records.append(rec)
        prev_hash = rec["record_hash"]

    manifest = {
        "chain_id": chain_id,
        "record_count": len(records),
        "first_record_id": records[0]["id"],
        "last_record_id": records[-1]["id"],
        "chain_hash": records[-1]["record_hash"],
    }
    return {
        "bundle_version": "1.4-openclaw-lite",
        "exported_at_utc": "2026-01-01T00:00:00.000Z",
        "captureMode": "event",
        "passport_records": records,
        "manifest": manifest,
    }


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

def test_passes_for_valid_bundle():
    result = verify_lite_bundle(build_valid_bundle())
    assert result["status"] == "PASS"
    assert result["reasonCodes"] == []
    assert "passed" in result["summary"]
    assert all(c["passed"] for c in result["checks"])


def test_all_checks_have_required_fields():
    result = verify_lite_bundle(build_valid_bundle())
    for check in result["checks"]:
        assert "name" in check
        assert "passed" in check


# ---------------------------------------------------------------------------
# Structural failure cases — mirrors MALFORMED_LITE_BUNDLE
# ---------------------------------------------------------------------------

def test_fails_for_non_object():
    result = verify_lite_bundle("not a bundle")
    assert result["status"] == "FAIL"
    assert "MALFORMED_LITE_BUNDLE" in result["reasonCodes"]
    assert result["checks"][0]["name"] == "bundle_structure"


def test_fails_for_missing_bundle_version():
    bundle = build_valid_bundle()
    del bundle["bundle_version"]
    result = verify_lite_bundle(bundle)
    assert result["status"] == "FAIL"
    assert "MALFORMED_LITE_BUNDLE" in result["reasonCodes"]


def test_fails_for_missing_manifest():
    bundle = build_valid_bundle()
    del bundle["manifest"]
    result = verify_lite_bundle(bundle)
    assert result["status"] == "FAIL"
    assert "MALFORMED_LITE_BUNDLE" in result["reasonCodes"]


def test_fails_for_missing_manifest_chain_hash():
    bundle = build_valid_bundle()
    del bundle["manifest"]["chain_hash"]
    result = verify_lite_bundle(bundle)
    assert result["status"] == "FAIL"
    assert "MALFORMED_LITE_BUNDLE" in result["reasonCodes"]


def test_fails_for_passport_records_not_list():
    bundle = build_valid_bundle()
    bundle["passport_records"] = "not-a-list"
    result = verify_lite_bundle(bundle)
    assert result["status"] == "FAIL"
    assert "MALFORMED_LITE_BUNDLE" in result["reasonCodes"]


# ---------------------------------------------------------------------------
# Empty records
# ---------------------------------------------------------------------------

def test_fails_for_empty_records():
    bundle = build_valid_bundle()
    bundle["passport_records"] = []
    result = verify_lite_bundle(bundle)
    assert result["status"] == "FAIL"
    assert "EMPTY_OR_MISSING_RECORDS" in result["reasonCodes"]


# ---------------------------------------------------------------------------
# Chain integrity failure — mirrors CHAIN_INTEGRITY_FAILED
# ---------------------------------------------------------------------------

def test_fails_for_tampered_payload():
    bundle = build_valid_bundle(3)
    # Tamper with a record's payload without updating the hash
    bundle["passport_records"][1] = {
        **bundle["passport_records"][1],
        "payload": {"tampered": True},
    }
    result = verify_lite_bundle(bundle)
    assert result["status"] == "FAIL"
    assert "CHAIN_INTEGRITY_FAILED" in result["reasonCodes"]
    chain_check = next(c for c in result["checks"] if c["name"] == "chain_integrity")
    assert chain_check["passed"] is False


def test_fails_for_sequence_mismatch():
    bundle = build_valid_bundle(2)
    r = bundle["passport_records"][1]
    bundle["passport_records"][1] = {**r, "sequence": 99}
    result = verify_lite_bundle(bundle)
    assert result["status"] == "FAIL"
    assert "CHAIN_INTEGRITY_FAILED" in result["reasonCodes"]


def test_fails_for_prev_hash_tampering():
    bundle = build_valid_bundle(2)
    r = bundle["passport_records"][1]
    bundle["passport_records"][1] = {**r, "prev_hash": "0" * 64}
    result = verify_lite_bundle(bundle)
    assert result["status"] == "FAIL"
    assert "CHAIN_INTEGRITY_FAILED" in result["reasonCodes"]


# ---------------------------------------------------------------------------
# Manifest hash mismatch — mirrors MANIFEST_HASH_MISMATCH
# ---------------------------------------------------------------------------

def test_fails_for_manifest_hash_mismatch():
    bundle = build_valid_bundle()
    bundle["manifest"] = {**bundle["manifest"], "chain_hash": "0" * 64}
    result = verify_lite_bundle(bundle)
    assert result["status"] == "FAIL"
    assert "MANIFEST_HASH_MISMATCH" in result["reasonCodes"]
    mhc = next(c for c in result["checks"] if c["name"] == "manifest_chain_hash")
    assert mhc["passed"] is False


# ---------------------------------------------------------------------------
# Redaction detection — mirrors EXPECTED_REDACTION_NON_VERIFIABLE
# ---------------------------------------------------------------------------

def test_redacted_bundle_produces_expected_non_verifiable():
    bundle = build_valid_bundle(1)
    # Simulate a redacted bundle by marking the summary
    bundle["summary"] = "[REDACTED]"
    # Tamper chain so it fails integrity (redacted bundles won't have valid chains)
    bundle["passport_records"][0] = {
        **bundle["passport_records"][0],
        "payload_hash": "0" * 64,
    }
    result = verify_lite_bundle(bundle)
    assert result["status"] == "FAIL"
    assert "EXPECTED_REDACTION_NON_VERIFIABLE" in result["reasonCodes"]
    assert result.get("redactionAssessment", {}).get("expectedNonVerifiable") is True


def test_actor_id_redacted_marks_non_verifiable():
    bundle = build_valid_bundle(1)
    bundle["passport_records"][0] = {
        **bundle["passport_records"][0],
        "actor_id": "[REDACTED]",
        "record_hash": "0" * 64,  # force chain fail
    }
    result = verify_lite_bundle(bundle)
    assert "EXPECTED_REDACTION_NON_VERIFIABLE" in result["reasonCodes"]


# ---------------------------------------------------------------------------
# Result shape
# ---------------------------------------------------------------------------

def test_result_has_required_keys():
    result = verify_lite_bundle(build_valid_bundle())
    for key in ("status", "summary", "checks", "reasonCodes", "nextSteps"):
        assert key in result


def test_next_steps_are_non_empty():
    result = verify_lite_bundle(build_valid_bundle())
    assert isinstance(result["nextSteps"], list)
    assert len(result["nextSteps"]) > 0
