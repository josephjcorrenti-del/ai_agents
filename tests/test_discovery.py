import tempfile
import unittest
from pathlib import Path

from ai_agent_core.wishes import Wishes
from minecraft_agent_core.discovery import missing, origin, steps, way
from minecraft_knowledge.resolver import resolve

ADAM = resolve(agent="adam")
WISH = dict(goal="comparator", quantity=1)


class DiscoveryTests(unittest.TestCase):
    def test_works_back_to_what_nobody_can_bring(self):
        self.assertEqual(missing("comparator", 1, {}, {}, ADAM), {"redstone": 3, "quartz": 1})
        self.assertEqual(missing("comparator", 1, {"redstone": 3}, {"quartz": 1}, ADAM), {})
        self.assertEqual(missing("stone_pickaxe", 1, {}, {}, ADAM), {})
        self.assertIsNone(missing("quartz", 1, {}, {}, ADAM))

    def test_half_of_it_is_not_enough(self):
        self.assertEqual(missing("comparator", 2, {"redstone": 20, "quartz": 1}, {}, ADAM), {"quartz": 1})

    def test_tells_where_things_come_from(self):
        self.assertEqual(origin("quartz", ADAM)[0], "nether")
        self.assertEqual(origin("wheat", ADAM), (None, "our farm"))
        self.assertEqual(origin("foo", ADAM), (None, None))

    def test_everything_that_is_only_found_has_an_origin(self):
        self.assertEqual([n for n in ADAM.mechanics["found"] if origin(n, ADAM)[1] is None], [])

    def test_the_way_there_needs_things_too(self):
        self.assertEqual(way({"quartz": 1}, {"obsidian": 4}, ADAM), {"obsidian": 6, "flint_and_steel": 1})
        self.assertEqual(way({"coal": 1}, {}, ADAM), {})

    def test_does_what_can_be_done_now(self):
        store = dict(redstone=9, iron_ingot=2, oak_planks=8, stone=9, stick=9)
        self.assertEqual(steps(WISH, {}, store, ADAM), [])
        self.assertEqual(steps(WISH, {}, store | dict(flint=1), ADAM), [("flint_and_steel", 1)])
        self.assertEqual(steps(WISH, {}, store | dict(flint=1, flint_and_steel=1), ADAM), [])
        self.assertEqual(steps(WISH, {}, store | dict(quartz=1), ADAM), [("comparator", 1)])


class WishesTests(unittest.TestCase):
    def test_a_wish_lasts_over_a_restart_until_it_comes_true(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wishes.json"
            Wishes(path).want("comparator", 1, {"quartz": 1})
            again = Wishes(path)
            self.assertEqual([(i["goal"], i["lacks"]) for i in again.items], [("comparator", {"quartz": 1})])
            again.want("comparator", 2, {"quartz": 2})
            self.assertEqual([i["quantity"] for i in again.items], [2])
            self.assertTrue(again.got("comparator"))
            self.assertFalse(again.got("comparator"))
            self.assertEqual(Wishes(path).items, [])

    def test_a_broken_file_and_too_many_wishes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wishes.json"
            path.write_text('{"wishes": [1]}')
            wishes = Wishes(path, most=2)
            for name in ("a", "b", "c"):
                wishes.want(name, 1, {})
            self.assertEqual([i["goal"] for i in Wishes(path).items], ["b", "c"])


if __name__ == "__main__":
    unittest.main()
