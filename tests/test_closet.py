import unittest

from minecraft_agent_core.closet import berths, grow, needs, plan
from minecraft_agent_core.places import purpose
from minecraft_knowledge.vanilla import DEFAULT

ROOM = {(x, z) for x in range(-74, -63) for z in range(-750, -739)}
DOOR = (-69, -739)


class ClosetTests(unittest.TestCase):
    def test_a_room_of_eleven_by_eleven(self):
        found = berths(ROOM, DOOR)
        blocks = [b for berth in found for b in berth["blocks"]]
        self.assertEqual(len(found), 11)
        self.assertEqual(len(blocks), len(set(blocks)))
        self.assertTrue(set(blocks) <= ROOM)
        self.assertFalse({(-74, -750), (-64, -750), (-74, -740), (-64, -740), (-69, -740)} & set(blocks))
        for berth in found:  # One place stays free between any two.
            others = {b for other in found if other is not berth for b in other["blocks"]}
            self.assertFalse({(x+a, z+b) for x, z in berth["blocks"] for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))} & others)
        # Nobody stands where another chest is.
        self.assertFalse({s for berth in found for s in berth["stands"]} & set(blocks))

    def test_the_first_is_beside_the_door_and_the_last_on_its_other_side(self):
        first, last = berths(ROOM, DOOR)[0], berths(ROOM, DOOR)[-1]
        self.assertEqual({z for b in (first, last) for _, z in b["blocks"]}, {-740})
        self.assertNotEqual(first["blocks"][0][0] < -69, last["blocks"][0][0] < -69)

    def test_all_that_lies_at_home_fits(self):
        needs = [("tools", 8), ("ores", 5), ("stones", 188), ("wood", 10), ("crops", 84), ("seeds", 286), ("plants", 3), ("unsorted", 41)]
        given, short = plan(needs, berths(ROOM, DOOR))
        self.assertEqual(short, [])
        self.assertEqual(len(given), 17)
        self.assertEqual([level for _, _, level in given], sorted(level for _, _, level in given))
        self.assertEqual(len({(berth["blocks"], level) for _, berth, level in given}), 17)
        # Nothing hangs in the air, and no berth is shared.
        for sign, berth, level in given:
            self.assertTrue(level == 0 or (sign, berth, level-1) in given)
        self.assertEqual(len({(sign, berth["blocks"]) for sign, berth, _ in given}), len({berth["blocks"] for _, berth, _ in given}))

    def test_every_sign_gets_a_berth_before_any_gets_a_second(self):
        given, short = plan([("stones", 188), ("seeds", 286), ("tools", 8)], berths(ROOM, DOOR)[:4])
        self.assertEqual({sign: sum(s == sign for s, _, _ in given) for sign in ("stones", "seeds", "tools")}, dict(stones=4, seeds=3, tools=1))
        self.assertEqual(short, ["seeds"])
        self.assertEqual(plan([("stones", 1), ("seeds", 1)], berths(ROOM, DOOR)[:1])[1], ["seeds"])

    def test_each_thing_counts_for_one_sign(self):
        found = needs(dict(stone=65, wheat=64, dirt=1, egg=0), [("a", {"stone", "wheat"}), ("b", {"wheat"}), ("c", None)], lambda name, n: -(-n//64))
        self.assertEqual(found, [("a", 3), ("b", 0), ("c", 1)])

    def test_one_more_goes_on_top(self):
        def chest(words, x, y):
            return dict(words=words, facing="south", blocks=[[x, y, 0], [x+1, y, 0]], stands=[[x, 63, 1], [x+1, 63, 1]])
        plans = [chest(["stones"], 0, 63), chest(["stones"], 0, 64), chest(["seeds"], 3, 63), chest(["tools"], 6, 63), chest(["tools"], 6, 64), chest(["tools"], 6, 65)]
        more = grow(plans, ("stones",))
        self.assertEqual((more["words"], more["blocks"], more["stands"]), (["stones"], [[0, 65, 0], [1, 65, 0]], [[0, 63, 1], [1, 63, 1]]))
        self.assertEqual(grow(plans, ("tools",))["blocks"], [[3, 64, 0], [4, 64, 0]])  # Its own pile is as high as it may be.
        self.assertEqual(grow(plans, ("dirt",))["words"], ["dirt"])
        self.assertIsNone(grow(plans[:2], ("stones",), high=2))

    def test_the_sign_names_the_room(self):
        rules, crops = DEFAULT.policy["satellites"], DEFAULT.policy["requests"]["items"]["crops"]
        self.assertEqual(purpose("closet", rules, crops), ("closet", ()))
        self.assertEqual(purpose("The Closet", rules, crops), ("closet", ()))


if __name__ == "__main__":
    unittest.main()
