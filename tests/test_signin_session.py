import argparse
import io
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from minecraft_interface import player


class SignInSession(unittest.TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.enterContext(patch.object(Path, "home", return_value=Path(home.name)))

    def session(self, commands, execute, ready=True):
        args = argparse.Namespace(action="session", config=player.ROOT / "tests/fixtures/player.json", ui=None)
        terminal = io.StringIO(commands)
        terminal.isatty = lambda: True
        from minecraft_interface.configuration import Configuration
        config = Configuration(__import__("json").loads(args.config.read_text()))
        config._binding = dict(config)
        config._trial = True
        with (patch.object(player, "from_args", return_value=config),
              patch.object(player.sys, "stdin", terminal),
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
        self.assertTrue(Path(folder).exists())

    def test_failed_action_closes_session(self):
        paths = []

        async def fail(config, action, direction, cache):
            paths.append(Path(cache))
            return 1

        self.assertEqual(self.session("inspect\nwalk\n", fail), 1)
        self.assertEqual(len(paths), 1)
        self.assertTrue(paths[0].exists())

    def test_idle_and_eof(self):
        self.assertEqual(self.session("walk\n", None, ready=False), 0)
        self.assertEqual(self.session("", None), 0)

    def test_night_keeps_session_without_automatic_retry(self):
        from tempfile import TemporaryDirectory
        from minecraft_agent_core.recall import Sighting
        calls = []

        async def execute(config, action, direction, cache, plan=None, captured=None, **kwargs):
            calls.append((action, cache))
            if captured is not None:
                captured.extend([{}, dict(dimension="overworld", state=dict(health=20)),
                                 dict(result=dict(daylight=False, survey=dict(center=[-215, 64, 154])))])
            return 0

        sight = Sighting("oak_log", (-219, 64, 163), (-215, 64, 159), "today")
        with TemporaryDirectory() as home, patch.object(Path, "home", return_value=Path(home)), \
                patch("minecraft_agent_core.recall.saved_log", return_value=sight):
            self.assertEqual(self.session("revisit log\ninspect\nexit\n", execute), 0)
            self.assertEqual([a for a, _ in calls], ["resources", "inspect"])
            self.assertEqual(calls[0][1], calls[1][1])
            history = (Path(home) / ".local/state/ai_agents/tasks.jsonl").read_text()
            self.assertIn('"state": "blocked"', history)

    def test_table_target(self):
        with patch.object(player, "assignment_session", return_value=0) as task:
            self.assertEqual(self.session("craft crafting_table 17\ncraft crafting_table 2\nexit\n", None), 0)
            task.assert_awaited_once()
            self.assertEqual(task.await_args.args[2], "craft crafting_table 2")

    def test_create_generic(self):
        with patch.object(player, "assignment_session", return_value=0) as task:
            self.assertEqual(self.session("create stone_pickaxe 1\nexit\n", None), 0)
            self.assertEqual(task.await_args.args[2], "create stone_pickaxe 1")
            self.assertTrue(task.await_args.kwargs["work"])

    def test_cache_across_sessions(self):
        paths = []
        async def execute(config, action, direction, cache):
            marker = Path(cache) / "fixture"
            self.assertEqual(marker.exists(), bool(paths))
            marker.touch()
            paths.append(cache)
            return 0
        for _ in range(2):
            self.assertEqual(self.session("inspect\nexit\n", execute), 0)
        self.assertEqual(paths[0], paths[1])
