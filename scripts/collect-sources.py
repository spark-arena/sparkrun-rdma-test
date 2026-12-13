#!/usr/bin/env python3
"""Download authenticated, exact Ubuntu sources for the recorded runtime set."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess


def source_packages(manifest):
    packages = set()
    for line in manifest.read_text().splitlines():
        binary, binary_version, source, version = line.split("\t")
        source, version = source or binary.split(":")[0], version or binary_version
        if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", source) or not version or any(c.isspace() for c in version):
            raise ValueError("invalid source package identity: " + line)
        packages.add((source, version))
    if not packages:
        raise ValueError("runtime package inventory is empty")
    return sorted(packages)


def enable_source_repositories(root):
    changed = False
    paths = [root / "sources.list", *sorted((root / "sources.list.d").glob("*.list")), *sorted((root / "sources.list.d").glob("*.sources"))]
    for path in paths:
        if not path.exists():
            continue
        text = path.read_text()
        if path.suffix == ".sources":
            text, count = re.subn(r"(?m)^Types:[ \t]*deb[ \t]*$", "Types: deb deb-src", text)
            changed |= bool(count)
        else:
            lines = text.splitlines()
            additions = ["deb-src " + line[4:] for line in lines if line.startswith("deb ") and "deb-src " + line[4:] not in lines]
            text += "\n" + "\n".join(additions) + "\n"
            changed |= bool(additions)
        path.write_text(text)
    if not changed and not any("deb-src" in path.read_text() for path in paths if path.exists()):
        raise RuntimeError("no source repositories could be enabled")


def fetch_source(package, output):
    name, version = package
    directory = output / "ubuntu" / (name + "-" + hashlib.sha256(version.encode()).hexdigest()[:12])
    directory.mkdir(parents=True, exist_ok=True)
    # No unauthenticated fallback. apt validates downloads against the signed
    # Sources indexes; any unavailable exact version stops publication.
    subprocess.run(["apt-get", "source", "--download-only", "--only-source", name + "=" + version], cwd=directory, check=True)
    files = sorted(path for path in directory.iterdir() if path.is_file())
    if not any(path.suffix == ".dsc" for path in files) or len(files) < 2:
        raise RuntimeError("incomplete corresponding source for " + name + "=" + version)
    inventory = []
    for path in files:
        with path.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        inventory.append({"path": str(path.relative_to(output)), "sha256": checksum})
    return {"source": name, "version": version, "files": inventory}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--apt-root", type=Path, default=Path("/etc/apt"))
    args = parser.parse_args()
    packages = source_packages(args.manifest)
    enable_source_repositories(args.apt_root)
    subprocess.run(["apt-get", "update"], check=True)
    args.output.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        inventory = list(pool.map(lambda package: fetch_source(package, args.output), packages))
    (args.output / "ubuntu-sources.json").write_text(json.dumps(inventory, indent=2) + "\n")


if __name__ == "__main__":
    main()
