import json
import unittest

from ai_agent_core.task_core import State
from minecraft_agent_core.recall import Revisit, recall
from test_world_map import CONFIG, row


def scan(z, name=None):
    rows = ["." * 11] * 11
    hits = []
    if name:
        rows[9] = ".?........."
        hits.append(dict(name=name, position=[-219, 64, 163]))
    sample = dict(center=[-215, 64, z], rows=rows)
    return dict(survey=sample, targets=[], logs=hits, vision=dict(hits=hits),
                surfaces=dict(sand=121-len(hits)), daylight=True)


def record(data, **scope):
    entry = json.loads(row(data["survey"], **scope))
    return json.dumps(dict(entry, action="resources", resources=data))


class RecallTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tree = scan(159, "oak_log")
        self.home = scan(154)
        self.memory = lambda: recall([record(self.tree), record(self.home)], CONFIG)
        self.calls = []
        self.task = Revisit(self.command, self.memory)

    async def command(self, action, plan):
        self.calls.append(action)
        if plan:
            self.assertEqual(plan["path"][-1], (-215, 159))
            self.assertTrue(plan["daylightOnly"])
            result = dict(state=dict(health=20))
        else:
            result = self.home if len(self.calls) == 1 else self.tree
        return True, [{}, dict(dimension="overworld", state=dict(health=20)), dict(result=result)]

    def test_scoped_history(self):
        for key in ("world", "username", "dimension", "host", "port", "version"):
            with self.assertRaises(ValueError):
                recall([record(self.tree, **{key: "other"})], CONFIG)
        self.assertEqual(self.memory().position, (-219, 64, 163))

    def test_clear_column_invalidates_but_looking_away_does_not(self):
        first = record(self.tree)
        self.tree["vision"]["hits"] = []
        self.assertEqual(recall([first, record(self.tree)], CONFIG).name, "oak_log")
        with self.assertRaises(ValueError):
            recall([first, record(scan(159))], CONFIG)

    async def test_reconnect(self):
        self.assertEqual(await self.task.execute(), State.SUCCEEDED)
        self.assertEqual(self.calls, ["resources", "navigate", "resources"])

    async def test_substitution_fails(self):
        self.task.target = self.memory()
        self.tree = scan(159, "birch_log")
        with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
            await self.task.execute()

    async def test_night(self):
        self.home["daylight"] = False
        self.assertEqual(await self.task.execute(), State.BLOCKED)
        self.assertIn("Daylight", self.task.run.history[-1].detail)
        self.assertEqual(self.calls, ["resources"])
