"""Serialized check verdicts must fit the executor's file reader."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import px


class Verdict(unittest.TestCase):
    def test_unicode_and_escaped_previews(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(px, "OUT", Path(directory)):
            for message in ("😀" * 9000, "\0" * 15000):
                with self.subTest(character=message[0]):
                    px.verdict("accept", "ok", message)
                    raw = (px.OUT / "verdict.json").read_bytes()
                    self.assertLessEqual(len(raw), 65536)
                    verdict = json.loads(raw)
                    self.assertEqual((verdict["status"], verdict["reason"]), ("accept", "ok"))
                    if message.startswith("😀"):
                        self.assertEqual(verdict["message"], message)
                    else:
                        self.assertTrue(verdict["message"].endswith("…"))
                        self.assertTrue(message.startswith(verdict["message"][:-1]))


if __name__ == "__main__":
    unittest.main()
