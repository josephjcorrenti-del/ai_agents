import tempfile
import unittest
from pathlib import Path

from minecraft_agent_core.caesar import decide
from minecraft_agent_core.cookbook import Cookbook, fits, learned
from minecraft_knowledge.vanilla import DEFAULT


def entry(makes, *cells, made=1, width=0, own=False, kind=None):
    return dict(kind=kind or ("shaped" if width else "loose"), makes=makes, made=made, width=width, cells=[list(c) for c in cells], own=own)


def book(*entries, strange=0, path=None):
    found = Cookbook(path)
    sets = [cell for e in entries for cell in e["cells"]]
    page = dict(strange=strange, sets=sets, recipes=[dict(e, cells=[sets.index(c) for c in e["cells"]]) for e in entries])
    return found, found.take([page])


PLANKS = [*DEFAULT.planks, "crimson_planks"]


class CookbookTests(unittest.TestCase):
    def test_a_new_recipe_can_be_planned(self):
        taught = book(entry("bell", PLANKS, PLANKS, ["cobblestone"], ["stick"], ["stick"], made=2))[0].teach(DEFAULT)
        self.assertEqual(taught.recipes["bell"], dict(made=2, station="crafting_table", inputs=[
            dict(item="$planks", count=2), dict(item="cobblestone", count=1), dict(item="stick", count=2)]))
        self.assertEqual(decide("bell", 1, dict(oak_planks=4, stick=2, cobblestone=1), {}, {}, taught, {"crafting_table"}).missing, {})
        self.assertNotIn("bell", DEFAULT.recipes)

    def test_what_we_know_stays_unless_the_server_makes_it_differently(self):
        same = entry("bread", *[["wheat"]]*3, width=3, own=True)
        self.assertEqual(learned([same], DEFAULT)[0], {})
        other = learned([entry("bread", ["wheat"], ["wheat"], own=True)], DEFAULT)[0]
        self.assertEqual(other["bread"]["inputs"], [dict(item="wheat", count=2)])
        # Bread from something that is itself made from bread is no way to make bread.
        self.assertEqual(learned([entry("bread", ["bell"]), entry("bell", ["bread"])], DEFAULT)[0].get("bread"), None)

    def test_recipes_that_go_in_a_circle_do_not_trap_the_planner(self):
        taught = book(entry("bell", ["beacon"]), entry("beacon", ["bell"]))[0].teach(DEFAULT)
        self.assertEqual(len({"bell", "beacon"} & set(taught.recipes)), 1)
        with self.assertRaisesRegex(ValueError, "No way to get"):
            decide(next(iter({"bell", "beacon"} & set(taught.recipes))), 1, {}, {}, {}, taught)

    def test_things_that_only_turn_back_stay_found_unless_a_mod_adds_a_way(self):
        self.assertEqual(learned([entry("leather", ["cobblestone"], own=True)], DEFAULT)[0], {})
        new, found = learned([entry("leather", ["cobblestone"])], DEFAULT)
        self.assertIn("leather", new)
        self.assertNotIn("leather", found)

    def test_what_gives_a_bucket_back_can_only_be_looked_up(self):
        cookbook, _ = book(entry("cake", ["milk_bucket"], ["egg"]))
        self.assertNotIn("cake", cookbook.teach(DEFAULT).recipes)
        self.assertEqual(cookbook.lookup("cake", DEFAULT), (1, dict(milk_bucket=1, egg=1), "hand"))

    def test_looks_up_also_what_he_cannot_make(self):
        cookbook, _ = book(entry("netherite_sword", ["a"], ["b"], kind="smithed"))
        self.assertEqual(cookbook.lookup("netherite_sword", DEFAULT)[2], "smithing")
        self.assertEqual(cookbook.lookup("iron_ingot", DEFAULT), (1, dict(raw_iron=1), "furnace"))
        self.assertIsNone(cookbook.lookup("castle", DEFAULT))

    def test_remembers_the_book_and_notices_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "book.json"
            self.assertTrue(book(entry("bell", ["dirt"]), path=path)[1])
            self.assertFalse(book(entry("bell", ["dirt"]), path=path)[1])
            self.assertTrue(book(entry("bell", ["sand"]), path=path)[1])
            path.write_text("[]")
            self.assertEqual(Cookbook(path).recipes, [])

    def test_a_rule_that_breaks_the_checks_is_refused(self):
        with self.assertRaises(ValueError):
            book(entry("Bad Name", ["dirt"]))[0].teach(DEFAULT)

    def test_choices_are_matched_as_a_whole(self):
        self.assertTrue(fits([["a", "b"], ["a"]], dict(a=1, b=1), {"p"}))
        self.assertFalse(fits([["a"], ["a"]], dict(a=1, b=1), {"p"}))


if __name__ == "__main__":
    unittest.main()
