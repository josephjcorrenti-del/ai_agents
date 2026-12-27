import asyncio
import unittest
from unittest.mock import patch

from minecraft_agent_core.routes import detour
from minecraft_interface.player import navigate


class Detours(unittest.TestCase):
    def setUp(self):
        self.plan = dict(path=[(0, 0), (0, -1), (0, -2)], y=64, survey_time="old")
        self.rows = ["." * 11] * 11
        self.rows[4] = ".....#....."
        self.result = dict(failure="terrain-obstruction", completed=0,
                           state=dict(position=[.5, 64, .5], health=20),
                           survey=dict(center=[0, 64, 0], rows=self.rows))
        self.events = [dict(event="login"),
                       dict(event="ready", dimension="overworld", state=dict(health=20)),
                       dict(event="end", result=self.result)]

    def test_same_goal(self):
        alternate = detour(self.plan, self.events, "new")
        self.assertEqual(alternate["path"][-1], (0, -2))
        self.assertNotIn((0, -1), alternate["path"])
        self.assertEqual(len(alternate["path"]), 5)
        self.assertIsNone(detour(alternate, self.events, "again"))

    def test_hard_stops(self):
        for reason in ("cancelled", "health-dropped", "route-changed", "server-correction",
                       "start-mismatch", "stalled"):
            self.result["failure"] = reason
            self.assertIsNone(detour(self.plan, self.events, "new"))

    def test_health_and_location(self):
        for change in (dict(health=19), dict(position=[1, 64, 0]), dict(position=[0, 64.2, 0])):
            original = self.result["state"]
            self.result["state"] = original | change
            self.assertIsNone(detour(self.plan, self.events, "new"))
            self.result["state"] = original

    def test_blocked_or_identical(self):
        for row in ("#" * 11, "." * 11):
            self.rows[4] = row
            self.assertIsNone(detour(self.plan, self.events, "new"))

    def test_total_budget(self):
        self.plan["path"] = [(i, 2) for i in range(5, -1, -1)] + [(0, 1)] + self.plan["path"]
        self.result["completed"] = 7
        self.assertIsNone(detour(self.plan, self.events, "new"))
        self.plan["path"].pop(0)
        self.result["completed"] = 6
        self.assertEqual(detour(self.plan, self.events, "new")["prior_steps"], 6)

    def test_second_obstruction_stops(self):
        calls = []

        async def obstruct(config, action, direction, cache, plan, events):
            calls.append(plan)
            events.extend(self.events)
            return 1

        with patch("minecraft_interface.player.execute", obstruct):
            self.assertEqual(asyncio.run(navigate({}, "cache", self.plan)), 1)
        self.assertEqual(len(calls), 2)
