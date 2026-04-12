"""
OpenClaw Lite bundle verifier.

Mirrors src/bundle.ts: verifyLiteBundle().

The algorithm:
1. Validate bundle shape (required fields, type checks, per-record checks)
2. Verify chain integrity (sequence, prev_hash, record_hash recomputed)
3. Verify manifest.chain_hash == last record's record_hash
4. Assess whether failure is due to expected redaction

Return shape mirrors LiteVerifierResult from TypeScript.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

from .hashing import hash_canonical, GENESIS_HASH


# ---------------------------------------------------------------------------
# Type aliases (mirroring LiteVerificationReasonCode union in bundle.ts)
# ---------------------------------------------------------------------------

REASON_CODES = frozenset({
    "MALFORMED_LITE_BUNDLE",
    "EMPTY_OR_MISSING_RECORDS",
    "CHAIN_INTEGRITY_FAILED",
    "MANIFEST_HASH_MISMATCH",
    "EXPECTED_REDACTION_NON_VERIFIABLE",
    "UNKNOWN_VERIFICATION_ERROR",
})


# ---------------------------------------------------------------------------
# Shape validation — mirrors validateLiteBundleShape()
# ---------------------------------------------------------------------------

def _is_object(value: Any) -> bool:
    return isinstance(value, dict)


def _validate_lite_bundle_shape(bundle: Any) -> Optional[str]:
    if not _is_object(bundle):
        return "Lite bundle must be an object."
    if not isinstance(bundle.get("bundle_version"), str):
        return "Field bundle_version must be a string."
    if not isinstance(bundle.get("exported_at_utc"), str):
        return "Field exported_at_utc must be a string."
    if not isinstance(bundle.get("passport_records"), list):
        return "Field passport_records must be an array."
    if not _is_object(bundle.get("manifest")):
        return "Field manifest must be an object."
    if not isinstance(bundle["manifest"].get("chain_hash"), str):
        return "Field manifest.chain_hash must be a string."

    for i, record in enumerate(bundle["passport_records"]):
        if not _is_object(record):
            return f"Record at index {i} must be an object."
        if not isinstance(record.get("sequence"), (int, float)):
            return f"Record at index {i} has invalid sequence type."
        if not isinstance(record.get("prev_hash"), str):
            return f"Record at index {i} has invalid prev_hash type."
        if not isinstance(record.get("record_hash"), str):
            return f"Record at index {i} has invalid record_hash type."
        if not isinstance(record.get("payload_hash"), str):
            return f"Record at index {i} has invalid payload_hash type."
        if not _is_object(record.get("payload")):
            return f"Record at index {i} has invalid payload shape."

        payload = record["payload"]
        if payload.get("type") == "checkpoint":
            if not isinstance(payload.get("checkpointType"), str):
                return f"Checkpoint record at index {i} is missing checkpointType."
            sp = payload.get("screenshotPolicy")
            if sp not in ("none", "selective", "always"):
                return f"Checkpoint record at index {i} has invalid screenshotPolicy."
            if not isinstance(payload.get("screenshotCaptured"), bool):
                return f"Checkpoint record at index {i} has invalid screenshotCaptured flag."
            sr = payload.get("screenshotReason")
            if sr is not None and not isinstance(sr, str):
                return f"Checkpoint record at index {i} has invalid screenshotReason type."

    return None


# ---------------------------------------------------------------------------
# Chain verification — mirrors verifyChain() in chain.ts
# ---------------------------------------------------------------------------

def _verify_chain(records: list[Any]) -> dict[str, Any]:
    for i, record in enumerate(records):
        expected_sequence = i
        expected_prev = GENESIS_HASH if i == 0 else records[i - 1]["record_hash"]

        if record["sequence"] != expected_sequence:
            return {"valid": False, "error": f"Sequence mismatch at index {i}"}
        if record["prev_hash"] != expected_prev:
            return {"valid": False, "error": f"prev_hash mismatch at index {i}"}

        rest = {k: v for k, v in record.items() if k != "record_hash"}
        recomputed = hash_canonical(rest)
        if recomputed != record["record_hash"]:
            return {"valid": False, "error": f"record_hash mismatch at index {i}"}

    return {"valid": True}


# ---------------------------------------------------------------------------
# Redaction assessment — mirrors assessExpectedRedactionFailure()
# ---------------------------------------------------------------------------

def _contains_redacted_marker(value: Any) -> bool:
    if value == "[REDACTED]":
        return True
    if isinstance(value, list):
        return any(_contains_redacted_marker(v) for v in value)
    if isinstance(value, dict):
        return any(_contains_redacted_marker(v) for v in value.values())
    return False


def _assess_expected_redaction(bundle: dict) -> dict[str, Any]:
    evidence: set[str] = set()

    if bundle.get("summary") == "[REDACTED]":
        evidence.add("bundle.summary is [REDACTED]")

    for record in bundle.get("passport_records", []):
        if record.get("actor_id") == "[REDACTED]":
            evidence.add("record.actor_id is [REDACTED]")
        payload = record.get("payload", {})
        if isinstance(payload, dict) and payload.get("redacted") is True:
            evidence.add("record.payload uses { redacted: true } marker")
        if _contains_redacted_marker(payload):
            evidence.add("record payload contains [REDACTED] marker values")

    evidence_list = sorted(evidence)
    expected_non_verifiable = len(evidence_list) > 0
    return {
        "expectedNonVerifiable": expected_non_verifiable,
        "evidence": evidence_list,
        "message": (
            "Failure is likely expected for a redacted share artifact; "
            "verify the original unredacted bundle for integrity evidence."
            if expected_non_verifiable
            else "No obvious redaction markers detected."
        ),
    }


# ---------------------------------------------------------------------------
# Summary / next-steps builders — mirrors buildFailSummary / buildNextSteps
# ---------------------------------------------------------------------------

def _build_fail_summary(reason_codes: list[str], redaction: dict) -> str:
    if "MALFORMED_LITE_BUNDLE" in reason_codes:
        return "Verification failed because Lite bundle structure is malformed."
    parts = []
    if "EMPTY_OR_MISSING_RECORDS" in reason_codes:
        parts.append("bundle has no records")
    if "CHAIN_INTEGRITY_FAILED" in reason_codes:
        parts.append("chain integrity check failed")
    if "MANIFEST_HASH_MISMATCH" in reason_codes:
        parts.append("manifest chain hash does not match terminal record hash")
    if not parts:
        parts.append("an unknown integrity check failed")
    base = f"Verification failed because {'; '.join(parts)}."
    if "EXPECTED_REDACTION_NON_VERIFIABLE" in reason_codes:
        return base + " Redaction markers indicate this may be an expected non-verifiable share artifact."
    if redaction.get("expectedNonVerifiable"):
        return base + " Redaction indicators were detected; confirm whether this is a redacted bundle."
    return base


def _build_next_steps(reason_codes: list[str], redaction: dict) -> list[str]:
    steps: list[str] = []
    if "MALFORMED_LITE_BUNDLE" in reason_codes:
        steps.append("Validate input JSON shape before verification and ensure required fields exist.")
    if "EMPTY_OR_MISSING_RECORDS" in reason_codes:
        steps.append("Re-export the bundle from source integration with recorded checkpoints present.")
    if "CHAIN_INTEGRITY_FAILED" in reason_codes or "MANIFEST_HASH_MISMATCH" in reason_codes:
        steps.append("Re-verify original artifact bytes and compare against known-good capture path.")
    if "EXPECTED_REDACTION_NON_VERIFIABLE" in reason_codes:
        steps.append("Use the original unredacted bundle for integrity verification and keep redacted copy for sharing only.")
    elif redaction.get("expectedNonVerifiable"):
        steps.append("If this artifact was intentionally redacted, treat FAIL as expected non-verifiable output and verify the original bundle.")
    steps.append("Interpret FAIL as artifact structure or integrity failure; it does not by itself prove runtime compromise or malicious behavior.")
    return steps


def _fail_with(checks: list, reason_codes: list[str], summary: str,
               next_steps: list[str], redaction_assessment: Optional[dict] = None) -> dict:
    result: dict[str, Any] = {
        "status": "FAIL",
        "summary": summary,
        "checks": checks,
        "reasonCodes": reason_codes,
        "nextSteps": next_steps,
    }
    if redaction_assessment is not None:
        result["redactionAssessment"] = redaction_assessment
    return result


# ---------------------------------------------------------------------------
# Public entry point — mirrors verifyLiteBundle()
# ---------------------------------------------------------------------------

def verify_lite_bundle(bundle: Any) -> dict[str, Any]:
    """Verify a Lite bundle. Mirrors verifyLiteBundle() in src/bundle.ts.

    Returns a dict with: status, summary, checks, reasonCodes, nextSteps,
    and optionally redactionAssessment.
    """
    malformed = _validate_lite_bundle_shape(bundle)
    if malformed:
        return _fail_with(
            checks=[{"name": "bundle_structure", "passed": False, "message": malformed}],
            reason_codes=["MALFORMED_LITE_BUNDLE"],
            summary="Verification failed because Lite bundle structure is malformed.",
            next_steps=["Validate JSON parsing and required top-level LiteBundle fields.",
                        "Ensure passport_records and manifest are present with expected primitive field types."],
        )

    records: list = bundle["passport_records"]
    manifest: dict = bundle["manifest"]

    if len(records) == 0:
        return _fail_with(
            checks=[{"name": "records_present", "passed": False, "message": "Lite bundle has no records."}],
            reason_codes=["EMPTY_OR_MISSING_RECORDS"],
            summary="Verification failed because Lite bundle has no records.",
            next_steps=["Confirm recording captured at least one checkpoint before finalize/export.",
                        "Re-run the integration flow and verify the original unmodified artifact."],
        )

    checks: list[dict] = []
    reason_codes: set[str] = set()

    chain = _verify_chain(records)
    checks.append({
        "name": "chain_integrity",
        "passed": bool(chain["valid"]),
        "message": chain.get("error"),
    })
    if not chain["valid"]:
        reason_codes.add("CHAIN_INTEGRITY_FAILED")

    if records:
        manifest_match = manifest["chain_hash"] == records[-1]["record_hash"]
        checks.append({
            "name": "manifest_chain_hash",
            "passed": manifest_match,
            "message": None if manifest_match else "Manifest chain_hash mismatch",
        })
        if not manifest_match:
            reason_codes.add("MANIFEST_HASH_MISMATCH")

    if all(c["passed"] for c in checks):
        return {
            "status": "PASS",
            "summary": "Verification passed. Lite artifact integrity checks succeeded.",
            "checks": checks,
            "reasonCodes": [],
            "nextSteps": ["Preserve original bundle bytes and checksums for repeat verification."],
        }

    redaction = _assess_expected_redaction(bundle)
    if redaction["expectedNonVerifiable"]:
        reason_codes.add("EXPECTED_REDACTION_NON_VERIFIABLE")

    if not reason_codes:
        reason_codes.add("UNKNOWN_VERIFICATION_ERROR")

    rc_list = list(reason_codes)
    return _fail_with(
        checks=checks,
        reason_codes=rc_list,
        summary=_build_fail_summary(rc_list, redaction),
        next_steps=_build_next_steps(rc_list, redaction),
        redaction_assessment=redaction if redaction["expectedNonVerifiable"] else None,
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Verify an OpenClaw Lite bundle JSON")
    parser.add_argument("bundle_file", help="Path to Lite bundle JSON")
    args = parser.parse_args()

    bundle = json.loads(Path(args.bundle_file).read_text(encoding="utf-8"))
    result = verify_lite_bundle(bundle)
    print(json.dumps(result, indent=2))
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
