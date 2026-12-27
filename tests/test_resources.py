import unittest

from minecraft_agent_core.resources import approaches, valid_scan


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.position = [20.46, 63, -1.499]
        rows = ["." * 11] * 11
        rows[5] = "....+..p..."
        self.scan = dict(survey=dict(center=[20, 63, -2], rows=rows),
                         surfaces={"red_sand": 121},
                         targets=[dict(name="dead_bush", position=[22, 63, -2]),
                                  dict(name="red_sand", position=[19, 63, -2])])

    def test_adjacent(self):
        self.assertTrue(valid_scan(self.scan, self.position))
        first, second = approaches(self.scan)
        self.assertEqual(first["approach"], (20, -2))
        self.assertEqual(first["steps"], 0)
        self.assertEqual(second["steps"], 1)

    def test_water_barrier(self):
        self.scan["survey"]["rows"] = ["~~~~~.~~~~~"] * 11
        self.scan["survey"]["rows"][5] = "~~~~+.~p~~~"
        self.assertEqual([item["name"] for item in approaches(self.scan)], ["red_sand"])

    def test_invalid_locations(self):
        for point in ([20,63,-2], [22,62,-2], [22,63,-20], [19,63,-2], None):
            self.scan["targets"][0]["position"] = point
            self.assertFalse(valid_scan(self.scan, self.position))

    def test_duplicate_and_bad_counts(self):
        self.scan["targets"].append(self.scan["targets"][0])
        self.assertFalse(valid_scan(self.scan, self.position))
        self.scan["targets"].pop()
        self.scan["surfaces"]["red_sand"] = 122
        self.assertFalse(valid_scan(self.scan, self.position))
