import unittest
from ai_agent_core.task_core import State, TaskBlocked
from minecraft_agent_core.approach import Approach, approach_path, segments
from minecraft_agent_core.recall import Sighting

OAK = Sighting("oak_log", (-219, 64, 163), (-215, 64, 159), "test")
ROWS = ["...........", "...........", "-..........", "---........", "----p......",
        "----.....p.", "-----......", "-??--......", "?----......", "??---......", "-?---......"]


class ApproachTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.actions = []
        self.position = OAK.viewpoint
        self.confirm = True
        self.day = True
        self.task = Approach(self.command, lambda: OAK)

    async def command(self, action, plan):
        self.actions.append(action)
        self.assertEqual(plan["logPosition"], OAK.position)
        if action == "resources":
            hits = [dict(name=OAK.name, position=list(OAK.position))]
            result = dict(survey=dict(center=list(self.position), rows=ROWS),
                          logs=hits, vision=dict(hits=hits), daylight=self.day,
                          confirmedLog=self.confirm)
        else:
            self.assertEqual(self.position, plan["start"])
            self.assertTrue(plan["daylightOnly"])
            if action == "down":
                self.assertEqual(plan["direction"], "west")
                self.position = (-217, 63, 159)
            else:
                a, b = plan["path"][-1]
                self.position = (a, plan["y"], b)
            result = dict(state=dict(position=list(self.position), health=20))
        return True, [{}, dict(dimension="overworld", state=dict(health=20)), dict(result=result)]

    async def test_mint(self):
        self.assertEqual(await self.task.execute(), State.SUCCEEDED)
        self.assertEqual(self.actions, ["resources", "navigate", "down", "navigate", "resources"])
        self.assertEqual(self.position, (-219, 63, 162))

    async def test_night(self):
        self.day = False
        self.assertEqual(await self.task.execute(), State.BLOCKED)
        self.assertEqual(self.actions, ["resources"])

    async def test_requires_final_confirmation(self):
        self.confirm = False
        with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
            await self.task.execute()

    def test_no_path(self):
        with self.assertRaises(TaskBlocked):
            approach_path(dict(center=list(OAK.viewpoint), rows=["~"*11]*11), OAK.position)

    def test_rise(self):
        legs = list(segments([(0,63,0), (0,64,-1)]))
        self.assertEqual((legs[0][0], legs[0][1]["direction"]), ("up", "north"))
