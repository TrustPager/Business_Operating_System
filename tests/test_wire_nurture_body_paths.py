"""wire-nurture-sequence: a body_file must stay inside the sequence file's folder, and an unsafe
skill name is an error in tools/run.py. Offline: no network, no key.

Run:
    BOS_OFFLINE=1 python -m unittest tests.test_wire_nurture_body_paths
"""

import json
import subprocess
import sys
import tempfile
import unittest
from importlib import util as importutil
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))


def _load_fetch():
    spec = importutil.spec_from_file_location("wns_fetch", REPO / "skills" / "wire-nurture-sequence" / "fetch.py")
    mod = importutil.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BodyFilePaths(unittest.TestCase):
    def setUp(self):
        self.mod = _load_fetch()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = self.root / "seq"
        self.folder.mkdir()
        (self.folder / "day-0.txt").write_text("Hello there", encoding="utf-8")
        (self.root / "secret.json").write_text('{"api_key": "SECRET"}', encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _file(self, body_file):
        path = self.folder / "sequence.json"
        path.write_text(json.dumps({"sequence": "S", "steps": [
            {"name": "A", "day": 0, "subject": "Hi", "body_file": body_file}]}), encoding="utf-8")
        return str(path)

    def test_file_next_to_sequence_is_read(self):
        spec = self.mod.load_file(self._file("day-0.txt"))
        self.assertEqual(spec["steps"][0]["body"], "Hello there")
        self.assertTrue(spec["steps"][0]["body_source"].endswith("day-0.txt"))

    def test_parent_folder_is_refused(self):
        with self.assertRaises(self.mod.BOSError) as ctx:
            self.mod.load_file(self._file("../secret.json"))
        self.assertIn("outside", str(ctx.exception))

    def test_absolute_path_is_refused(self):
        with self.assertRaises(self.mod.BOSError) as ctx:
            self.mod.load_file(self._file(str((self.root / "secret.json").resolve())))
        self.assertIn("absolute", str(ctx.exception))


class UnsafeSkillName(unittest.TestCase):
    def test_unsafe_skill_name_is_an_error(self):
        for name in ("../skills/send-email", "skills/send-email", "..", "a\\b"):
            proc = subprocess.run([sys.executable, str(REPO / "tools" / "run.py"), name],
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2, name)
            self.assertIn("unsafe skill name", proc.stderr, name)


if __name__ == "__main__":
    unittest.main()
