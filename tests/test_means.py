import tempfile
import unittest
from collections import Counter
from pathlib import Path

from ai_agent_core.wishes import Wishes
from minecraft_agent_core.means import Means, clusters, pack
from minecraft_knowledge.resolver import resolve

ADAM = resolve(agent="adam")
HOME = (0, 64, 0)
STORE = dict(diamond_pickaxe=1, bucket=2, flint=9, iron_ingot=23, gold_ingot=31, redstone=67, cobblestone=500, coal=50, stone=10, stick=10, oak_planks=40, oak_log=20)
LAKE, OTHER, RUIN = (-145, 62, -400), (500, 66, 0), (-500, 64, 150)
KNOWN = dict(water=[((5, 62, 5), 9)], lava=[(LAKE, 144), (OTHER, 600)], obsidian=[(RUIN, 4)])


def way(item="comparator", stock=STORE, known=KNOWN, n=1, barred=()):
    found = Means(ADAM, HOME, barred).plan(item, n, stock, HOME, known)
    return found and [(d.skill, d.what) for d in found.deeds]


def places(**options):
    return [d.at for d in Means(ADAM, HOME, options.pop("barred", ())).plan("comparator", 1, STORE, HOME, options.pop("known", KNOWN)).deeds if d.skill in ("quench", "chip")]


class MeansTests(unittest.TestCase):
    def test_links_single_skills_to_a_way_nobody_wrote_down(self):
        self.assertEqual(way(), [("make", "golden_boots"), ("make", "flint_and_steel"), ("fill", "water_bucket"), ("quench", "obsidian"), ("chip", "obsidian"), ("frame", "portal_frame"),
                                 ("light", "nether_portal"), ("enter", "nether"), ("fetch", "quartz"), ("make", "comparator")])

    def test_the_same_skills_serve_other_wishes(self):
        self.assertEqual(way("obsidian", n=3), [("chip", "obsidian")])
        self.assertEqual(way("daylight_detector", STORE | dict(glass=6, oak_slab=6))[-3:], [("enter", "nether"), ("fetch", "quartz"), ("make", "daylight_detector")])

    def test_leaves_out_what_is_there_already(self):
        self.assertNotIn(("quench", "obsidian"), way(stock=STORE | dict(obsidian=10)))
        self.assertEqual(way(stock=STORE | dict(golden_boots=1, flint_and_steel=1), known=KNOWN | dict(nether_portal=[((9, 64, 9), 1)])), [("enter", "nether"), ("fetch", "quartz"), ("make", "comparator")])
        self.assertEqual(way(stock=STORE | dict(quartz=1)), [("make", "comparator")])

    def test_makes_a_tool_before_it_sets_out(self):
        deeds = way(stock=STORE | dict(diamond_pickaxe=0, diamond=5))
        self.assertLess(deeds.index(("make", "diamond_pickaxe")), deeds.index(("fill", "water_bucket")))

    def test_goes_where_it_costs_least_and_elsewhere_when_that_fails(self):
        self.assertEqual(set(places()), {LAKE})
        self.assertEqual(set(places(barred={("quench", LAKE)})), {OTHER})
        self.assertEqual(places(known=KNOWN | dict(obsidian=[((-50, 64, 0), 30)])), [(-50, 64, 0)])

    def test_takes_what_little_there_is_and_the_rest_elsewhere(self):
        self.assertEqual(places(known=KNOWN | dict(lava=[], obsidian=[((-50, 64, 0), 4), ((-80, 64, 0), 6)])), [(-50, 64, 0), (-80, 64, 0)])
        self.assertEqual(places(known=KNOWN | dict(lava=[], obsidian=[((-50, 64, 0), 4), ((-80, 64, 0), 30)])), [(-80, 64, 0)])

    def test_looks_for_what_it_knows_no_place_of(self):
        self.assertIn(("seek", "obsidian"), way(known=dict(KNOWN, lava=[], obsidian=[])))

    def test_sees_no_way_without_the_means(self):
        self.assertIsNone(way(stock={}))
        self.assertIsNone(way("foo"))
        self.assertIsNone(way(known={}, barred={("seek", None), ("seek", "lava"), ("frame", HOME)}))

    def test_takes_along_what_the_way_needs(self):
        able = ADAM.policy["means"]["able"]
        scheme = Means(ADAM, HOME).plan("comparator", 1, STORE | dict(flint_and_steel=1, golden_boots=1), HOME, KNOWN)
        self.assertEqual(pack(scheme, able, Counter(STORE), {}), dict(bucket=1, diamond_pickaxe=1, cobblestone=32))
        self.assertEqual(pack(scheme, able, Counter(STORE), dict(bucket=1, cobblestone=32)), dict(diamond_pickaxe=1))

    def test_a_world_that_was_barred_is_out_through_every_portal(self):
        known = KNOWN | dict(nether_portal=[((9, 64, 9), 1)])
        self.assertIsNone(way(known=known, barred={("enter", None)}))

    def test_places_close_together_are_one(self):
        self.assertEqual(clusters([((0, 62, 0), 4), ((100, 62, 0), 5), ((10, 62, 0), 9)]), [((10, 62, 0), 13), ((100, 62, 0), 5)])

    def test_remembers_for_a_day_what_did_not_work(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wishes.json"
            wishes = Wishes(path)
            wishes.bar("quench", LAKE)
            wishes.bar("seek", None, hours=-1)
            self.assertEqual(Wishes(path).barred(), [("quench", tuple(map(float, LAKE)))])


if __name__ == "__main__":
    unittest.main()
