import unittest

from minecraft_agent_core.farm import claim, square, within
from minecraft_agent_core.places import like_a_place, nameplates, purpose, recall, remark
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

    def test_what_a_satellite_is_for(self):
        rules, crops = DEFAULT.policy["satellites"], DEFAULT.policy["requests"]["items"]["crops"]
        for name, use in {"the tree farm": ("trees", ()), "Beet farm": ("farm", ("beetroot",)), "wheat and beet farm": ("farm", ("beetroot", "wheat")), "farm": ("farm", ()),
                          "beet root farm": ("farm", ("beetroot",)), "mine entrance": ("entrance", ()), "village farm": None, "pumpkin patch": ("farm", ("pumpkin",)), "wood lot": ("trees", ()), "bed": None, "spider spawner": None, "wheat": None}.items():
            self.assertEqual(purpose(name, rules, crops), use, name)
        told = dict(REQUESTS, satellites=rules)
        self.assertEqual(remark("Hermione, this is the wheat and beet farm", told), ("mark", "wheat and beet farm", None))
        for text in ("Hermione, this is great", "Hermione, this is home", "this is the beet farm"):
            self.assertIsNone(remark(text, told), text)

    def test_a_sign_that_should_mean_something(self):
        rules = DEFAULT.policy["satellites"]
        self.assertTrue(like_a_place("Mushroom farm", rules) and like_a_place("Uncle's trees", rules))
        self.assertFalse(like_a_place("Welcome", rules) or like_a_place("Spider spawner", rules))

    def test_places_named_by_signs(self):
        def look(marks, *boards, here=(0, 64, 0)):
            return nameplates(marks, [dict(position=p, text=text) for p, text in boards], here, 40, 32, lambda name: name.endswith("farm"))

        told = [dict(name="cave", position=[5, 64, 5]), dict(name="beet farm", position=[12, 64, 0])]
        marks, new = look(told, ([10, 64, 0], "Beet farm"), ([3, 64, 0], "Keep out"))
        self.assertEqual([m["name"] for m in marks], ["cave", "beet farm"])
        self.assertEqual(new, [dict(name="beet farm", position=[10, 64, 0], sign=True)])  # The sign knows better where it is.
        self.assertEqual(look(marks, ([10, 64, 0], "Beet farm")), (marks, []))
        self.assertEqual(look(marks, ([10, 64, 0], "Beet farm"), ([20, 64, 0], "Beet farm"))[1], [])
        self.assertEqual(look(marks, here=(500, 64, 0))[0], marks)  # Too far away to know.
        self.assertEqual([m["name"] for m in look(marks)[0]], ["cave"])  # The sign was taken away.
        self.assertEqual([m["name"] for m in look(marks, ([10, 64, 0], "Tree farm"))[0]], ["cave", "tree farm"])

    def test_open_ground_at_a_named_farm_is_for_its_crops(self):
        crops = DEFAULT.mechanics["crops"]
        view = dict(fields={}, bare=dict(farmland=[[10, 64, 10], [90, 64, 10]]))
        farms = [((12, 64, 10), ("beetroot",)), ((80, 64, 10), ())]
        self.assertEqual(claim(view, "wheat", crops, (), farms, 16)["bare"], [[90, 64, 10]])
        self.assertEqual(claim(view, "beetroot", crops, (), farms)["bare"], [[10, 64, 10], [90, 64, 10]])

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
