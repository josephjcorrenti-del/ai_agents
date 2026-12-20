import unittest

from minecraft_interface.player import verify


class GatherChecks(unittest.TestCase):
    def test_reconnect_requires_both_removal_and_exact_increment(self):
        plan = {"target": [17,63,-4], "minimumHealth": 20, "before": 2}
        request = dict(action="confirm-harvest", plan=plan)
        for removed, amount, expected in [(True,3,True), (True,2,False),
                                          (True,4,False), (False,3,False)]:
            state = dict(health=20, inventory=[dict(name="red_sand", count=amount)])
            events = [dict(event="login"), dict(event="ready", dimension="overworld", state=state),
                      dict(event="end", result=dict(removed=removed))]
            self.assertEqual(verify(request, events), expected)

    def test_wrong_target(self):
        request = dict(action="harvest", plan=dict(target=[17,63,-4], minimumHealth=20, before=0))
        events = [dict(event="login"), dict(event="ready", dimension="overworld",
                  state=dict(health=20, inventory=[])),
                  dict(event="end", result=dict(target=[16,63,-4], state=dict(health=20,
                       inventory=[dict(name="red_sand", count=1)])))]
        self.assertFalse(verify(request, events))


class OakTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.state = dict(health=20, inventory=[])
        self.target = [-219, 64, 163]
        self.scan = dict(daylight=True, survey=dict(center=[-219,63,162]),
                         logs=[dict(name="oak_log", position=[-219,63,163])],
                         vision=dict(hits=[dict(name="oak_log", position=[-219,y,163])
                                           for y in [64,65]]))
        self.calls = []

    async def command(self, action, plan):
        self.calls.append(action)
        after = dict(health=20, inventory=[dict(name="oak_log", count=1)])
        ready = after if action == "confirm-harvest" else self.state
        result = {"resources": self.scan, "harvest": dict(target=self.target, state=after),
                  "confirm-harvest": dict(removed=True)}[action]
        events = [dict(event="login"), dict(event="ready", dimension="overworld", state=ready),
                  dict(event="end", result=result)]
        passed = action == "resources" or verify(dict(action=action, plan=plan), events)
        return passed, events

    async def test_cycle(self):
        from minecraft_agent_core.gather import GatherOak
        task = GatherOak(self.command)
        await task.execute()
        self.assertEqual(self.calls, ["resources", "harvest", "confirm-harvest"])
        self.assertEqual(task.plan["target"], self.target)
        self.assertIn("4 oak_planks", task.run.history[-2].detail)

    async def test_no_repeat(self):
        from minecraft_agent_core.gather import GatherOak
        async def interrupted(action, plan):
            if action == "harvest":
                self.calls.append(action)
                return False, [dict(result=dict(failure="pickup-unconfirmed"))]
            return await self.command(action, plan)
        with self.assertRaises(RuntimeError):
            await GatherOak(interrupted).execute()
        self.assertEqual(self.calls, ["resources", "harvest"])

    async def test_missing_clue(self):
        from minecraft_agent_core.gather import GatherOak
        from ai_agent_core.task_core import State
        self.scan["vision"]["hits"].pop()
        self.assertEqual(await GatherOak(self.command).execute(), State.BLOCKED)
        self.assertEqual(self.calls, ["resources"])

    def test_other_item_is_not_pickup(self):
        self.state["inventory"] = [dict(name="red_sand", count=1)]
        request = dict(action="confirm-harvest", plan=dict(item="oak_log", minimumHealth=20, before=0))
        events = [dict(event="login"), dict(event="ready", dimension="overworld", state=self.state),
                  dict(event="end", result=dict(removed=True))]
        self.assertFalse(verify(request, events))
