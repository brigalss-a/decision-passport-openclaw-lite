"""
Example: inspect an OpenClaw action receipt from Python.

This shows how a Lite bundle carrying an action receipt (checkpoint) can be
loaded, inspected, and verified in Python — demonstrating that OpenClaw Lite
is consumable as a Python verification surface without any Node.js runtime.

Usage:
    python examples/example_openclaw_action_receipt.py
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from openclaw_lite.hashing import hash_canonical, GENESIS_HASH
from openclaw_lite.verifier import verify_lite_bundle


def build_action_receipt_bundle() -> dict:
    """Construct a minimal Lite bundle with a checkpoint action receipt."""
    chain_id = str(uuid.uuid4())
    ts = "2026-04-12T10:00:00.000Z"

    reasoning_payload = {
        "type": "reasoning_summary",
        "summary": "User requested file deletion. Assessed risk as HIGH.",
    }

    intent_payload = {
        "type": "tool_intent",
        "tool": "delete_file",
        "args": {"path": "/var/data/archive.tar.gz"},
        "riskHint": "high",
    }

    checkpoint_payload = {
        "type": "checkpoint",
        "checkpointType": "delete_file",
        "context": {
            "summary": "Requesting irreversible file deletion",
            "riskHint": "high",
            "target": "/var/data/archive.tar.gz",
        },
        "screenshotPolicy": "selective",
        "screenshotCaptured": False,
        "screenshotReason": "risk_threshold_met",
    }

    records = []
    prev_hash = GENESIS_HASH
    for seq, payload in enumerate([reasoning_payload, intent_payload, checkpoint_payload]):
        rec: dict = {
            "id": str(uuid.uuid4()),
            "chain_id": chain_id,
            "sequence": seq,
            "timestamp_utc": ts,
            "actor_id": "openclaw-agent",
            "actor_type": "ai_agent",
            "action_type": "AI_RECOMMENDATION",
            "payload": payload,
            "payload_hash": hash_canonical(payload),
            "prev_hash": prev_hash,
        }
        rec["record_hash"] = hash_canonical(rec)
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
        "exported_at_utc": ts,
        "captureMode": "checkpoint",
        "summary": "File deletion action with checkpoint receipt",
        "passport_records": records,
        "manifest": manifest,
    }


def inspect_action_receipts(bundle: dict) -> None:
    """Extract and display OpenClaw checkpoint receipts from a Lite bundle."""
    checkpoints = [
        r for r in bundle["passport_records"]
        if isinstance(r.get("payload"), dict)
        and r["payload"].get("type") == "checkpoint"
    ]
    print(f"Action receipts (checkpoints): {len(checkpoints)}")
    for cp in checkpoints:
        payload = cp["payload"]
        ctx = payload.get("context", {})
        print(f"\n  checkpoint_type : {payload.get('checkpointType')}")
        print(f"  risk_hint       : {ctx.get('riskHint', 'unspecified')}")
        print(f"  target          : {ctx.get('target', 'unspecified')}")
        print(f"  screenshot      : captured={payload.get('screenshotCaptured')}, "
              f"policy={payload.get('screenshotPolicy')}")
        print(f"  record_hash     : {cp['record_hash'][:16]}...")


def main() -> None:
    bundle = build_action_receipt_bundle()
    print("=== OpenClaw Action Receipt — Python Inspection ===\n")
    print(f"Bundle version : {bundle['bundle_version']}")
    print(f"Records        : {len(bundle['passport_records'])}")
    print(f"Summary        : {bundle.get('summary')}\n")

    inspect_action_receipts(bundle)

    print("\n=== Verification ===")
    result = verify_lite_bundle(bundle)
    print(f"Status : {result['status']}")
    print(f"Summary: {result['summary']}")
    for check in result["checks"]:
        icon = "✓" if check["passed"] else "✗"
        print(f"  {icon} {check['name']}")


if __name__ == "__main__":
    main()
