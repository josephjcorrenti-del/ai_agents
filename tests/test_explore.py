import json
import unittest

from ai_agent_core.task_core import State
from minecraft_agent_core.explore import Explore, footprint, next_route
from minecraft_interface.world_map import rebuild
from test_world_map import CONFIG, row


def flat(x=0, z=0):
    return dict(center=[x, 63, z], rows=["." * 11] * 11)


class ExploreTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.location = (0, 63, 0)
        self.seen = set()
        self.calls = []
        self.hits = []
        self.task = Explore(self.command, lambda: (self.location, self.seen))

    async def command(self, action, plan):
        self.calls.append(action)
        ready = dict(dimension="overworld", state=dict(health=20))
        x, _, z = self.location
        if action == "resources":
            self.seen.update(footprint(x, z))
            sample = flat(x, z)
            if self.hits:
                sample["rows"][5] = "......#...."
            result = dict(survey=sample, logs=self.hits)
        else:
            self.assertEqual(action, "navigate")
            self.assertEqual(plan["minimumHealth"], 20)
            self.assertLessEqual(len(plan["path"]), 6)
            a, b = plan["path"][-1]
            self.location = (a, 63, b)
            result = dict(state=dict(health=20))
        return True, [{}, ready, dict(result=result)]

    def test_resource_scans_merge_in_scope(self):
        record = json.loads(row(flat()))
        record.update(action="resources", resources=dict(survey=record.pop("survey")))
        level, center, *_ = rebuild([row(flat(20), world="other"), json.dumps(record)],
                                    CONFIG, "overworld")
        self.assertEqual(center, self.location)
        self.assertEqual(set(level.terrain), footprint(0, 0))

    def test_priority_and_live_barrier(self):
        seen = {(x, z) for x in range(-10, 6) for z in range(-10, 11)}
        sample = flat()
        self.assertEqual(next_route(sample, seen)[-1], (5, 0))
        sample["rows"] = ["......~...."] * 11
        self.assertIsNone(next_route(sample, seen))

    async def test_budget_and_final_scan(self):
        self.assertEqual(await self.task.execute(), State.SUCCEEDED)
        self.assertEqual(self.calls, ["resources", "navigate"] * 2 + ["resources"])
        self.assertIn("budget", self.task.report)
        self.assertEqual(len(self.seen), 231)

    async def test_sighting_stops_before_moving(self):
        self.hits = [dict(name="oak_log", position=[1, 63, 0])]
        await self.task.execute()
        self.assertEqual(self.calls, ["resources"])
        self.assertIn("oak_log", self.task.report)

    async def test_arrival_mismatch(self):
        await self.task.step()
        await self.task.step()
        self.location = (0, 63, 0)
        with self.assertRaisesRegex(RuntimeError, "Arrival mismatch"):
            await self.task.step()

    async def test_failed_navigation_is_not_retried(self):
        async def blocked(action, plan):
            if action == "navigate":
                return False, []
            return await self.command(action, plan)
        self.task.command = blocked
        with self.assertRaisesRegex(RuntimeError, "navigate failed"):
            await self.task.execute()
        self.assertEqual(self.task.run.state, State.FAILED)
        self.assertEqual(self.task.run.steps, 2)

    async def test_health_loss(self):
        self.task.health = 21
        with self.assertRaisesRegex(RuntimeError, "Health dropped"):
            await self.task.execute()

    async def test_exhausted_area(self):
        self.seen = {(x, z) for x in range(-10, 11) for z in range(-10, 11)}
        await self.task.execute()
        self.assertEqual(self.calls, ["resources"])
        self.assertIn("No level route", self.task.report)
