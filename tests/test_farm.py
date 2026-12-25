import unittest

from minecraft_agent_core.atlas import Atlas
from minecraft_agent_core.farm import batches, circuit, near, places, stand


def field(kinds, heights=None):
    atlas = Atlas()
    atlas.chunks[0, 0] = dict(step=1, kinds=kinds.ljust(256, "."), heights=heights or [64]*256, blocks={}, sights={}, animals=[])
    return atlas


class FarmTests(unittest.TestCase):
    def test_plants_only_with_seeds(self):
        rows = dict(ripe=[[1, 64, 1]], bare=[[2, 64, 1]], growing=[[3, 64, 1]])
        self.assertEqual(places(rows, 0), [(1, 64, 1)])
        self.assertEqual(places(rows, 5), [(1, 64, 1), (2, 64, 1)])
        self.assertEqual(places(rows, 5, {(1, 64, 1)}), [(2, 64, 1)])

    def test_leaves_plants_far_from_home(self):
        self.assertEqual(near(dict(ripe=[[1, 64, 1], [90, 64, 1]]), (0, 64, 0), 64), dict(ripe=[[1, 64, 1]]))

    def test_stands_where_most_is_in_reach(self):
        todo = [(x, 64, 5) for x in range(3, 6)]
        place, reached = stand(todo, field("f"*256), (0, 64, 0))
        self.assertEqual((place[0], sorted(reached)), (4, todo))
        self.assertNotEqual(stand(todo, field("f"*256), (0, 64, 0), {place})[0], place)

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


if __name__ == "__main__":
    unittest.main()
