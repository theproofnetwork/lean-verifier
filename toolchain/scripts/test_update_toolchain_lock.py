#!/usr/bin/env python3
"""Regression tests for the updater's release selection."""

import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("updater", Path(__file__).with_name("update-toolchain-lock.py"))
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)


class Updates(unittest.TestCase):
    def setUp(self):
        self.lock = {
            "lean": {"version": "v4.34.0-rc2"},
            "mathlib_fixture": {"commit": "0" * 40},
            "tools": [
                {"name": "comparator", "repo": "leanprover/comparator", "commit": "1" * 40},
                {"name": "lean4export", "repo": "leanprover/lean4export", "commit": "2" * 40},
                {"name": "nanoda_bin", "repo": "ammkrn/nanoda_lib", "commit": "3" * 40},
            ],
        }
        self.tools = {tool["name"]: tool for tool in self.lock["tools"]}

    def check_lean(self, tags, allow_rc=False, missing_asset=False, wrong_exporter=False):
        versions = {sha: tag for tag, sha in tags}
        manifest = {"packages": [{"name": "lean4export", "type": "git",
                                   "url": "https://github.com/leanprover/lean4export", "rev": "e" * 40}]}

        selected = None

        def file(repo, commit, name):
            nonlocal selected
            if name == "lake-manifest.json":
                return json.dumps(manifest)
            if repo.endswith("/comparator"):
                selected = versions[commit]
            if wrong_exporter and repo.endswith("/lean4export"):
                return "leanprover/lean4:v4.33.0"
            return f"leanprover/lean4:{selected}"

        def asset(tag):
            if not missing_asset:
                return {"version": tag, "sha256": "a" * 64}

        with patch.object(updater, "tags", return_value=tags), patch.object(updater, "compare", return_value="ahead"), \
                patch.object(updater, "upstream_file", side_effect=file), \
                patch.object(updater, "lean_asset", side_effect=asset), \
                patch.object(updater, "github", return_value={"sha": "f" * 40}):
            return updater.update_lean(self.lock, self.tools, allow_rc)

    def test_prefers_stable_and_updates_related_pins_together(self):
        self.assertTrue(self.check_lean([("v4.36.0-rc1", "4" * 40), ("v4.35.0", "5" * 40)], allow_rc=True))
        self.assertEqual(self.lock["lean"], {"version": "v4.35.0", "sha256": "a" * 64})
        self.assertEqual(self.tools["comparator"]["commit"], "5" * 40)
        self.assertEqual(self.tools["lean4export"]["commit"], "e" * 40)
        self.assertEqual(self.lock["mathlib_fixture"]["commit"], "f" * 40)
        self.assertEqual(self.tools["nanoda_bin"]["commit"], "3" * 40)

    def test_rc_policy_does_not_replace_a_newer_pin_with_older_stable(self):
        candidates = [("v4.34.0-rc3", "4" * 40), ("v4.33.0", "5" * 40)]
        self.assertIsNone(self.check_lean(candidates))
        self.assertTrue(self.check_lean(candidates, allow_rc=True))
        self.assertEqual(self.lock["lean"]["version"], "v4.34.0-rc3")

    def test_skips_release_without_hash_or_matching_exporter(self):
        tag = [("v4.35.0", "5" * 40)]
        self.assertIsNone(self.check_lean(tag, missing_asset=True))
        self.assertIsNone(self.check_lean(tag, wrong_exporter=True))
        self.assertEqual(self.tools["comparator"]["commit"], "1" * 40)
        self.assertEqual(self.lock["lean"]["version"], "v4.34.0-rc2")

    def test_asset_requires_the_release_url_and_sha256(self):
        url = "https://github.com/leanprover/lean4/releases/download/v4.35.0/lean-4.35.0-linux.tar.zst"
        asset = {"name": "lean-4.35.0-linux.tar.zst", "browser_download_url": url, "digest": None}
        with patch.object(updater, "github", return_value={"draft": False, "assets": [asset]}):
            self.assertIsNone(updater.lean_asset("v4.35.0"))
            asset["digest"] = "sha256:" + "a" * 64
            self.assertEqual(updater.lean_asset("v4.35.0"),
                             {"version": "v4.35.0", "url": url, "sha256": "a" * 64})

    def test_kernel_updates_only_to_a_stable_descendant(self):
        tool = self.tools["nanoda_bin"]
        candidates = [("v1.2.0-rc1", "6" * 40), ("v1.1.0", "5" * 40), ("v1.0.0", "4" * 40)]
        with patch.object(updater, "tags", return_value=candidates), \
                patch.object(updater, "compare", side_effect=["diverged", "ahead"]) as compare:
            self.assertTrue(updater.update_kernel(tool))
        self.assertEqual(tool["commit"], "4" * 40)
        self.assertEqual([call.args[-1] for call in compare.call_args_list], ["5" * 40, "4" * 40])


if __name__ == "__main__":
    unittest.main()
