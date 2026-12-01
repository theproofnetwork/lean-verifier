#!/usr/bin/env python3
"""Every group of the manifest fits the platform's machine. Was a test of proofexchange.org (platform/tests/unit/
machine.test.ts) until the verifier moved here (#167 there). Reads the machine from the proofexchange.org checkout
that PROOFEXCHANGE names, by default one beside this repository, as test_verifier.py does."""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLATFORM = Path(os.environ.get("PROOFEXCHANGE", HERE.parents[2] / "proofexchange.org"))


def machine():
    source = (PLATFORM / "platform/src/verify-worker/machine.ts").read_text()
    match = re.search(r"capacity:\s*\{\s*cpus:\s*([\d_]+),\s*memoryMb:\s*([\d_]+),\s*diskMb:\s*([\d_]+)\s*\}", source)
    assert match, "MACHINE.capacity in machine.ts"
    return dict(zip(("cpus", "memoryMb", "diskMb"), (int(n.replace("_", "")) for n in match.groups())))


def manifest():
    images = ["x/build@sha256:" + "a" * 64, "x/check@sha256:" + "b" * 64]
    return json.loads(subprocess.check_output([sys.executable, HERE.parent / "make_manifest.py", *images]))


class Manifest(unittest.TestCase):
    def test_groups_fit_the_machine(self):
        manifest_ = manifest()
        capacity = machine()
        self.assertTrue(manifest_["groups"])
        for name, group in manifest_["groups"].items():
            for which in ("min", "default"):
                for resource, most in capacity.items():
                    self.assertLessEqual(group[which][resource], most, f"{name}.{which}.{resource}")


    def test_I33_verify_export_runs_the_same_checks_as_verify(self):
        # Was platform/tests/unit/export-upload.test.ts there (proofexchange.org#33): an uploaded export goes through
        # `unpack`, then every trusted check of `verify` but the two that read a repository; nothing untrusted runs.
        entrypoints = manifest()["entrypoints"]
        checks = lambda name: [s["name"] for s in entrypoints[name]["steps"] if s.get("check") and not s.get("untrusted")]
        self.assertTrue(all(not s.get("untrusted") for s in entrypoints["verify_export"]["steps"]))
        want = ["unpack"] + [n for n in checks("verify") if n not in ("ask", "toolchain")]
        self.assertEqual(checks("verify_export"), want)

if __name__ == "__main__":
    unittest.main()
