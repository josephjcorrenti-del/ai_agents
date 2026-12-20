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
            result = dict(survey=sample, logs=self.hits, daylight=True, vision=dict(hits=self.hits))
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

    def test_clue_guides_coverage_without_overriding_water(self):
        sample = flat()
        clues = [dict(name="oak_leaves", position=[5, 67, 0])]
        self.assertEqual(next_route(sample, set(), clues)[-1], (5, 0))
        sample["rows"] = ["......~...."] * 11
        self.assertTrue(all(x <= 0 for x, _ in next_route(sample, set(), clues)))

    async def test_round_trip_exact_reverse(self):
        paths = []

        async def record(action, plan):
            if plan:
                paths.append(plan["path"])
            return await self.command(action, plan)

        task = Explore(record, self.task.memory, round_trip=True)
        self.assertEqual(await task.execute(), State.SUCCEEDED)
        self.assertEqual(paths[2:], [paths[1][::-1], paths[0][::-1]])
        self.assertEqual(task.return_paths, paths[2:])
        self.assertEqual(self.location, (0, 63, 0))
        self.assertEqual(self.calls[-1], "resources")
        self.assertEqual(task.run.steps, 9)
        self.assertIn("No supported log", task.report)

    async def test_sighting_then_return(self):
        async def sight(action, plan):
            if action == "resources" and self.calls:
                x, y, z = self.location
                self.hits = [dict(name="oak_log", position=[x+1, y, z])]
            return await self.command(action, plan)

        task = Explore(sight, self.task.memory, round_trip=True)
        await task.execute()
        self.assertEqual(task.legs, 1)
        self.assertEqual(self.location, task.home)
        self.assertIn("oak_log", task.report)

    async def test_blocked_return(self):
        async def obstruction(action, plan):
            if action == "navigate" and self.calls.count(action) == 2:
                return False, []
            return await self.command(action, plan)

        task = Explore(obstruction, self.task.memory, round_trip=True)
        with self.assertRaisesRegex(RuntimeError, "navigate failed"):
            await task.execute()
        self.assertEqual(task.run.state, State.FAILED)
        self.assertFalse(task.finished)
        self.assertEqual(task.return_index, 0)

    async def test_night_or_unknown_blocks_departure(self):
        for daylight in (False, None):
            async def night(action, plan):
                passed, events = await self.command(action, plan)
                events[-1]["result"]["daylight"] = daylight
                return passed, events
            task = Explore(night, self.task.memory)
            with self.assertRaisesRegex(RuntimeError, "Daylight"):
                await task.execute()
            self.assertIsNone(task.plan)

    async def test_distant_vision_guides_without_revealing_rear_log(self):
        self.hits = [dict(name="oak_log", position=[-1, 63, 0])]
        async def look(action, plan):
            passed, events = await self.command(action, plan)
            scan = events[-1]["result"]
            scan["survey"]["rows"][5] = "....#......"
            scan["vision"] = dict(hits=[dict(name="oak_leaves", position=[15, 68, 0])])
            return passed, events
        task = Explore(look, self.task.memory)
        await task.step()
        self.assertEqual(task.plan["path"][-1], (5, 0))
        self.assertTrue(task.plan["daylightOnly"])
