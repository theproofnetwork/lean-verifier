#!/usr/bin/env python3
"""`unpack` on its own (proofexchange.org#33): only zstd and Python, no images. A file that can't be judged ends without a
rejection, with its reason (I33-AC2)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "check"))
import unpack  # noqa: E402

unpack.PATH = os.environ["PATH"]

META = {"meta": {"exporter": {"name": "lean4export", "version": "3.1.0"},
                 "lean": {"githash": "abc", "version": "4.34.0-rc2"}, "format": {"version": "3.1.0"}}}
LINES = [json.dumps(META), '{"in":1,"str":{"pre":0,"str":"Nat"}}', '{"il":1,"succ":0}']


class Unpack(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.init = self.root / "init.export"
        self.init.write_text("\n".join(LINES) + "\n")

    def upload(self, text, *zstd):
        plain, packed = self.root / "e.ndjson", self.root / "e.zst"
        plain.write_bytes(text if isinstance(text, bytes) else text.encode())
        subprocess.run(["zstd", "-q", "-f", *zstd, str(plain), "-o", str(packed)], check=True)
        return packed

    def unfit(self, src, **kw):
        with self.assertRaises(unpack.Unfit) as e:
            unpack.unpack(src, self.root / "out", self.init, **kw)
        return e.exception.reason

    def test_I33_AC2_a_whole_export_of_our_versions_passes_unchanged(self):
        text = "\n".join(LINES) + "\n"
        n = unpack.unpack(self.upload(text), self.root / "out", self.init)
        self.assertEqual(n, len(text))
        self.assertEqual((self.root / "out").read_text(), text)

    def test_I33_AC2_a_file_that_is_not_zstd_is_unreadable(self):
        plain = self.root / "plain"
        plain.write_text("\n".join(LINES) + "\n")
        self.assertEqual(self.unfit(plain), "export_unreadable")

    def test_I33_AC2_a_truncated_or_corrupt_file_is_unreadable(self):
        packed = self.upload(("\n".join(LINES) + "\n") * 2000)
        data = packed.read_bytes()
        cut = self.root / "cut.zst"
        cut.write_bytes(data[: len(data) // 2])
        self.assertEqual(self.unfit(cut), "export_unreadable")
        bad = bytearray(data)
        bad[len(bad) // 2] ^= 0xFF
        cut.write_bytes(bytes(bad))
        self.assertEqual(self.unfit(cut), "export_unreadable")

    def test_I33_AC2_another_exporter_or_lean_is_refused_with_ours(self):
        other = json.loads(LINES[0])
        other["meta"]["lean"]["version"] = "4.36.0"
        reason = self.unfit(self.upload("\n".join([json.dumps(other), *LINES[1:]]) + "\n"))
        self.assertEqual(reason, "export_version")
        self.assertEqual(self.unfit(self.upload("\n".join(LINES[1:]) + "\n")), "export_version")

    def test_I33_AC2_too_large_once_decompressed(self):
        text = "\n".join(LINES) + "\n" + '{"x":0}\n' * 10_000
        self.assertEqual(self.unfit(self.upload(text), max_bytes=50_000), "export_too_large")

    def test_I33_AC2_a_cut_off_or_malformed_export_is_malformed(self):
        self.assertEqual(self.unfit(self.upload("\n".join(LINES))), "export_malformed")
        self.assertEqual(self.unfit(self.upload("\n".join([*LINES, "{not json"]) + "\n")), "export_malformed")
        self.assertEqual(self.unfit(self.upload("\n".join([*LINES, "[1, 2]"]) + "\n")), "export_malformed")
        self.assertEqual(self.unfit(self.upload(b"")), "export_malformed")


if __name__ == "__main__":
    unittest.main()
