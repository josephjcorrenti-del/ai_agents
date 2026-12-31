import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from minecraft_knowledge.resolver import ROOT, resolve
from minecraft_knowledge.watch import Watch


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name) / "knowledge"
        shutil.copytree(ROOT, self.root)
        self.now = 0
        self.watch = Watch(lambda: resolve(agent="eve", root=self.root), self.root, clock=lambda: self.now)

    def later(self, seconds=6):
        self.now += seconds
        return self.watch.poll()

    def edit(self, change, name="minecraft/policy.json"):
        path = self.root / name
        value = json.loads(path.read_text())
        change(value)
        path.write_text(json.dumps(value))

    def test_a_change_counts_once_when_the_files_are_quiet(self):
        self.assertIsNone(self.later())
        self.edit(lambda p: p["goals"].update(plenty=3))
        self.assertIsNone(self.later())  # Somebody may still be writing.
        self.assertEqual(self.later().policy["goals"]["plenty"], 3)
        self.assertIsNone(self.later())
        self.assertIsNone(self.later())

    def test_a_mistake_is_told_once_and_mending_it_helps(self):
        good = (self.root / "minecraft/policy.json").read_text()
        (self.root / "minecraft/policy.json").write_text(good[:-20])
        self.assertIsNone(self.later())
        with self.assertRaises(ValueError):
            self.later()
        self.assertIsNone(self.later())
        (self.root / "minecraft/policy.json").write_text(good)
        os.utime(self.root / "minecraft/policy.json", ns=(1, 1))
        self.assertIsNone(self.later())
        self.assertIsNotNone(self.later())

    def test_json_cannot_raise_the_limits_in_the_code(self):
        for kind, far in dict(explore=1201, tunnels=161, caves=111).items():
            def change(policy):
                policy["ranges"]["steps"][kind][-1]["far"] = far
            with self.subTest(kind):
                good = (self.root / "minecraft/policy.json").read_text()
                self.edit(change)
                self.later()
                with self.assertRaises(ValueError):
                    self.later()
                (self.root / "minecraft/policy.json").write_text(good)
                self.later(), self.later()


if __name__ == "__main__":
    unittest.main()
