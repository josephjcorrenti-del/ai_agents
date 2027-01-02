import json
import tempfile
import unittest
from pathlib import Path

from ai_agent_core.assignments import Assignments
from minecraft_agent_core.atlas import Atlas
from minecraft_agent_core.caesar import better_weapon, decide
from minecraft_agent_core.come import Ground, leg
from ai_agent_core.experience import Experience
from minecraft_knowledge.vanilla import DEFAULT
from test_knowledge import GROVE, play

TRAVEL = DEFAULT.policy["travel"]


def chart(changes=(), chunk=(0, 0), step=1, sights=()):
    """A flat chunk with its feet level at 64, and other columns as (x, z): (height, kind)."""
    size = 16 // step
    heights, kinds = [64]*size**2, ["."]*size**2
    for (x, z), (height, kind) in dict(changes).items():
        heights[z*size+x], kinds[z*size+x] = height, kind
    return dict(chunks=[dict(chunk=list(chunk), ring=0 if step == 1 else 2, step=step, heights=heights, kinds="".join(kinds), blocks={})],
                sights=list(sights))


def band(columns, value):
    return {(x, z): value for x in columns for z in range(16)}


def ground(changes=(), experience=None):
    atlas = Atlas()
    atlas.take(chart(changes))
    return Ground(atlas, experience, TRAVEL)


class AtlasTests(unittest.TestCase):
    def test_what_was_seen_survives_a_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            atlas = Atlas(folder)
            atlas.take(chart({(3, 4): (66, "#")}, chunk=(-1, 2), sights=[dict(name="iron_ore", at=[-5, 60, 40])]),
                       [dict(item="white_wool", position=[-3.5, 64, 35.5])])
            atlas.flush()
            again = Atlas(folder)
            self.assertEqual(again.at((-13, 36)), (66, "#"))
            self.assertEqual(again.find({"iron_ore"}, (0, 64, 0), 100), [(-5, 60, 40)])
            self.assertEqual(again.find({"white_wool"}, (0, 64, 0), 100), [(-4, 64, 35)])
            self.assertEqual(again.find({"iron_ore"}, (0, 64, 0), 20), [])
            again.forget((-5, 60, 40), {"iron_ore"})
            again.flush()
            self.assertEqual(Atlas(folder).find({"iron_ore"}, (0, 64, 0), 100), [])

    def test_a_coarse_view_never_replaces_detail(self):
        atlas = Atlas()
        atlas.take(chart({(0, 0): (70, "#")}))
        atlas.take(chart(step=4))
        self.assertEqual(atlas.at((0, 0)), (70, "#"))
        atlas.take(chart(chunk=(1, 0), step=4))
        self.assertIsNone(atlas.at((16, 0)))
        self.assertEqual(atlas.guess((16, 0)), (64, "."))

    def test_columns_out_of_range_keep_what_was_known(self):
        atlas = Atlas()
        atlas.take(chart({(2, 2): (50, "~")}))
        atlas.take(chart({(2, 2): (0, "?")}))
        self.assertEqual(atlas.at((2, 2)), (50, "~"))

    def test_damaged_files_count_as_unseen(self):
        with tempfile.TemporaryDirectory() as folder:
            for text in ("", "[]", '{"step": 1}', '{"step": 1, "chunk": [0, 0], "heights": [1], "kinds": ".", "blocks": {}}'):
                (Path(folder) / "0.0.json").write_text(text)
                self.assertIsNone(Atlas(folder).at((0, 0)))


class AmountTests(unittest.TestCase):
    def test_reads_in_portions_and_tells_how_much_there_is(self):
        with tempfile.TemporaryDirectory() as folder:
            first, size = Atlas(folder), 16
            for x, step, count in ((0, 4, 3), (2, 1, 9)):
                cells = (16//step)**2
                first.take(dict(chunks=[dict(chunk=[x, 0], ring=0, step=step, heights=[64]*cells, kinds="."*cells, blocks=dict(lava=dict(count=count, at=[x*size, 63, 0])))]))
            first.flush()
            again = Atlas(folder)
            self.assertEqual(sorted(again.unread()), [(0, 0), (2, 0)])
            again.load((0, 0))
            self.assertEqual(again.unread(), [(2, 0)])
            self.assertEqual(again.amounts("lava", (40, 64, 0), 100), [((32, 63, 0), 9), ((0, 63, 0), 48)])
            self.assertEqual(again.amounts("lava", (40, 64, 0), 20), [((32, 63, 0), 9)])
            self.assertEqual(Atlas().unread(), [])


class GroundTests(unittest.TestCase):
    def go(self, land, far=(12.5, 64, 8.5)):
        path, _ = land.path((2, 64, 8), far, 1, 40)
        legs = [leg(land, (x, y, z), path[i:], 1, 20) for i, ((x, z), y) in enumerate((path or ())[:-1])]
        # Ground outside the chart is only guessed, so he cannot walk there yet.
        return [step[0] for step in legs] if legs and all(legs) else None

    def test_swims_only_as_far_as_he_has_learned(self):
        first = TRAVEL["first_swim"]
        narrow, wide = band(range(5, 5+first), (63, "~")), band(range(5, 6+first), (63, "~"))
        self.assertIn("swim", self.go(ground(narrow)))
        self.assertIsNone(self.go(ground(wide)))
        experience = Experience()
        experience.record("swim", True, size=first)
        self.assertIn("swim", self.go(ground(wide, experience)))
        for _ in range(3):
            experience.record("plants", False)
        self.assertTrue(experience.avoid("plants"))

    def test_drops_two_but_not_three_and_not_after_injuries(self):
        self.assertIn("down", self.go(ground(band(range(6, 16), (62, "."))), (12.5, 62, 8.5)))
        self.assertIsNone(self.go(ground(band(range(6, 16), (61, "."))), (12.5, 61, 8.5)))
        hurt = Experience()
        hurt.record("drop", True, hurt=6)
        self.assertIsNone(self.go(ground(band(range(6, 16), (62, ".")), hurt), (12.5, 62, 8.5)))

    def test_never_drops_into_a_pit(self):
        pit = {(x, z): (62, ".") for x in range(6, 11) for z in range(5, 11)}
        self.assertIsNone(self.go(ground(pit), (8.5, 62, 8.5)))
        stairs = {**pit, (10, 11): (63, "."), (10, 12): (64, ".")}
        self.assertIsNotNone(self.go(ground(stairs), (8.5, 62, 8.5)))

    def test_a_step_needs_room_over_its_lower_side(self):
        bank = band(range(6, 16), (65, "."))
        self.assertIn("up", self.go(ground(bank), (12.5, 65, 8.5)))
        low = band([5], (64, "c"))
        self.assertIsNone(self.go(ground({**bank, **low}), (12.5, 65, 8.5)))
        self.assertIn("trim", self.go(ground({**bank, **band([5], (64, "l"))}), (12.5, 65, 8.5)))
        self.assertIn("up", self.go(ground({**bank, **{k: v for k, v in low.items() if k != (5, 9)}}), (12.5, 65, 8.5)))

    def test_glides_over_ice(self):
        self.assertIn("glide", self.go(ground(band(range(4, 9), (64, "i")))))

    def test_walks_over_farmland_but_never_drops_onto_it(self):
        self.assertIn("glide", self.go(ground(band(range(4, 9), (64, "f")))))
        for kind, found in (("f", False), ("d", True)):
            lower = {**band(range(6, 16), (63, ".")), **band(range(6, 9), (63, kind))}
            self.assertEqual(self.go(ground(lower), (12.5, 63, 8.5)) is not None, found)

    def test_names_only_what_really_stopped_him(self):
        for near, far, reason in (("#", "~", "#"), ("~", "#", "~")):
            land = ground({**band([8], (64, near)), (0, 0): (64, far)})
            self.assertEqual(land.path((2, 64, 8), (12.5, 64, 8.5), 1.75, 7)[1], {reason})

    def test_a_drop_does_not_hide_what_was_seen_from_below(self):
        atlas = Atlas()
        atlas.take(chart({(3, 3): (40, "v")}))
        self.assertEqual(atlas.at((3, 3)), (40, "v"))
        atlas.take(chart({(3, 3): (30, ".")}))
        atlas.take(chart({(3, 3): (40, "v")}))
        self.assertEqual(atlas.at((3, 3)), (30, "."))

    def test_cuts_leaves_only_without_a_way_around(self):
        hedge = band([6], (64, "L"))
        self.assertIn("trim", self.go(ground(hedge)))
        self.assertNotIn("trim", self.go(ground({k: v for k, v in hedge.items() if k != (6, 9)})))
        land = ground(hedge)
        land.thick |= set(hedge)
        self.assertIsNone(self.go(land))


class ExperienceTests(unittest.TestCase):
    def test_lessons_are_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "deep" / "adam.json"
            self.assertTrue(Experience(path).record("large_fern", True))
            again = Experience(path)
            self.assertFalse(again.record("large_fern", True))
            self.assertEqual(again.tried("large_fern")["worked"], 2)
            path.write_text("broken")
            self.assertEqual(Experience(path).known, {})


class AssignmentTests(unittest.TestCase):
    def test_an_order_is_remembered_until_it_is_done(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "orders.json"
            Assignments(path).open("make", "iron_sword", 1)
            tasks = Assignments(path)
            entry = tasks.next()
            self.assertEqual((entry["kind"], entry["goal"]), ("make", "iron_sword"))
            tasks.done(entry)
            self.assertIsNone(Assignments(path).next())
            self.assertEqual(json.loads(path.read_text())["orders"], [])

    def test_failures_wait_longer_and_are_set_aside(self):
        tasks = Assignments()
        entry = tasks.open("get", "sand", 3)
        self.assertTrue(tasks.failed(entry, "no sand", 60, 2))
        self.assertIsNone(tasks.next())  # Not due yet.
        self.assertFalse(tasks.failed(entry, "no sand", 60, 2))
        self.assertEqual(entry["state"], "aside")
        tasks.change(("aside",), "open")
        self.assertIs(tasks.next(), entry)

    def test_the_side_asked_for_last_is_charted_first(self):
        tasks = Assignments()
        tasks.open("make", "stick", 1)
        tasks.open("chart", "charting", 1)
        east = tasks.open("chart", "charting east", 1)
        self.assertEqual([i["goal"] for i in tasks.items], ["stick", "charting east", "charting"])
        tasks.done(tasks.next())
        self.assertIs(tasks.next(), east)
        tasks.failed(east, "not finished yet", 60, 3)
        self.assertIsNone(tasks.next())  # The rest of the chart waits as well.
        tasks.done(east)
        self.assertEqual(tasks.next()["goal"], "charting")

    def test_stop_pauses_and_the_same_order_is_not_added_twice(self):
        tasks = Assignments()
        tasks.open("get", "sand", 3)
        tasks.open("get", "sand", 5)
        self.assertEqual([i["quantity"] for i in tasks.items], [5])
        self.assertEqual(tasks.change(("open",), "paused"), 1)
        self.assertIsNone(tasks.next())
        self.assertEqual(tasks.drop(), 1)


class SwordTests(unittest.TestCase):
    def test_a_sword_and_a_bed_are_planned_the_same_way(self):
        plan = decide("iron_sword", 1, {}, {}, {}, DEFAULT)
        self.assertEqual(plan.missing["raw_iron"], 2)
        self.assertIn("cobblestone", plan.missing)
        plan = decide("iron_sword", 1, {}, dict(iron_ingot=2, stick=1, oak_log=2), {}, DEFAULT)
        self.assertEqual((plan.missing, plan.withdraw["iron_ingot"]), ({}, 2))

    def test_a_better_weapon_costs_nothing_the_goal_needs(self):
        carried = dict(cobblestone=2, stick=1, crafting_table=1, stone_pickaxe=1)
        self.assertEqual(better_weapon(carried, lambda left: True, DEFAULT), "stone_sword")
        self.assertIsNone(better_weapon(carried, lambda left: left.get("cobblestone"), DEFAULT))
        self.assertIsNone(better_weapon(dict(carried, stick=0), lambda left: True, DEFAULT))
        self.assertIsNone(better_weapon(dict(carried, stone_sword=1), lambda left: True, DEFAULT))

    def test_the_terminal_sends_ore_work_to_the_chat(self):
        for product in ("iron_sword", "torch"):
            _, task = play(product, trees=GROVE)
            self.assertIn("Ask for it in chat", str(task.run.history[-1]))


if __name__ == "__main__":
    unittest.main()
