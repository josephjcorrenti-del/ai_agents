import unittest

from minecraft_agent_core.farm import claim, square, within
from minecraft_agent_core.places import recall, remark
from minecraft_knowledge.vanilla import DEFAULT

REQUESTS = dict(DEFAULT.policy["requests"], name="Hermione")
KNOWN = [dict(name="spider spawner", position=[-73, 62, -692]), dict(name="spider spawner", position=[500, 20, 0]), dict(name="deep cave", position=[0, 40, 0])]


class PlaceTests(unittest.TestCase):
    def test_what_the_owner_tells_about_places(self):
        for text, expected in {
            "Hermione can you mark this location there is a spider spawner here.": ("mark", "spider spawner", None),
            "Hermione, there is a village here": ("mark", "village", None),
            "hermione mark this place as the old mine": ("mark", "old mine", None),
            "Hermione, mark -73 62 -692 as a spider spawner": ("mark", "spider spawner", [-73, 62, -692]),
            "Hermione, there is a cave at 10, 40, -7": ("mark", "cave", [10, 40, -7]),
            "Hermione, forget the deep cave": ("unmark", "deep cave"),
            "Hermoine mark my location as a spider spawner": ("mark", "spider spawner", None),
            "Hermione make -73, 36,-650 as a spider spawner": ("mark", "spider spawner", [-73, 36, -650]),
            "Hermione, make a furnace": None, "Hermione, forget it": None, "Hermione, forget the lighthouse": None,
            "Hermione, there is raw iron in the chest": None, "Hermione, where is iron?": None, "there is a village here": None,
        }.items():
            self.assertEqual(remark(text, REQUESTS, KNOWN), expected, text)

    def test_which_place_is_meant(self):
        def at(said, here=(-80, 64, -700)):
            place = recall(KNOWN, said, here, REQUESTS["items"])
            return place and place["position"]

        self.assertEqual(at("the spider spawner"), [-73, 62, -692])
        self.assertEqual(at("the spider spawner", (400, 64, 0)), [500, 20, 0])
        self.assertEqual(at("spawners"), [-73, 62, -692])
        self.assertEqual(at("spider spawnr"), [-73, 62, -692])
        self.assertIsNone(at("a fox"))

    def test_a_field_laid_out_for_one_crop_takes_no_other(self):
        crops, plot = DEFAULT.mechanics["crops"], dict(crop="beetroot", center=[10, 64, 10])
        view = dict(fields=dict(wheat=dict(ripe=[], growing=[[13, 64, 10]])), bare=dict(farmland=[[12, 64, 10], [14, 64, 10]]))
        self.assertEqual(claim(view, "wheat", crops, [plot])["bare"], [[14, 64, 10]])
        self.assertEqual(claim(view, "beetroot", crops, [plot])["bare"], [[12, 64, 10]])
        self.assertEqual(claim(view, "wheat", crops)["bare"], [[12, 64, 10], [14, 64, 10]])
        self.assertEqual(len(square(plot)), 24)
        self.assertTrue(all(within(p, plot) for p in square(plot)))


if __name__ == "__main__":
    unittest.main()
