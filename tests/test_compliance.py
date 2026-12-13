"""Real source-archive checks and isolated source/pairing failure scenarios."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / (name + ".py"))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


sources = module("collect-sources")
audit = module("audit-image")
notices = module("verify-notices")


class SourceCollectionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def test_source_identity_is_exact_and_deduplicated(self):
        path = self.root / "runtime.tsv"
        path.write_text("liba:arm64\t2.0-1\ta\t2:2.0-1\nlibb\t2.0-1\ta\t2:2.0-1\nsolo\t1.2-3\t\t\n")
        self.assertEqual(sources.source_packages(path), [("a", "2:2.0-1"), ("solo", "1.2-3")])

    def test_empty_inventory_fails(self):
        path = self.root / "empty.tsv"
        path.touch()
        with self.assertRaisesRegex(ValueError, "empty"):
            sources.source_packages(path)

    def test_repositories_preserve_signing_configuration(self):
        directory = self.root / "sources.list.d"
        directory.mkdir()
        path = directory / "ubuntu.sources"
        path.write_text("Types: deb\nURIs: https://archive.example/ubuntu\nSuites: noble\nSigned-By: /trusted/keyring.gpg\n")
        sources.enable_source_repositories(self.root)
        self.assertIn("Types: deb deb-src\n", path.read_text())
        self.assertIn("Signed-By: /trusted/keyring.gpg", path.read_text())
        first = path.read_text()
        sources.enable_source_repositories(self.root)
        self.assertEqual(path.read_text(), first)

    def test_traditional_repositories_are_idempotent(self):
        path = self.root / "sources.list"
        path.write_text("deb [signed-by=/trusted/key.gpg] https://archive.example noble main\n")
        sources.enable_source_repositories(self.root)
        first = path.read_text()
        sources.enable_source_repositories(self.root)
        self.assertEqual(path.read_text().count("deb-src "), 1)
        self.assertIn("signed-by=/trusted/key.gpg", first)

    def test_no_repository_is_an_error(self):
        with self.assertRaisesRegex(RuntimeError, "source repositories"):
            sources.enable_source_repositories(self.root)

    def test_exact_source_download_has_checksums(self):
        def download(argv, cwd, check):
            self.assertEqual(argv[-1], "example=2:1.0-3ubuntu1")
            self.assertIn("--download-only", argv)
            self.assertNotIn("--allow-unauthenticated", argv)
            self.assertTrue(check)
            (cwd / "example.dsc").write_bytes(b"dsc")
            (cwd / "example.orig.tar.xz").write_bytes(b"source")

        with patch.object(sources.subprocess, "run", download):
            result = sources.fetch_source(("example", "2:1.0-3ubuntu1"), self.root)
        self.assertEqual(result["version"], "2:1.0-3ubuntu1")
        self.assertEqual({row["sha256"] for row in result["files"]}, {hashlib.sha256(value).hexdigest() for value in (b"dsc", b"source")})

    def test_missing_source_archive_fails(self):
        def download(argv, cwd, check):
            (cwd / "example.dsc").write_bytes(b"dsc")

        with patch.object(sources.subprocess, "run", download), self.assertRaisesRegex(RuntimeError, "incomplete"):
            sources.fetch_source(("example", "1.0"), self.root)

    def test_unavailable_or_unauthenticated_source_never_falls_back(self):
        with patch.object(sources.subprocess, "run", side_effect=subprocess.CalledProcessError(100, "apt-get")):
            with self.assertRaises(subprocess.CalledProcessError):
                sources.fetch_source(("example", "1.0"), self.root)

    def test_pairing_rejects_different_runtime_versions(self):
        runtime, source = self.root / "runtime", self.root / "sources"
        runtime.mkdir()
        source.mkdir()
        (runtime / "runtime-packages.tsv").write_text("liba\t1\ta\t1\n")
        (source / "runtime-packages.tsv").write_text("liba\t2\ta\t2\n")
        with self.assertRaisesRegex(ValueError, "does not match"):
            audit.compare_sources(runtime, source)

    def test_pairing_requires_every_source_package(self):
        runtime, source = self.root / "runtime", self.root / "sources"
        runtime.mkdir()
        source.mkdir()
        for directory in (runtime, source):
            (directory / "runtime-packages.tsv").write_text("liba\t1\ta\t1\n")
        (source / "ubuntu-sources.json").write_text("[]")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            audit.compare_sources(runtime, source)
        (source / "ubuntu-sources.json").write_text('[{"source":"a","version":"1","files":[]}]')
        with self.assertRaisesRegex(ValueError, "incomplete"):
            audit.compare_sources(runtime, source)
        files = []
        for name, data in (("a.dsc", b"dsc"), ("a.tar.xz", b"archive")):
            (source / name).write_bytes(data)
            files.append({"path": name, "sha256": hashlib.sha256(data).hexdigest()})
        (source / "ubuntu-sources.json").write_text(json.dumps([{"source": "a", "version": "1", "files": files}]))
        audit.compare_sources(runtime, source)
        (source / "a.tar.xz").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            audit.compare_sources(runtime, source)

    def test_real_git_archive_preserves_source_and_all_notices(self):
        checkout, staging = self.root / "checkout", self.root / "staging with spaces"
        checkout.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-C", str(checkout), *args], text=True, stderr=subprocess.DEVNULL).strip()

        git("init")
        git("config", "user.name", "Archive test")
        git("config", "user.email", "archive@example.invalid")
        (checkout / "LICENSE.txt").write_text("Fixture license\n")
        (checkout / "ThirdPartyNotices.txt").write_text("Fixture third-party notice\n")
        (checkout / "source.cc").write_text("/* Copyright Fixture; all rights reserved. */\nint value = 1;\n")
        git("add", ".")
        git("commit", "-m", "fixture")
        revision = git("rev-parse", "HEAD")
        subprocess.run(
            ["bash", str(ROOT / "scripts/collect-upstream.sh"), str(checkout), "fixture", revision],
            env={**os.environ, "STAGING_DIR": str(staging)},
            check=True,
        )
        archive = staging / "sources/upstream" / ("fixture-" + revision + ".tar.gz")
        with tarfile.open(archive) as stream:
            self.assertIn("fixture/source.cc", stream.getnames())
            self.assertNotIn("fixture/.git", stream.getnames())
        self.assertEqual((staging / "licenses/fixture/ThirdPartyNotices.txt").read_text(), "Fixture third-party notice\n")
        self.assertIn("Copyright Fixture", (staging / "licenses/fixture/SOURCE-HEADERS.txt").read_text())


class LegalSnapshotTests(unittest.TestCase):
    def test_exact_upstream_legal_snapshots(self):
        notices.verify(ROOT)

    def test_modified_notice_is_rejected(self):
        import shutil

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / "third_party", root / "third_party")
            path = root / "third_party/nccl/LICENSE.txt"
            path.write_bytes(path.read_bytes() + b"modified")
            with self.assertRaisesRegex(ValueError, "modified"):
                notices.verify(root)


if __name__ == "__main__":
    unittest.main()
