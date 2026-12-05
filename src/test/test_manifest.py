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

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "check"))
from statement import MAX_TEXT, preview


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


    def test_preview_and_submission_methods_are_published(self):
        manifest_ = manifest()
        methods = manifest_["submissionMethods"]
        self.assertEqual(methods["repository"]["entrypoint"], "verify")
        self.assertEqual(methods["export"]["entrypoint"], "verify_export")
        challenge = manifest_["entrypoints"]["check_challenge"]
        self.assertIn("ask.preview", challenge["evidence"])
        self.assertNotIn("ask.preview", challenge["results"].values())
        self.assertEqual(manifest_["presentation"]["challenge"]["statement"]["source"]["ref"], "ask.preview")

    def test_preview_follows_the_declaration_and_its_comment(self):
        source = "import Mathlib\n\nnamespace Math\n\n/-- The goal. -/\n@[simp]\ntheorem goal : True := by\n  trivial\n\nend Math\n"
        rendered = preview(source, "Math.goal", "Challenge/Main.lean")
        self.assertEqual(rendered["text"], "/-- The goal. -/\n@[simp]\ntheorem goal : True := by\n  trivial")
        self.assertEqual(rendered["location"], {"path": "Challenge/Main.lean", "startLine": 5, "endLine": 8})

    def test_preview_ignores_comments_and_bounds_ambiguous_source(self):
        source = "/-\ntheorem goal : False := by sorry\n-/\n" + "theorem goal : True := by trivial\n"
        self.assertEqual(preview(source, "Math.goal", "C.lean")["location"]["startLine"], 4)
        other = "theorem goal : True := by trivial\n" * 1000
        self.assertEqual(len(preview(other, "Math.goal", "C.lean")["text"]), MAX_TEXT)
        self.assertEqual(preview(None, "Math.goal", "C.lean"), {})

    def test_answer_check_reuses_the_comparison_groups_export(self):
        for name in ("verify", "verify_export"):
            steps = {step["name"]: step for step in manifest()["entrypoints"][name]["steps"]}
            self.assertEqual(steps["answers"]["group"], steps["comparator"]["group"])
            self.assertTrue(set(steps["answers"]["inputs"]) <= set(steps["comparator"]["inputs"]))
            self.assertTrue(steps["answers"]["check"])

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
