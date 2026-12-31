import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai_agent_core.ranges import Ranges
from minecraft_agent_core.hermione import tier
from minecraft_knowledge.vanilla import DEFAULT

NOW = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)
RULES = DEFAULT.policy["ranges"]
LEVELS = DEFAULT.policy["tiers"]


class RangeTests(unittest.TestCase):
    def ranges(self, path=None):
        return Ranges(dict(explore=400, tunnels=96, caves=80), RULES["steps"], LEVELS, path)

    def test_one_step_at_a_time_and_only_with_the_equipment(self):
        ranges = self.ranges()
        self.assertEqual(ranges.far("explore"), 400)
        self.assertIsNone(ranges.widen("explore", "stone", NOW))
        self.assertEqual([ranges.widen("explore", "iron", NOW) for _ in range(3)], [600, 800, None])
        self.assertEqual(ranges.widen("explore", "diamond", NOW), 1200)
        self.assertIsNone(ranges.widen("explore", "diamond", NOW))
        self.assertEqual((ranges.far("explore"), ranges.far("caves")), (1200, 80))  # One kind says nothing about another.

    def test_it_lasts_and_trouble_holds_it(self):
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / "ranges.json"
            ranges = self.ranges(path)
            ranges.widen("explore", "iron", NOW)
            ranges.hold(60, NOW)
            again = self.ranges(path)
            self.assertEqual(again.far("explore"), 600)
            self.assertIsNone(again.widen("explore", "iron", NOW+timedelta(minutes=59)))
            self.assertEqual(again.widen("explore", "iron", NOW+timedelta(minutes=61)), 800)
            path.write_text("broken")
            self.assertEqual(self.ranges(path).far("explore"), 400)

    def test_the_first_steps_are_the_limits_of_today(self):
        first = dict(explore=DEFAULT.policy["chart"]["reach"], caves=DEFAULT.policy["mine"]["caves"]["deepest"], tunnels=DEFAULT.policy["mine"]["length"])
        for kind, steps in RULES["steps"].items():
            self.assertEqual([s["far"] for s in steps], sorted({s["far"] for s in steps}))
            self.assertGreater(steps[0]["far"], first[kind])  # Otherwise it would never be used.

    def test_tiers(self):
        self.assertEqual(tier([], LEVELS), "wood")
        self.assertEqual(tier(["stone_pickaxe"], LEVELS), "stone")
        self.assertEqual(tier(["iron_pickaxe", "iron_sword"], LEVELS), "stone")
        self.assertEqual(tier(["iron_pickaxe", "diamond_sword", "iron_chestplate"], LEVELS), "iron")
        self.assertEqual(tier(["diamond_pickaxe", "diamond_sword"], LEVELS), "stone")  # No armor.
        self.assertEqual(tier(["diamond_pickaxe", "diamond_sword", "iron_chestplate"], LEVELS), "diamond")
        self.assertEqual(tier(["golden_pickaxe"], LEVELS), "wood")


if __name__ == "__main__":
    unittest.main()
