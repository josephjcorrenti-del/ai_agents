import json
import unittest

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
