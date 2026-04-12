"""
Example: verify an OpenClaw Lite bundle from Python.

Usage:
    python examples/example_verify_lite_bundle.py [path/to/bundle.json]

If no file is given, a synthetic valid bundle is built and verified as a demo.
"""

from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timezone

from openclaw_lite.hashing import hash_canonical, GENESIS_HASH
from openclaw_lite.verifier import verify_lite_bundle


def _make_demo_bundle() -> dict:
    chain_id = str(uuid.uuid4())

    def make_record(seq: int, prev: str, payload: dict) -> dict:
        rec: dict = {
            "id": str(uuid.uuid4()),
            "chain_id": chain_id,
            "sequence": seq,
            "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "actor_id": "demo-agent",
            "actor_type": "ai_agent",
            "action_type": "AI_RECOMMENDATION",
            "payload": payload,
            "payload_hash": hash_canonical(payload),
            "prev_hash": prev,
        }
        return {**rec, "record_hash": hash_canonical(rec)}

    r0 = make_record(0, GENESIS_HASH, {"type": "reasoning_summary", "summary": "planning send_email"})
    r1 = make_record(1, r0["record_hash"], {"type": "tool_intent", "tool": "send_email", "args": {"to": "alice@example.com"}})
    r2 = make_record(2, r1["record_hash"], {
        "type": "checkpoint",
        "checkpointType": "send_email",
        "screenshotPolicy": "selective",
        "screenshotCaptured": False,
    })

    records = [r0, r1, r2]
    manifest = {
        "chain_id": chain_id,
        "record_count": 3,
        "first_record_id": r0["id"],
        "last_record_id": r2["id"],
        "chain_hash": r2["record_hash"],
    }
    return {
        "bundle_version": "1.4-openclaw-lite",
        "exported_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "captureMode": "event",
        "summary": "Demo: email intent with checkpoint",
        "passport_records": records,
        "manifest": manifest,
    }


def main() -> int:
    if len(sys.argv) > 1:
        import pathlib
        bundle = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
        print(f"Verifying bundle from file: {sys.argv[1]}")
    else:
        bundle = _make_demo_bundle()
        print("Verifying synthetic demo bundle...")

    result = verify_lite_bundle(bundle)

    print(f"\nStatus : {result['status']}")
    print(f"Summary: {result['summary']}")
    print(f"\nChecks ({len(result['checks'])}):")
    for check in result["checks"]:
        icon = "✓" if check["passed"] else "✗"
        msg = f"  — {check['message']}" if check.get("message") else ""
        print(f"  {icon} {check['name']}{msg}")

    if result["reasonCodes"]:
        print(f"\nReason codes: {result['reasonCodes']}")

    if result.get("redactionAssessment"):
        ra = result["redactionAssessment"]
        print(f"\nRedaction assessment: {ra['message']}")

    print(f"\nNext steps:")
    for step in result["nextSteps"]:
        print(f"  • {step}")

    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
