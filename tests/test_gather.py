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
        from minecraft_agent_core.gather import Gather
        task = Gather(self.command, "oak_log", 1)
        await task.execute()
        self.assertEqual(self.calls, ["resources", "harvest", "confirm-harvest"])
        self.assertEqual(task.target["target"], self.target)
        self.assertIn("4 oak_planks", task.run.history[-2].detail)

    async def test_no_repeat(self):
        from minecraft_agent_core.gather import Gather
        async def interrupted(action, plan):
            if action == "harvest":
                self.calls.append(action)
                return False, [dict(result=dict(failure="pickup-unconfirmed"))]
            return await self.command(action, plan)
        with self.assertRaises(RuntimeError):
            await Gather(interrupted, "oak_log", 1).execute()
        self.assertEqual(self.calls, ["resources", "harvest"])

    async def test_unseen_log_is_never_cut(self):
        from minecraft_agent_core.gather import Gather
        from ai_agent_core.task_core import State
        self.scan["vision"]["hits"].pop(0)
        self.assertEqual(await Gather(self.command, "oak_log", 1).execute(), State.BLOCKED)
        self.assertEqual(self.calls, ["resources"])

    def test_other_item_is_not_pickup(self):
        self.state["inventory"] = [dict(name="red_sand", count=1)]
        request = dict(action="confirm-harvest", plan=dict(item="oak_log", minimumHealth=20, before=0))
        events = [dict(event="login"), dict(event="ready", dimension="overworld", state=self.state),
                  dict(event="end", result=dict(removed=True))]
        self.assertFalse(verify(request, events))


class Orders(unittest.IsolatedAsyncioTestCase):
    def test_limits(self):
        from minecraft_agent_core.gather import parse_order
        for text in ("gather", "gather sand", "gather gravel 1", "gather sand -1",
                     "gather sand 0", "gather sand 5", "gather oak_log 2", "gather sand 1 extra"):
            with self.assertRaises(ValueError):
                parse_order(text.split())
        self.assertEqual(parse_order("gather sand 4".split()), ("sand", 4))

    async def run_order(self, available):
        from minecraft_agent_core.gather import Gather
        digs = []

        async def command(action, plan):
            result = {}
            if action == "resources":
                targets = [dict(name="red_sand", position=[-1,64,0])]
                if available:
                    targets.append(dict(name="sand", position=available.pop(0)))
                result = dict(daylight=True, survey=dict(center=[0,64,0], rows=["."*11]*11),
                              targets=targets)
            if action == "harvest":
                self.assertEqual(plan["item"], "sand")
                self.assertEqual(plan["before"], 3 + len(digs))
                digs.append(plan["target"])
            state = dict(health=20, inventory=[dict(name="sand", count=3+len(digs))])
            return True, [{}, dict(dimension="overworld", state=state), dict(result=result)]
        task = Gather(command, "sand", 2)
        return await task.execute(), digs

    async def test_two_distinct_pickups(self):
        from ai_agent_core.task_core import State
        targets = [[1,64,0], [0,64,1]]
        self.assertEqual(await self.run_order(targets.copy()), (State.SUCCEEDED, targets))

    async def test_stale_or_exhausted(self):
        from ai_agent_core.task_core import State
        for available in ([[1,64,0]], [[1,64,0]]*2):
            self.assertEqual(await self.run_order(available), (State.BLOCKED, [[1,64,0]]))
