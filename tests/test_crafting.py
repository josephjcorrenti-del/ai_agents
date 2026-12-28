import unittest

from ai_agent_core.task_core import State, TaskBlocked
from minecraft_agent_core.crafting import CraftTable, refuse_mixed_planks
from minecraft_interface.player import verify


class CraftTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.stock = {"sand": 1}
        self.calls = []
        self.day = True
        self.lost = False

    def snapshot(self):
        return dict(position=[.5,64,.5], health=20, hunger=20,
                    inventory=[dict(name=k, count=v) for k,v in self.stock.items()])

    async def command(self, action, plan):
        self.calls.append(action)
        ready = dict(event="ready", state=self.snapshot(), dimension="overworld")
        result = {}
        if action == "resources":
            rows = ["..........."] * 11
            rows[5] = "......#...."
            hits = [dict(name="oak_log", position=[1,y,0]) for y in range(64,67)]
            logs = hits[:1]
            if getattr(self, "gap", False):
                logs[0]["gap"] = True
                hits = hits[2:]
            result = dict(logs=logs, vision=dict(hits=hits), daylight=self.day,
                          survey=dict(center=[0,64,0], rows=rows), confirmedLog=True)
        elif action == "harvest":
            gap = getattr(self, "gap", False)
            self.assertEqual(plan.get("upper", False), gap)
            self.assertEqual(plan["target"], [1,66 if gap else 65,0])
            self.stock["oak_log"] = 1
            result = dict(state=self.snapshot(), target=plan["target"])
        elif action == "confirm-harvest":
            result = dict(removed=True)
        elif action == "craft":
            self.assertEqual(self.stock, plan["before"])
            self.stock = plan["after"].copy()
            result = dict(state=self.snapshot())
            if self.lost:
                self.stock.clear()
        else:
            self.assertEqual(action, "inspect")
            result = dict(inspected=True)
        events = [dict(event="login"), ready, dict(event="end", result=result)]
        if action != "resources":
            self.assertTrue(verify(dict(action=action, plan=plan), events))
        return True, events

    async def test_from_tree(self):
        task = CraftTable(self.command, None)
        self.assertEqual(await task.execute(), State.SUCCEEDED)
        self.assertEqual(self.stock, {"crafting_table": 1, "sand": 1})
        self.assertEqual(self.calls.count("harvest"), 1)
        self.assertEqual(self.calls[-5:], ["inspect","craft","inspect","craft","inspect"])

    async def test_existing(self):
        self.stock["crafting_table"] = 1
        self.assertEqual(await CraftTable(self.command,None).execute(), State.SUCCEEDED)
        self.assertEqual(self.calls, ["inspect"])

    async def test_wood_and_planks(self):
        for item, n, crafts in (("birch_planks",4,1),("oak_log",1,2),("bamboo_block",2,3)):
            self.stock = {item:n}
            self.calls.clear()
            self.assertEqual(await CraftTable(self.command,None).execute(), State.SUCCEEDED)
            self.assertEqual(self.calls, ["inspect"] + ["craft","inspect"]*crafts)

    async def test_lost_update(self):
        self.lost = True
        self.stock["oak_log"] = 1
        with self.assertRaisesRegex(RuntimeError, "reconnect"):
            await CraftTable(self.command,None).execute()
        self.assertEqual(self.calls, ["inspect","craft","inspect"])

    async def test_night(self):
        self.day = False
        self.assertEqual(await CraftTable(self.command,None).execute(), State.BLOCKED)
        self.assertNotIn("harvest",self.calls)

    def test_mixed(self):
        with self.assertRaises(TaskBlocked):
            refuse_mixed_planks({"oak_planks": 2, "birch_planks": 2}, "crafting_table")

    async def test_changed_inventory_before_dig(self):
        async def changed(action, plan):
            if action == "resources":
                self.stock["oak_log"] = 1
            return await self.command(action, plan)
        # A late pickup is counted and used. No dig follows from the outdated plan.
        self.assertEqual(await CraftTable(changed,None).execute(), State.SUCCEEDED)
        self.assertNotIn("harvest", self.calls)

    async def test_missing_items_before_dig(self):
        async def changed(action, plan):
            if action == "resources":
                self.stock.pop("sand", None)
            return await self.command(action, plan)
        self.assertEqual(await CraftTable(changed,None).execute(), State.BLOCKED)
        self.assertNotIn("harvest", self.calls)

    async def test_only_upper_visible_after_first_cut(self):
        self.gap = True
        await self.test_from_tree()

    async def test_mint_second_table(self):
        self.stock.update(crafting_table=1, oak_log=1)
        task = CraftTable(self.command, None, 2)
        self.assertEqual(await task.execute(), State.SUCCEEDED)
        self.assertEqual(self.calls, ["inspect", "craft", "inspect", "craft", "inspect"])
        self.assertEqual(self.stock, {"sand": 1, "crafting_table": 2})

    async def test_multiple_batches(self):
        self.stock.update(oak_log=4)
        self.assertEqual(await CraftTable(self.command, None, 4).execute(), State.SUCCEEDED)
        self.assertEqual(self.stock, {"sand": 1, "crafting_table": 4})

    def test_target_limit(self):
        for n in (0, -1, 17, True, "2"):
            with self.assertRaises(ValueError):
                CraftTable(self.command, None, n)


class PickTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_logs_from_mint_stock(self):
        from minecraft_agent_core.crafting import CraftOrder
        fixture = CraftTests()
        fixture.setUp()
        fixture.stock["crafting_table"] = 2
        site = [-1, 64, 0]
        table = None

        async def command(action, plan):
            nonlocal table
            if action == "place":
                self.assertIsNone(table)
                self.assertEqual(plan["position"], site)
                self.assertEqual(plan["before"], fixture.stock)
                self.assertEqual(fixture.calls.count("harvest"), 2)
                fixture.stock = plan["after"]
                table = dict(position=site, reachable=True)
                return True, [dict(event="login"), dict(state=fixture.snapshot(), dimension="overworld"),
                              dict(result=dict(table=table))]
            if action == "resources":
                self.assertTrue(plan["sweep"])
            ok, events = await fixture.command(action, plan)
            if action == "inspect":
                events[-1]["result"].update(table=table, spot=site, daylight=True)
            if action == "harvest":
                fixture.gap = True
            return ok, events

        task = CraftOrder(command, None, 1, "wooden_pickaxe")
        self.assertEqual(await task.execute(), State.SUCCEEDED)
        self.assertEqual(fixture.stock, dict(sand=1, crafting_table=1, wooden_pickaxe=1,
                                             stick=2, oak_planks=3))

    async def test_missing_after_placement(self):
        from minecraft_agent_core.crafting import CraftOrder
        stock = dict(crafting_table=2, stick=2, oak_planks=3)
        actions = []

        async def command(action, plan):
            actions.append(action)
            state = dict(health=20, inventory=[dict(name=k, count=v) for k,v in stock.items()])
            if action == "place":
                stock.update(crafting_table=1)
            return True, [{}, dict(state=state, dimension="overworld"),
                          dict(result=dict(spot=[1,64,0], daylight=True))]

        task = CraftOrder(command, None, 1, "wooden_pickaxe")
        self.assertEqual(await task.execute(), State.BLOCKED)
        self.assertEqual(actions, ["inspect", "place", "inspect"])

    async def test_something_in_the_way_of_the_table(self):
        from minecraft_agent_core.crafting import CraftOrder
        for refusals, ending in ((1, State.SUCCEEDED), (2, State.SUCCEEDED), (9, State.BLOCKED)):
            stock, table, places = dict(crafting_table=1, stick=2, oak_planks=3), None, 0

            async def command(action, plan):
                nonlocal stock, table, places
                state = dict(health=20, inventory=[dict(name=k, count=v) for k, v in stock.items()])
                if action == "place":
                    places += 1
                    if places <= refusals:
                        return False, [{}, dict(state=state, dimension="overworld"), dict(result=dict(failure="placement-blocked-preconditions", state=state))]
                    table = dict(position=plan["position"], reachable=True)
                if action in ("place", "craft"):
                    stock = plan["after"]
                return True, [{}, dict(state=state, dimension="overworld"), dict(result=dict(table=table, spot=[1, 64, 0], daylight=True))]

            task = CraftOrder(command, None, 1, "wooden_pickaxe")
            self.assertEqual(await task.execute(), ending)
            self.assertEqual(places, min(refusals+1, 3))
            self.assertEqual("wooden_pickaxe" in stock, ending == State.SUCCEEDED)
