import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from minecraft_agent_core.farm import claim
from ai_agent_core.diary import Diary
from minecraft_agent_core.initiative import ideas, surplus
from minecraft_knowledge.vanilla import DEFAULT

EQUIPPED = dict(stone_pickaxe=1, iron_sword=1)
FULL = {"oak_log": 16, "coal": 8}


COOKED = {name: 4 for name in DEFAULT.policy["initiative"]["products"]}


def found(carried=EQUIPPED, stored=FULL, farms=False, diary=None, craft=lambda name, n: False):
    return [i.key for i in ideas(carried, stored, farms, DEFAULT, diary or Diary(), craft)]


class InitiativeTests(unittest.TestCase):
    def test_nothing_to_do_when_all_is_well(self):
        self.assertEqual(found(), [])

    def test_a_tool_is_made_only_when_there_is_enough_for_three(self):
        few, plenty = (lambda name, n: n <= 2), (lambda name, n: n <= 3)
        self.assertEqual(found(dict(iron_sword=1, **COOKED), craft=few), [])
        self.assertIn("tool stone_pickaxe", found(dict(iron_sword=1, **COOKED), craft=plenty))
        self.assertIn("tool stone_pickaxe", found(dict(iron_sword=1, **COOKED), stored=dict(FULL, stone_pickaxe=1), craft=few))  # It lies in the chest.

    def test_each_kind_has_its_reason(self):
        self.assertEqual(found(farms=True), ["farm", "stock wheat_seeds"])
        self.assertEqual(found(stored=dict(FULL, wheat_seeds=8), farms=True), ["farm"])
        self.assertEqual(found(dict(EQUIPPED, dirt=30)), ["tidy"])
        self.assertEqual(found(dict(iron_sword=1, **COOKED), craft=lambda name, n: True), ["tool stone_pickaxe"])
        self.assertEqual(found(dict(iron_sword=1), craft=lambda name, n: False), [])
        self.assertEqual(found(craft=lambda name, n: name == "bread" and n <= 2), ["make bread"])
        self.assertEqual(found(dict(EQUIPPED, **COOKED), craft=lambda name, n: True), [])
        # Coal is as good as charcoal, and the other way round.
        self.assertEqual(found(dict(EQUIPPED, **COOKED), dict(oak_log=16), craft=lambda name, n: True), ["make charcoal", "stock coal"])
        self.assertEqual(found(stored=dict(oak_log=16, charcoal=16)), [])
        self.assertEqual(found(stored=dict(oak_log=9, spruce_log=7)), ["stock coal"])

    def test_the_tree_farm_has_its_turn_also_without_saplings(self):
        kinds = lambda trees: [i.kind for i in ideas(EQUIPPED, FULL, False, DEFAULT, Diary(), lambda *_: False, trees=trees)]
        self.assertIn("trees", kinds(True))
        self.assertNotIn("trees", kinds(False))

    def test_the_lowest_stock_comes_first(self):
        self.assertEqual(found(stored=dict(oak_log=12, coal=1)), ["stock coal", "stock $log"])

    def test_keeps_what_he_needs_on_him(self):
        self.assertEqual(surplus(dict(EQUIPPED, white_bed=1, crafting_table=3, dirt=5, beef=3, egg=1), DEFAULT), dict(crafting_table=2, egg=1))

    def test_what_rests_can_be_taken_up_again(self):
        diary = Diary()
        diary.missed("explore", 240)
        self.assertTrue(diary.rests("explore") and diary.forget("explore"))
        self.assertFalse(diary.rests("explore") or diary.misses or diary.forget("explore"))

    def test_an_idea_rests_after_it_was_tried_also_after_a_restart(self):
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "diary.json"
            Diary(path).rest("farm", 20)
            diary = Diary(path)
            self.assertEqual(found(stored=dict(FULL, wheat_seeds=8), farms=True, diary=diary), [])
            self.assertFalse(diary.rests("farm", now+timedelta(minutes=21)))
            path.write_text("[]")
            self.assertEqual(Diary(path).due, {})

    def test_what_was_not_found_rests_twice_as_long_each_time(self):
        now = datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "diary.json"
            for hours in (.75, 1.5, 3, 6, 12, 24, 24):
                Diary(path).missed("stock coal", 45, now)
                diary = Diary(path)
                self.assertTrue(diary.rests("stock coal", now+timedelta(hours=hours, minutes=-1)))
                self.assertFalse(diary.rests("stock coal", now+timedelta(hours=hours, minutes=1)))
            diary.rest("stock coal", 45, now)
            diary.missed("stock coal", 45, now)
            self.assertFalse(diary.rests("stock coal", now+timedelta(minutes=46)))

    def test_a_bare_place_belongs_to_the_plant_beside_it(self):
        crops = DEFAULT.mechanics["crops"]
        view = dict(fields=dict(wheat=dict(ripe=[], growing=[[0, 64, 0]])), bare=dict(farmland=[[1, 64, 0], [20, 64, 0]]))
        self.assertEqual(claim(view, "wheat", crops)["bare"], [[1, 64, 0], [20, 64, 0]])
        self.assertEqual(claim(view, "carrot", crops)["bare"], [[20, 64, 0]])
        self.assertEqual(claim(view, "sugar_cane", crops)["bare"], [])


if __name__ == "__main__":
    unittest.main()
