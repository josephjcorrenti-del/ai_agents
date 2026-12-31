import unittest

from minecraft_agent_core.atlas import Atlas
from minecraft_agent_core.farm import batches, circuit, claim, meadow, near, places, stand, standing, strays
from minecraft_knowledge.vanilla import DEFAULT


def field(kinds, heights=None):
    atlas = Atlas()
    atlas.chunks[0, 0] = dict(chunk=[0, 0], step=1, kinds=kinds.ljust(256, "."), heights=heights or [64]*256, blocks={}, sights={}, animals=[])
    return atlas


class FarmTests(unittest.TestCase):
    def test_plants_only_with_seeds(self):
        rows = dict(ripe=[[1, 64, 1]], bare=[[2, 64, 1]], growing=[[3, 64, 1]])
        self.assertEqual(places(rows, 0), [(1, 64, 1)])
        self.assertEqual(places(rows, 5), [(1, 64, 1), (2, 64, 1)])
        self.assertEqual(places(rows, 5, {(1, 64, 1)}), [(2, 64, 1)])

    def test_trampled_ground_goes_to_the_crop_beside_it(self):
        crops = {name: dict(soil="farmland") for name in ("wheat", "beetroot")}
        view = dict(fields=dict(wheat=dict(ripe=[], growing=[[1, 64, 1]]), beetroot=dict(ripe=[[9, 64, 1]], growing=[])), trampled=[[2, 64, 1], [8, 64, 1], [40, 64, 1]])
        self.assertEqual(claim(view, "wheat", crops)["trampled"], [[2, 64, 1]])
        self.assertEqual(claim(view, "beetroot", crops)["trampled"], [[8, 64, 1]])
        self.assertNotIn("trampled", claim(dict(view, trampled=[[40, 64, 1]]), "wheat", crops))

    def test_the_places_for_stems_are_for_nothing_else(self):
        crops = {name: dict(soil="farmland") for name in ("wheat", "pumpkin")}
        view = dict(fields=dict(wheat=dict(ripe=[], growing=[[1, 64, 1]]), pumpkin=dict(ripe=[], growing=[[9, 64, 1]])), bare=dict(farmland=[[2, 64, 2], [2, 64, 1]]),
                    trampled=[[3, 64, 1]], patches=dict(pumpkin=[[2, 64, 2], [3, 64, 1], [9, 64, 1]]))
        self.assertEqual(claim(view, "wheat", crops)["bare"], [[2, 64, 1]])
        self.assertNotIn("trampled", claim(view, "wheat", crops))
        self.assertEqual((claim(view, "pumpkin", crops)["bare"], claim(view, "pumpkin", crops)["trampled"]), ([[2, 64, 2]], [[3, 64, 1]]))

    def test_leaves_plants_far_from_home(self):
        self.assertEqual(near(dict(ripe=[[1, 64, 1], [90, 64, 1]]), (0, 64, 0), 64), dict(ripe=[[1, 64, 1]]))

    def test_stands_where_most_is_in_reach(self):
        todo = [(x, 64, 5) for x in range(3, 6)]
        place, reached = stand(todo, field("f"*256), (0, 64, 0))
        self.assertEqual((place[0], sorted(reached)), (4, todo))
        self.assertNotEqual(stand(todo, field("f"*256), (0, 64, 0), {place})[0], place)

    def test_finds_the_nearest_place_with_wild_plants(self):
        atlas = field("."*17 + "pppp")
        self.assertEqual(meadow(atlas, (0, 64, 0), 64), (1, 64, 1))
        self.assertIsNone(meadow(atlas, (0, 64, 0), 64, [(1, 64, 1)]))
        self.assertIsNone(meadow(atlas, (200, 64, 0), 64))
        self.assertIsNone(meadow(field("ppp"), (0, 64, 0), 64))  # Too few to be worth it.

    def test_does_not_stand_on_the_fruit_he_cuts(self):
        heights = [64]*256
        heights[5*16+5] = 65
        place, _ = stand([(5, 64, 5)], field("."*256, heights), (5, 64, 5))
        self.assertNotEqual((place[0], place[2]), (5, 5))

    def test_needs_ground_to_stand_on(self):
        self.assertIsNone(stand([(5, 64, 5)], field("~"*256), (0, 64, 0)))
        self.assertIsNone(stand([(5, 64, 5)], field("."*256, [70]*256), (0, 64, 0)))

    def test_looks_all_around_home_from_the_nearest_side(self):
        ring = circuit((0, 64, 0), 30, (28, 64, 1))
        self.assertEqual((ring[0], len(set(ring))), ((30, 0), 8))
        self.assertEqual(circuit((0, 64, 0), 0, (0, 64, 0)), [])

    def test_a_load_is_split_into_stacks(self):
        self.assertEqual(batches(dict(wheat=70, wheat_seeds=5)), [dict(wheat=64), dict(wheat=6, wheat_seeds=5)])
        self.assertEqual(batches({}), [])


class StrayTests(unittest.TestCase):
    """A field for beets that has grown to nine by nine, with wheat along one side."""
    PLOTS = [dict(crop="beetroot", center=[-80, 64, -712])]
    WHEAT = [[x, 64, -708] for x in range(-82, -75)]
    BEETS = [[x, 64, z] for x in range(-84, -75) for z in range(-716, -709)]
    OUTSIDE = [[-87, 64, z] for z in range(-716, -700)]

    def view(self, beets, bare=()):
        return dict(fields=dict(wheat=dict(ripe=self.WHEAT+self.OUTSIDE, growing=[]), beetroot=dict(ripe=[], growing=beets)), bare=dict(farmland=[list(p) for p in bare]))

    def test_wheat_in_the_grown_field_is_a_stray(self):
        plants = standing(self.view(self.BEETS), "wheat", DEFAULT.mechanics["crops"])
        self.assertEqual(strays([(-76, 64, -708), (-87, 64, -710)], "wheat", self.PLOTS, plants), [(-76, 64, -708)])
        self.assertEqual(strays([(-84, 64, -716)], "beetroot", self.PLOTS, plants), [])

    def test_a_field_that_is_mostly_wheat_stays_wheat(self):
        plants = standing(self.view(self.BEETS[:3]), "wheat", DEFAULT.mechanics["crops"])
        self.assertEqual(strays([(-76, 64, -708)], "wheat", self.PLOTS, plants), [])

    def test_what_was_cleared_is_for_beets_also_beside_wheat(self):
        view = self.view(self.BEETS, [(-83, 64, -708)])
        crops = DEFAULT.mechanics["crops"]
        self.assertEqual([len(claim(view, item, crops, self.PLOTS)["bare"]) for item in ("beetroot", "wheat")], [1, 0])


if __name__ == "__main__":
    unittest.main()
