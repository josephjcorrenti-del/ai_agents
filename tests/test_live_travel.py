import asyncio
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from minecraft_interface import player
from test_plan import BEACH


class LiveTravelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.config = json.loads((player.ROOT / "tests/fixtures/player.json").read_text())
        self.actions = []
        self.failures = []
        self.arrival = [20.5, 63, -1.5]
        self.start = [15.528, 63, -1.499]
        self.sample = dict(BEACH, center=[15, 63, -2], rows=["." * 11] * 11)

    async def exchange(self, request, cache):
        action = request["action"]
        self.actions.append(action)
        state = dict(health=20, inventory=[], position=self.arrival if action == "inspect" else self.start)
        if action == "survey":
            result = dict(survey=self.sample)
        elif action == "inspect":
            result = dict(inspected=True)
        elif self.failures:
            rows = self.sample["rows"].copy()
            rows[5] = "........#.."
            result = dict(failure=self.failures.pop(0), state=state, completed=0,
                          survey=dict(self.sample, rows=rows))
        else:
            path = request["plan"]["path"]
            self.assertEqual(path[-1], (20, -2))
            self.assertLessEqual(len(path), 11)
            result = dict(movement=dict(steps=len(path)-1),
                          state=dict(position=[20.5, 63, -1.5], health=20, inventory=[]))
        return [dict(event="login"), dict(event="ready", dimension="overworld",
                state=state, routes={"east": "clear"}),
                dict(event="end", result=result, peak_rss_kib=1, elapsed_ms=1)]

    async def exercise(self, goal=(20, -2)):
        status = SimpleNamespace(version="1.21.1", protocol=767, latency_ms=1)
        with (patch.object(Path, "home", return_value=self.home),
              patch.object(player, "query", return_value=status),
              patch.object(player, "exchange", self.exchange), redirect_stdout(io.StringIO())):
            return await player.travel(self.config, "fixture", goal)

    def records(self, name):
        path = self.home / ".local/state/ai_agents" / name
        return [json.loads(line) for line in path.read_text().splitlines()]

    async def test_single_id(self):
        self.assertEqual(await self.exercise(), 0)
        self.assertEqual(self.actions, ["survey", "navigate", "inspect"])
        tasks = self.records("tasks.jsonl")
        self.assertEqual([t["state"] for t in tasks], ["pending", "succeeded"])
        self.assertEqual(len({r["task_id"] for r in tasks + self.records("sessions.jsonl")}), 1)

    async def test_retry(self):
        self.failures = ["terrain-obstruction"]
        self.assertEqual(await self.exercise(), 0)
        self.assertEqual(self.actions, ["survey", "navigate", "navigate", "inspect"])
        self.assertNotIn([18,-2], self.records("sessions.jsonl")[2]["plan"]["path"])

    async def test_second_obstacle(self):
        self.failures = ["terrain-obstruction"] * 2
        self.assertEqual(await self.exercise(), 1)
        self.assertEqual(len(self.actions), 3)

    async def test_no_retry_on_damage(self):
        self.failures = ["health-dropped"]
        self.assertEqual(await self.exercise(), 1)
        self.assertEqual(self.actions, ["survey", "navigate"])

    async def test_bad_arrival(self):
        self.arrival = [20.99, 63, -1.5]
        self.assertEqual(await self.exercise(), 1)
        self.assertEqual(self.records("tasks.jsonl")[-1]["state"], "failed")

    async def test_already_there(self):
        self.arrival = self.start
        self.assertEqual(await self.exercise((15,-2)), 0)
        self.assertEqual(self.actions, ["survey", "inspect"])

    async def test_far_goal(self):
        self.assertEqual(await self.exercise((21,-2)), 1)
        self.assertEqual(self.actions, ["survey"])

    async def test_cancel(self):
        async def cancel(*args):
            raise asyncio.CancelledError
        self.exchange = cancel
        with self.assertRaises(asyncio.CancelledError):
            await self.exercise()
        self.assertEqual(self.records("tasks.jsonl")[-1]["state"], "cancelled")
