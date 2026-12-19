import argparse
import io
import unittest
from pathlib import Path
from unittest.mock import patch

from minecraft_interface import player


class SignInSession(unittest.TestCase):
    def session(self, commands, execute, ready=True):
        args = argparse.Namespace(action="session", config=player.ROOT / "config/mint.json", ui=None)
        terminal = io.StringIO(commands)
        terminal.isatty = lambda: True
        with (patch.object(player.sys, "stdin", terminal),
              patch.object(player.select, "select", return_value=([terminal] if ready else [], [], [])),
              patch.object(player, "execute", execute)):
            return player.run(args)

    def test_reuse_and_cleanup(self):
        calls = []

        async def execute(config, action, direction, cache):
            marker = Path(cache) / "fixture"
            self.assertEqual(marker.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual(marker.exists(), bool(calls))
            marker.touch()
            calls.append((action, direction, cache))
            return 0

        self.assertEqual(self.session("inspect\nwalk nowhere\nwalk east\nexit\n", execute), 0)
        folder = calls[0][2]
        self.assertEqual(calls, [("inspect", "auto", folder), ("walk", "east", folder)])
        self.assertFalse(Path(folder).exists())

    def test_failed_action_closes_session(self):
        paths = []

        async def fail(config, action, direction, cache):
            paths.append(Path(cache))
            return 1

        self.assertEqual(self.session("inspect\nwalk\n", fail), 1)
        self.assertEqual(len(paths), 1)
        self.assertFalse(paths[0].exists())

    def test_idle_and_eof(self):
        self.assertEqual(self.session("walk\n", None, ready=False), 0)
        self.assertEqual(self.session("", None), 0)
