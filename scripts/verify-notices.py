#!/usr/bin/env python3
"""Verify that retained upstream legal files match the recorded snapshots."""

import hashlib
import json
from pathlib import Path


def verify(root):
    manifest = json.loads((root / "third_party/manifest.json").read_text())
    for project, entry in manifest.items():
        for name, expected in entry["files"].items():
            path = root / "third_party" / project / name
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError("modified or missing upstream notice: " + str(path))
    for name in ("LICENSE", "NOTICE", "THIRD-PARTY-NOTICES.md"):
        if not (root / name).is_file():
            raise ValueError("missing project legal file: " + name)
    print("Upstream legal snapshots verified")


if __name__ == "__main__":
    verify(Path(__file__).resolve().parents[1])
