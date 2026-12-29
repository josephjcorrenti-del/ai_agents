import json
import unittest

from minecraft_knowledge.vanilla import DEFAULT
from minecraft_agent_core.supplies import table_plan
from minecraft_agent_core.inventory import latest, totals


class SupplyTests(unittest.TestCase):
    def test_empty_and_unrelated(self):
        for stock in ({}, {"red_sand": 1}):
            tasks = table_plan(stock)
            self.assertEqual(list(tasks), ["locate", "collect", "planks", "table", "verify"])
            prior = set()
            for name, task in tasks.items():
                self.assertEqual(task.prerequisites, prior)
                prior = {name}

    def test_existing_supplies(self):
        self.assertFalse(table_plan({"crafting_table": 1}))
        self.assertEqual(list(table_plan({"oak_planks": 2, "birch_planks": 2})), ["table", "verify"])
        stock = {"oak_log": 2}
        plan = table_plan(stock)
        self.assertEqual(list(plan), ["planks", "table", "verify"])
        self.assertIn("1 oak_log", plan["planks"].objective)
        self.assertEqual(stock, {"oak_log": 2})

    def test_bamboo_yield(self):
        self.assertIn("collect", table_plan({"bamboo_block": 1}))
        self.assertNotIn("collect", table_plan({"bamboo_block": 2}))
        self.assertNotIn("collect", table_plan({"bamboo_block": 1, "oak_planks": 2}))

    def test_stack_totals(self):
        self.assertEqual(totals([dict(name="oak_log", count=n) for n in (64, 3)]), {"oak_log": 67})
        self.assertEqual(totals([]), {})
        for value in (None, 0, -1, True):
            with self.assertRaises(ValueError):
                totals([dict(name="oak_log", count=value)])

    def test_history(self):
        config = dict(username="joe", host="mint", port=25566, world="experiment", version="1.21.1")
        scope = dict(config, dimension="overworld")
        record = dict(action="inspect", passed=True, timestamp="today", observation=dict(scope=scope))
        logs = [json.dumps(dict(record, red_sand_count=1))]
        with self.assertRaises(ValueError):
            latest(logs, config, "overworld")
        logs.append(json.dumps(dict(record, inventory=[dict(name="red_sand", count=1)])))
        for key in scope:
            other = dict(scope, **{key: "other"})
            logs.append(json.dumps(dict(record, observation=dict(scope=other), inventory=[])))
        self.assertEqual(latest(logs, config, "overworld"), ("today", {"red_sand": 1}))
        logs.append(json.dumps(dict(record, action="harvest", passed=False)))
        with self.assertRaises(ValueError):
            latest(logs, config, "overworld")


class PressTests(unittest.TestCase):
    PACKS, RULES = DEFAULT.mechanics["packs"], DEFAULT.policy["chests"]

    def test_blocks_count_as_what_comes_out_of_them(self):
        from minecraft_agent_core import hermione
        chest = frozenset({(0, 64, 0)})
        known = {chest: dict(items=dict(coal_block=2, coal=5, dirt=3), seen=None)}
        self.assertEqual(hermione.stock(hermione.loosened(known, self.PACKS)), dict(coal=23, dirt=3))
        self.assertEqual(known[chest]["items"], dict(coal_block=2, coal=5, dirt=3))  # What lies there is not changed.

    def test_what_to_press(self):
        from minecraft_agent_core.hermione import press
        self.assertIsNone(press(dict(coal=63, coal_block=5, cobblestone=5000), self.PACKS, self.RULES))
        self.assertEqual(press(dict(coal=64), self.PACKS, self.RULES), ("coal", 7))
        self.assertEqual(press(dict(coal=192, copper_ingot=700), self.PACKS, self.RULES), ("copper_ingot", 77))

    def test_a_full_chest_is_known_as_such(self):
        from minecraft_agent_core.hermione import full
        single, double = frozenset({(0, 64, 0)}), frozenset({(4, 64, 0), (5, 64, 0)})
        self.assertEqual(full({single: dict(items=dict(dirt=27*64)), double: dict(items=dict(dirt=27*64))}), {(0, 64, 0)})
        self.assertEqual(full({single: dict(items=dict(dirt=26*64)), double: dict(items=dict(dirt=53*64, egg=1))}), {(4, 64, 0), (5, 64, 0)})
        self.assertEqual(full({single: dict(items=dict(iron_pickaxe=9), free=0), double: dict(items=dict(dirt=54*64), free=2)}), {(0, 64, 0)})

    def test_a_chest_that_took_a_part_is_counted_again(self):
        from minecraft_agent_core.hermione import ledger
        config = dict(host="h", port=1, version="v", world="w")
        def row(action, passed, items, minute):
            return json.dumps(dict(timestamp=f"2026-01-01T00:0{minute}:00+00:00", action=action, passed=passed, observation=dict(scope=dict(config, dimension="overworld")),
                                   contents=dict(blocks=[[0, 64, 0]], items=items, free=0)))
        known = ledger([row("look", True, dict(dirt=5), 0), row("store", False, dict(dirt=64), 1), row("withdraw", False, dict(dirt=1), 2)], config)
        self.assertEqual([(e["items"], e["free"]) for e in known.values()], [(dict(dirt=64), 0)])


class SortTests(unittest.TestCase):
    rules = dict(own=16, first=["cobblestone"])
    a, b, c = frozenset({(0, 64, 0)}), frozenset({(4, 64, 0)}), frozenset({(8, 64, 0), (9, 64, 0)})

    def known(self, **chests):
        return {getattr(self, name): dict(items=items) for name, items in chests.items()}

    def test_what_fills_enough_stacks_gets_a_chest_the_most_first(self):
        from minecraft_agent_core.hermione import sort
        known = self.known(a=dict(wheat_seeds=1000, dirt=700), b=dict(wheat_seeds=100, beetroot_seeds=1500))
        self.assertEqual(sort(known, {}, self.rules), ("beetroot_seeds", 1500))
        self.assertIsNone(sort(self.known(a=dict(dirt=15*64)), {}, self.rules))
        self.assertEqual(sort(self.known(a=dict(dirt=15*64+1)), {}, self.rules), ("dirt", 961))
        known = self.known(a=dict(wheat_seeds=3000, cobblestone=1100))
        self.assertEqual(sort(known, {}, self.rules), ("cobblestone", 1100))

    def test_what_has_a_chest_goes_before_and_only_what_lies_elsewhere_counts(self):
        from minecraft_agent_core.hermione import sort
        own = {(8, 64, 0): "dirt", (9, 64, 0): "dirt"}
        known = self.known(a=dict(dirt=64, wheat_seeds=2000), c=dict(dirt=3000))
        self.assertEqual(sort(known, own, self.rules), ("dirt", 64))
        known = self.known(a=dict(dirt=63), c=dict(dirt=3000))
        self.assertIsNone(sort(known, own, self.rules))

    def test_a_chest_of_its_own_counts_as_home_wherever_it_stands(self):
        from minecraft_agent_core.hermione import near
        known = self.known(a=dict(dirt=1), c=dict(dirt=2))
        self.assertEqual(set(near(known, (0, 64, 0), 3)), {self.a})
        self.assertEqual(set(near(known, (0, 64, 0), 3, {(9, 64, 0): "dirt"})), {self.a, self.c})
