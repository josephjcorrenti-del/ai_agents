import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.world_snapshot import snapshot, restore, inventory


class WorldSnapshot(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.world = root / "original"
        self.backup = root / "baseline"
        self.branch = root / "experiment"
        (self.world / "region").mkdir(parents=True)
        (self.world / "region" / "r.0.0.mca").write_bytes(b"example")
        (self.world / "level.dat").write_bytes(b"level")
        (self.world / "session.lock").touch()

    def save(self):
        snapshot(self.world, self.backup, "26.4.1", -9190498017197142049)

    def test_round_trip(self):
        self.save()
        restore(self.backup, self.branch)
        self.assertEqual(inventory(self.world), inventory(self.branch))
        self.assertFalse((self.branch / "session.lock").exists())
        (self.branch / "level.dat").write_bytes(b"modified")
        self.assertEqual(inventory(self.world), inventory(self.backup / "world"))

    def test_corruption(self):
        self.save()
        (self.backup / "world" / "level.dat").write_bytes(b"bad")
        with self.assertRaises(ValueError):
            restore(self.backup, self.branch)
        self.assertFalse(self.branch.exists())

    def test_no_overwrite(self):
        self.save()
        with self.assertRaises(FileExistsError):
            self.save()
        with self.assertRaises(FileExistsError):
            restore(self.backup, self.world)

    def test_link(self):
        (self.world / "pointer").symlink_to(self.world / "level.dat")
        with self.assertRaises(ValueError):
            self.save()

    def test_running_world(self):
        import fcntl
        with (self.world / "session.lock").open("r+b") as lock:
            fcntl.lockf(lock, fcntl.LOCK_EX)
            result = subprocess.run(
                [sys.executable, "scripts/world_snapshot.py", "snapshot",
                 self.world, self.backup, "--version", "test", "--seed", "1"],
                capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("temporarily unavailable", result.stderr)
            self.assertFalse(self.backup.exists())
