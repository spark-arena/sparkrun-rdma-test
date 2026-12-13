"""Standalone equivalents of Sparkrun's original image/build contract checks."""

import json
from pathlib import Path
import subprocess
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]


def inputs():
    keys = "IMAGE_REPO IMAGE_TAG NCCL_VERSION NCCL_COMMIT NCCL_TESTS_VERSION NCCL_TESTS_COMMIT CUDA_BUILD_IMAGE RUNTIME_BASE_IMAGE NVCC_GENCODE".split()
    # Use argv to avoid quoting nested Python strings in a shell command.
    script = 'set -a; source ./image.env; set +a; exec python3 -c "$1"'
    code = "import json,os;print(json.dumps({key:os.environ[key] for key in " + repr(keys) + "}))"
    return json.loads(subprocess.check_output(["bash", "-c", script, "image-inputs", code], cwd=ROOT, text=True))


class ImageContractTests(unittest.TestCase):
    def test_input_pins_and_notice_snapshots_agree(self):
        env = inputs()
        manifest = json.loads((ROOT / "third_party/manifest.json").read_text())
        self.assertEqual(env["NCCL_COMMIT"], manifest["nccl"]["revision"])
        self.assertEqual(env["NCCL_TESTS_COMMIT"], manifest["nccl-tests"]["revision"])
        for key in ("NCCL_COMMIT", "NCCL_TESTS_COMMIT"):
            self.assertRegex(env[key], r"^[0-9a-f]{40}$")
        for key in ("CUDA_BUILD_IMAGE", "RUNTIME_BASE_IMAGE"):
            self.assertRegex(env[key], r"@sha256:[0-9a-f]{64}$")
        self.assertTrue(env["IMAGE_TAG"].startswith("nccl-" + env["NCCL_VERSION"].lstrip("v") + "-r"))

    def test_bash_sourcing_keeps_all_gpu_architectures(self):
        for architecture in ("sm_90", "sm_100", "sm_120", "sm_121"):
            self.assertIn(architecture, inputs()["NVCC_GENCODE"])

    def test_stage_args_do_not_shadow_ngc_environment(self):
        seen_from = False
        reserved = {"NCCL_VERSION", "CUDA_VERSION", "CUDA_HOME", "PATH", "LD_LIBRARY_PATH", "NVIDIA_VISIBLE_DEVICES"}
        for line in (ROOT / "Dockerfile").read_text().splitlines():
            if line.startswith("FROM "):
                seen_from = True
            if seen_from and line.startswith("ARG "):
                self.assertNotIn(line.split()[1].split("=")[0], reserved)

    def test_runtime_remains_lean_and_both_suites_are_link_checked(self):
        text = (ROOT / "Dockerfile").read_text()
        self.assertIn("FROM runtime-packages AS runtime", text)
        self.assertIn("FROM scratch AS sources", text)
        self.assertIn("MPI=1", text)
        self.assertRegex(text, r"(?m)^\s+perftest ")
        self.assertIn("test -x /opt/nccl-tests/build/all_gather_perf", text)
        self.assertIn("ldconfig", text)
        self.assertIn("NVIDIA_DRIVER_CAPABILITIES=compute,utility", text)
        self.assertIn("/staging/cuda/", text)
        self.assertNotRegex(text, r"(?m)^ENTRYPOINT")

    def test_sources_are_captured_before_upstream_builds(self):
        text = (ROOT / "Dockerfile").read_text()
        self.assertLess(text.index("collect-upstream /opt/nccl nccl"), text.index("make -C /opt/nccl "))
        self.assertLess(text.index("collect-upstream /opt/nccl-tests nccl-tests"), text.index("make -C /opt/nccl-tests "))
        self.assertIn('rev-parse HEAD)" = "${NCCL_GIT_SHA}"', text)
        self.assertIn('rev-parse HEAD)" = "${NCCL_TESTS_GIT_SHA}"', text)
        self.assertNotIn("CXXFLAGS=", "\n".join(line for line in text.splitlines() if not line.startswith("#")))

    def test_local_and_ci_builds_wire_the_same_source_pins(self):
        helper = (ROOT / "build.sh").read_text()
        workflow = (ROOT / ".github/workflows/rdma-test-image.yml").read_text()
        for key, env in (
            ("NCCL_GIT_REF", "NCCL_VERSION"),
            ("NCCL_GIT_SHA", "NCCL_COMMIT"),
            ("NCCL_TESTS_GIT_REF", "NCCL_TESTS_VERSION"),
            ("NCCL_TESTS_GIT_SHA", "NCCL_TESTS_COMMIT"),
        ):
            self.assertIn(key + "=$" + env, helper)
            self.assertIn(key + "=${{ env." + env + " }}", workflow)
        self.assertNotIn("docker/rdma-test", workflow)
        self.assertIn("runner: ubuntu-24.04-arm", workflow)
        self.assertIn("runner: ubuntu-24.04", workflow)
        self.assertNotIn("setup-qemu", workflow)
        self.assertIn("sbom: ${{ env.PUSH == 'true' }}", workflow)
        self.assertIn("'mode=max'", workflow)
        self.assertIn("audit-image.py", workflow)
        self.assertIn("SOURCE_IMAGE_REF=${{ env.SOURCE_REF }}", workflow)

    def test_workflow_shell_blocks_parse(self):
        lines = (ROOT / ".github/workflows/rdma-test-image.yml").read_text().splitlines()
        checked = 0
        for index, line in enumerate(lines):
            if line.strip() != "run: |":
                continue
            indent = len(line) - len(line.lstrip())
            body = []
            for following in lines[index + 1 :]:
                if following.strip() and len(following) - len(following.lstrip()) <= indent:
                    break
                body.append(following)
            script = textwrap.dedent("\n".join(body)) + "\n"
            with self.subTest(line=index + 1):
                result = subprocess.run(["bash", "-n"], input=script, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
            checked += 1
        self.assertGreater(checked, 0)

    def test_build_help_works_from_another_directory(self):
        result = subprocess.run([str(ROOT / "build.sh"), "--help"], cwd="/tmp", capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Usage:", result.stdout)


if __name__ == "__main__":
    unittest.main()
