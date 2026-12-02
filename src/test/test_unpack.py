#!/usr/bin/env python3
"""unpack.py on uploaded exports, without images: needs zstd on PATH."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import px  # noqa: E402

spec = importlib.util.spec_from_file_location("unpack", HERE.parent / "check" / "unpack.py")
unpack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(unpack)

EXPORT = b'{"meta": {"exporter": {"name": "lean4export"}}}\n{"in": 1, "str": {"pre": 0, "str": "x"}}\n'


@unittest.skipUnless(shutil.which("zstd"), "needs zstd")
class Unpack(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "in").mkdir()
        (self.dir / "out").mkdir()
        px.IN, px.OUT = self.dir / "in", self.dir / "out"
        unpack.UPLOAD, unpack.EXPORT = px.IN / "job.export", px.OUT / "export"
        # The step's own PATH has zstd in /usr/bin; here it may be elsewhere.
        self.run_ = subprocess.run
        unpack.subprocess.run = lambda cmd, **kw: self.run_(cmd, **{**kw, "env": None})

    def tearDown(self):
        unpack.subprocess.run = self.run_
        shutil.rmtree(self.dir)

    def judge(self, upload: bytes):
        unpack.UPLOAD.write_bytes(upload)
        unpack.main()
        return json.loads((px.OUT / "verdict.json").read_text())

    def zstd(self, data: bytes, *args: str) -> bytes:
        return subprocess.run(["zstd", "-q", "-c", *args], input=data, stdout=subprocess.PIPE, check=True).stdout

    def test_accepts_an_export(self):
        self.assertEqual(self.judge(self.zstd(EXPORT))["status"], "accept")
        self.assertEqual(unpack.EXPORT.read_bytes(), EXPORT)

    def test_declines_a_truncated_file_and_keeps_no_half(self):
        packed = self.zstd(EXPORT * 1000)
        verdict = self.judge(packed[: len(packed) // 2])
        self.assertEqual((verdict["status"], verdict["reason"]), ("decline", "export_unreadable"))
        self.assertFalse(unpack.EXPORT.exists())

    def test_declines_what_isnt_zstd(self):
        self.assertEqual(self.judge(EXPORT)["reason"], "export_unreadable")

    def test_declines_a_window_over_the_limit(self):
        big = self.zstd(EXPORT, "--long=31", "-1")
        # Asks for 2 GiB of window; zstd refuses with the memory limit.
        verdict = self.judge(big)
        self.assertEqual(verdict["reason"], "export_unreadable")

    def test_declines_what_isnt_an_export(self):
        for data in (b"not json\n", b"[1, 2]\n", b""):
            verdict = self.judge(self.zstd(data))
            self.assertEqual((verdict["status"], verdict["reason"]), ("decline", "export_invalid"), data)
            self.assertFalse(unpack.EXPORT.exists())


if __name__ == "__main__":
    unittest.main()
