import unittest

from ai_agent_core.task_core import State, Task, TaskRun
from minecraft_agent_core.travel import SimulatedTravel
from test_plan import BEACH
from test_world_map import SECOND, CONFIG, row
from minecraft_agent_core.world_map import rebuild


class TravelTests(unittest.IsolatedAsyncioTestCase):
    async def test_beach(self):
        logs = [row(BEACH), row(SECOND), row(position=[15.528, 63, -1.499])]
        level, (x, _, z), *_ = rebuild(logs, CONFIG, "overworld")
        for obstacle, steps in [(None, 5), ((18, -2), 8)]:
            trip = SimulatedTravel(level.terrain, (x, z), (20, -2), obstacle)
            run = TaskRun(Task("travel", frozenset({"travel"}), 10, 1))
            state = await run.execute(trip.step, trip.arrived, capabilities={"travel"})
            self.assertEqual(state, State.SUCCEEDED)
            self.assertEqual(run.steps, steps)
            self.assertEqual(run.retries, int(obstacle is not None))
            self.assertEqual(level.terrain[18, -2], ".")

    async def test_no_route(self):
        trip = SimulatedTravel({(0,0): ".", (1,0): "~"}, (0,0), (1,0))
        run = TaskRun(Task("travel", frozenset(), 10, 1))
        with self.assertRaises(ValueError):
            await run.execute(trip.step, trip.arrived, capabilities=set())
        self.assertEqual(run.state, State.FAILED)
        self.assertEqual(trip.position, (0,0))
