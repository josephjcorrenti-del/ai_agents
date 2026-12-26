import json
import unittest
from minecraft_agent_core.production import production, expand
from minecraft_knowledge.production import Recipe
from minecraft_interface.stations import known_tables


class ProductionTests(unittest.TestCase):
    def test_batches(self):
        for held, live, logs in [(0, False, 3), (2, False, 2), (0, True, 2)]:
            stock = {"crafting_table": held}
            steps = production(stock, "wooden_pickaxe", 1, live)
            self.assertEqual(sum(s.action == "gather" for s in steps), logs)
            self.assertEqual(sum(s.action == "place" for s in steps), int(not live))
            for step in steps:
                stock = step.apply(stock)
            self.assertEqual(stock["wooden_pickaxe"], 1)
            self.assertEqual(stock["stick"], 2)

    def test_noop_and_alternative_wood(self):
        self.assertEqual(production({"stick": 4}, "stick", 2), [])
        steps = production({"birch_log": 2}, "wooden_pickaxe", 2, True)
        self.assertTrue(all(s.action == "craft" for s in steps))

    def test_cycle_and_bounds(self):
        with self.assertRaises(ValueError):
            expand({}, "a", 1, {"a": Recipe("a", 1, (("a", 1),))})
        for n in (0, True, 17):
            with self.assertRaises(ValueError):
                production({}, "stick", n)

    def test_station_scope_and_removal(self):
        config = dict(host="mint", port=25566, version="1.21.1", world="experiment_002")

        def row(present, world="experiment_002"):
            scope = dict(config, dimension="overworld", world=world)
            return json.dumps(dict(observation=dict(scope=scope), timestamp="now", passed=True,
                                   stations=[dict(position=[1,64,2], site_id="home", present=present)]))

        lines = [row(True), "bad", row(False, "other")]
        self.assertEqual(known_tables(lines, config)[0]["site_id"], "home")
        self.assertEqual(known_tables(lines + [row(False)], config), [])
