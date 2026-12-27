import json
import unittest
from datetime import datetime, timedelta, timezone
from math import dist

from minecraft_agent_core import hermione
from minecraft_agent_core.caesar import decide, orders, returnable
from minecraft_agent_core.expedition import homeward, triangles, waypoints
from minecraft_interface.stations import known_containers
from minecraft_knowledge.resolver import resolve
from minecraft_knowledge.vanilla import DEFAULT

WORLD = dict(host="h", port=1, version="1.21.1", world="one")
RULES = DEFAULT.policy["expedition"]


def row(blocks, items, age=0, **scope):
    seen = datetime.now(timezone.utc)-timedelta(minutes=age)
    return json.dumps(dict(passed=True, timestamp=seen.isoformat(), contents=dict(blocks=blocks, items=items),
                           observation=dict(scope=dict(WORLD, dimension="overworld", **scope))))


class CaesarTests(unittest.TestCase):
    def test_a_bed_from_nothing_needs_wool_and_wood(self):
        plan = decide("$bed", 1, {}, {}, {}, DEFAULT)
        self.assertEqual((plan.product, plan.hunt, plan.withdraw), ("white_bed", {"white_wool": 3}, {}))
        self.assertEqual(sum(plan.gather.values()), 2)  # Planks for the bed and for a table.
        self.assertEqual(sum(decide("$bed", 1, {}, {}, {}, DEFAULT, table=True).gather.values()), 1)

    def test_the_colour_follows_what_we_have_and_what_was_seen(self):
        self.assertEqual(decide("$bed", 1, {}, {}, {"black_wool": 3}, DEFAULT).product, "black_bed")
        self.assertEqual(decide("$bed", 1, {"gray_wool": 2}, {}, {}, DEFAULT).product, "gray_bed")
        self.assertEqual(decide("$bed", 1, {"gray_wool": 2}, {"pink_wool": 3}, {}, DEFAULT).product, "pink_bed")
        self.assertEqual(decide("white_bed", 1, {}, {"pink_wool": 3}, {}, DEFAULT).product, "white_bed")

    def test_only_what_is_short_leaves_the_chest(self):
        plan = decide("$bed", 1, {"white_wool": 1}, {"white_wool": 9, "oak_planks": 20, "beef": 4}, {}, DEFAULT, table=True)
        self.assertEqual((plan.withdraw, plan.missing), ({"white_wool": 2, "oak_planks": 3}, {}))

    def test_a_finished_product_or_tool_in_the_chest_is_used(self):
        self.assertEqual(decide("$bed", 1, {}, {"white_bed": 1}, {}, DEFAULT).withdraw, {"white_bed": 1})
        plan = orders("stone_pickaxe", 1, {"stick": 2}, {"wooden_pickaxe": 1}, DEFAULT, table=True)
        self.assertEqual((plan.withdraw, plan.gather), ({"wooden_pickaxe": 1}, {"cobblestone": 3}))

    def test_planks_are_returned_and_logs_only_when_planks_are_short(self):
        held = dict(white_wool=1, oak_log=5, beef=2, stone_pickaxe=1)
        self.assertEqual(returnable("$bed", 1, held, DEFAULT), dict(white_wool=1, oak_log=5))
        self.assertEqual(returnable("$bed", 1, held | dict(oak_planks=2), DEFAULT), dict(white_wool=1, oak_log=5, oak_planks=2))
        self.assertEqual(returnable("$bed", 1, held | dict(oak_planks=3), DEFAULT), dict(white_wool=1, oak_planks=3))
        self.assertIn("oak_log", returnable("$bed", 2, held | dict(oak_planks=3), DEFAULT))
        self.assertIn("oak_log", returnable("$bed", 1, held | dict(oak_planks=2, spruce_planks=2), DEFAULT))
        self.assertEqual(returnable("$bed", 1, dict(beef=2), DEFAULT), {})

    def test_animals_are_never_an_unplanned_prerequisite(self):
        from minecraft_agent_core.production import production
        with self.assertRaises(ValueError):
            production({}, "white_bed", 1, knowledge=DEFAULT)

    def test_the_council_has_its_own_knowledge(self):
        names = [resolve(agent=DEFAULT.policy["council"][role]).policy["requests"]["name"] for role in ("planner", "keeper")]
        self.assertEqual(names, ["Caesar", "Hermione"])
        names = [resolve(agent=agent).policy["requests"]["name"] for agent in DEFAULT.policy["council"]["explorers"].values()]
        self.assertEqual(names, ["Magellan", "Columbus", "Cortes", "Buzz"])


class HermioneTests(unittest.TestCase):
    def test_the_latest_look_counts_and_a_double_chest_counts_once(self):
        a, b = [0, 64, 0], [1, 64, 0]
        lines = [row([a, b], dict(dirt=5)), row([b, a], dict(dirt=3)), row([[9, 64, 9]], dict(beef=1)),
                 row([[7, 64, 7]], dict(dirt=50), world="two"), '{"contents": broken']
        known = hermione.ledger(lines, WORLD)
        self.assertEqual(hermione.stock(known), dict(dirt=3, beef=1))
        self.assertEqual(hermione.stock(hermione.near(known, (0, 64, 0), 4)), dict(dirt=3))

    def test_a_chest_that_is_gone_is_forgotten_with_what_was_in_it(self):
        def gone(at, action="look", **scope):
            return json.dumps(dict(passed=False, timestamp="2026-12-26T21:31:26+00:00", action=action, failure="chest-changed", plan=dict(position=at),
                                   observation=dict(scope=dict(WORLD, dimension="overworld", **scope))))

        a, b, c = [0, 64, 0], [1, 64, 0], [5, 64, 0]
        seen = json.dumps(dict(passed=True, containers=[a, b, c], observation=dict(scope=dict(WORLD, dimension="overworld"))))
        lines = [seen, row([a, b], dict(dirt=5)), row([c], dict(beef=1))]
        self.assertEqual(hermione.stock(hermione.ledger([*lines, gone(b)], WORLD)), dict(beef=1))
        self.assertEqual(known_containers([*lines, gone(b)], WORLD), [(0, 64, 0), (5, 64, 0)])
        # A furnace, another world, and one that was put back there.
        for later in ([gone(b, "smelt")], [gone(b, world="two")], [gone(b), seen, row([a, b], dict(dirt=5))]):
            self.assertEqual(hermione.stock(hermione.ledger([*lines, *later], WORLD)), dict(dirt=5, beef=1))
            self.assertEqual(set(known_containers([*lines, *later], WORLD)), {(0, 64, 0), (1, 64, 0), (5, 64, 0)})

    def test_old_and_unknown_chests_need_a_look(self):
        known = hermione.ledger([row([[0, 64, 0]], {}, age=30), row([[5, 64, 0]], {}, age=1)], WORLD)
        self.assertEqual(hermione.stale([(0, 64, 0), (5, 64, 0), (8, 64, 0)], known, 10), [(0, 64, 0), (8, 64, 0)])


class ExpeditionTests(unittest.TestCase):
    def test_both_sides_of_every_direction_before_the_next_ring(self):
        pattern = triangles(RULES)
        self.assertEqual(len(pattern), 48)
        self.assertEqual(pattern[0], (32, "north", "left"))
        self.assertEqual({(d, t) for size, d, t in pattern[:8] if size == 32},
                         {(d, t) for d in RULES["directions"] for t in RULES["turns"]})
        self.assertEqual([size for size, _, _ in pattern[::8]], [32, 64, 100, 200, 300, 400])

    def test_out_left_and_back_on_the_diagonal(self):
        points = waypoints((10, 20), 100, "north", "left", 32)
        self.assertIn((10, -80), points)
        self.assertIn((-90, -80), points)
        route = [(10, 20), *points, (10, 20)]
        self.assertLessEqual(max(dist(a, b) for a, b in zip(route, route[1:])), 33.5)
        self.assertIn((110, -80), waypoints((10, 20), 100, "north", "right", 32))

    def test_the_way_home_follows_the_trail(self):
        crumbs = [(0, 64, -30), (0, 70, -60), (0, 64, -90)]
        self.assertEqual(homeward(crumbs, (0, 64, -120), (0, 64, 0), 64), (0, 70, -60))
        self.assertIsNone(homeward(crumbs, (0, 64, -29), (0, 64, 0), 64))


if __name__ == "__main__":
    unittest.main()
