# OpenClaw Lite Python verifier

This package verifies Decision Passport Lite bundles offline. It does not create records, wrap OpenClaw calls, or enforce runtime policy; those recording APIs are in the TypeScript package.

## Install and verify

From the repository root:

```bash
python -m pip install -e python/lite_py
openclaw-lite-verify path/to/bundle.json
```

The command prints a JSON verification result and exits non-zero when verification fails. To run the synthetic example instead:

```bash
python python/lite_py/examples/example_verify_lite_bundle.py
```

## Python API

```python
import json
from pathlib import Path

from openclaw_lite.verifier import verify_lite_bundle

bundle = json.loads(Path("bundle.json").read_text(encoding="utf-8"))
result = verify_lite_bundle(bundle)
print(result["status"])
```

Verification checks bundle structure, record hashes, chain links, and the manifest chain hash. A `PASS` confirms artifact integrity only; it does not prove authorship, authorization, execution, or storage immutability.

## Tests

```bash
python -m pip install -e "python/lite_py[test]"
python -m pytest python/lite_py/tests
```

Python 3.10 or newer is supported.
