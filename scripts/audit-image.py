#!/usr/bin/env python3
"""Audit runtime notices and the exact paired corresponding-source image."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile


def docker(*arguments):
    return subprocess.check_output(["docker", *arguments], text=True).strip()


def copy_image(image, remote, destination):
    container = docker("create", image, "/source-artifact-inspection")
    try:
        subprocess.run(["docker", "cp", container + ":" + remote, str(destination)], check=True)
    finally:
        docker("rm", container)


def compare_sources(runtime, sources):
    inventory = runtime / "runtime-packages.tsv"
    if inventory.read_bytes() != (sources / "runtime-packages.tsv").read_bytes():
        raise ValueError("source artifact does not match the runtime package inventory")
    expected = set()
    for row in inventory.read_text().splitlines():
        binary, binary_version, source, version = row.split("\t")
        expected.add((source or binary.split(":")[0], version or binary_version))
    recorded = json.loads((sources / "ubuntu-sources.json").read_text())
    if {(row["source"], row["version"]) for row in recorded} != expected:
        raise ValueError("corresponding-source inventory is incomplete")
    for row in recorded:
        files = row["files"]
        if len(files) < 2 or not any(item["path"].endswith(".dsc") for item in files):
            raise ValueError("source package archive set is incomplete")
        for item in files:
            path = sources / item["path"]
            if not path.resolve().is_relative_to(sources.resolve()):
                raise ValueError("source archive path escapes the artifact")
            with path.open("rb") as stream:
                checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            if checksum != item["sha256"]:
                raise ValueError("source archive checksum mismatch: " + item["path"])


def audit(image, source_image=None, local=False):
    row = json.loads(docker("image", "inspect", image))[0]
    recorded_source = row["Config"]["Labels"]["dev.sparkrun.sources.image"]
    if not local and not re.fullmatch(r"ghcr\.io/spark-arena/sparkrun-rdma-test@sha256:[0-9a-f]{64}", recorded_source):
        raise ValueError("published runtime must identify an immutable source-image digest")
    source_image = source_image or recorded_source
    if source_image != recorded_source:
        raise ValueError("source-image argument differs from the runtime's recorded reference")
    with tempfile.TemporaryDirectory(prefix="rdma-image-audit-") as directory:
        root = Path(directory)
        copy_image(image, "/usr/share/sparkrun-rdma-test", root / "runtime")
        copy_image(image, "/usr/share/licenses/sparkrun-rdma-test", root / "licenses")
        copy_image(source_image, "/sources", root / "sources")
        for name in (
            "LICENSE",
            "NOTICE",
            "THIRD-PARTY-NOTICES.md",
            "third_party/cuda/LICENSE",
            "third_party/cuda/EULA.html",
            "cuda-package/copyright",
            "upstream/nccl/LICENSE.txt",
            "upstream/nccl/ThirdPartyNotices.txt",
            "upstream/nccl-tests/LICENSE.txt",
        ):
            if not (root / "licenses" / name).is_file() or not (root / "licenses" / name).stat().st_size:
                raise ValueError("missing runtime notice: " + name)
        if (root / "runtime/source-image.txt").read_text().strip() != recorded_source:
            raise ValueError("runtime source label and manifest disagree")
        compare_sources(root / "runtime", root / "sources")
        for line in (root / "runtime/upstream-revisions.tsv").read_text().splitlines():
            project, revision = line.split("\t")
            if not (root / "sources/upstream" / (project + "-" + revision + ".tar.gz")).is_file():
                raise ValueError("missing exact upstream source: " + project)
        subprocess.run(["sha256sum", "--check", "--quiet", "SHA256SUMS"], cwd=root / "sources", check=True)
    # No GPU or fabric is used by these checks. Driver functionality is tested
    # separately by sparkrun setup rdma-test on actual cluster hardware.
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--entrypoint",
            "bash",
            image,
            "-euc",
            "test -x /opt/nccl-tests/build/all_gather_perf; "
            "ldd /opt/nccl-tests/build/all_gather_perf > /tmp/rdma-linkage; "
            'if grep -q "not found" /tmp/rdma-linkage; then cat /tmp/rdma-linkage; exit 1; fi; '
            'ib_write_bw --version 2>&1 | grep -q "^Version:"',
        ],
        check=True,
    )
    print("Runtime notices, exact source pairing, source checksums, and CPU smoke checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--source-image")
    parser.add_argument("--local", action="store_true", help="allow a local source tag instead of an immutable publication pin")
    args = parser.parse_args()
    audit(args.image, args.source_image, args.local)
