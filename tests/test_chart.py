import asyncio
import tempfile
import unittest
from pathlib import Path

from minecraft_agent_core.chart import Chart, Voyage, launches, point_of
from minecraft_knowledge.vanilla import DEFAULT

RULES = dict(DEFAULT.policy["chart"], out=64)


class Land:
    """An atlas of rectangles of land in the sea, known within a square around the middle."""
    def __init__(self, *land, known=6):
        self.land, self.known = land, known

    def kind(self, x, z):
        return "." if any(a <= x <= b and c <= z <= d for a, b, c, d in self.land) else "~"

    def every(self):
        for cx in range(-self.known, self.known):
            for cz in range(-self.known, self.known):
                yield dict(chunk=[cx, cz], step=4, heights=[64]*16, kinds="".join(
                    self.kind(cx*16+i*4, cz*16+j*4) for j in range(4) for i in range(4)))

    def at(self, column):
        return (64 if self.kind(*column) == "." else 63, self.kind(*column))


def chart_of(atlas, path=None):
    chart = Chart(RULES, path)
    chart.read(atlas)
    return chart, chart.ground((0, 64, 0))


class ChartTests(unittest.TestCase):
    def test_frontier_until_the_island_is_known(self):
        chart, ground = chart_of(Land((-20, 200, -20, 20)))
        chunk, cell = chart.frontier(ground, (0, 64, 0))
        self.assertEqual(chunk[0], 6)  # Only in the east does land meet the unknown.
        self.assertIn(cell, ground)
        for z in range(-6, 6):
            chart.skip((6, z))
        self.assertIsNone(chart.frontier(ground, (0, 64, 0)))
        self.assertIsNone(chart_of(Land((-20, 40, -20, 20)))[0].frontier(ground, (900, 64, 0)))

    def test_only_the_side_asked_for(self):
        home = (0, 64, 0)
        chart, ground = chart_of(Land((-200, 200, -20, 20)))
        for side, column in (("east", 6), ("west", -7)):
            self.assertEqual(chart.frontier(ground, home, heading=side)[0][0], column)
        self.assertIsNone(chart.frontier(ground, home, heading="south"))
        chart, ground = chart_of(Land((-20, 20, -20, 20), (-80, -50, -12, 12), (-20, 20, 40, 70)))
        self.assertLess(point_of(chart.across(ground, home, "west")[1])[0], -40)
        self.assertIsNone(chart.across(ground, home, "east"))
        self.assertEqual(chart.outward(ground, home, "east")[0], "east")
        chart.headings.add("east")
        self.assertIsNone(chart.outward(ground, home, "east"))

    def test_nearest_other_land_but_no_rock_and_no_land_twice(self):
        chart, ground = chart_of(Land((-20, 20, -20, 20), (28, 28, 0, 0), (-80, -50, -12, 12), (-20, 20, 40, 70)))
        coast, landing, size = chart.across(ground, (0, 64, 0))
        self.assertIn(coast, ground)
        self.assertEqual((point_of(landing)[1], size), (40, 20))
        chart.reached(landing)
        self.assertLess(point_of(chart.across(ground, (0, 64, 0))[1])[0], -40)
        chart.reached(chart.across(ground, (0, 64, 0))[1])
        self.assertIsNone(chart.across(ground, (0, 64, 0)))

    def test_the_way_home_is_found_from_anywhere(self):
        atlas = Land((-20, 20, -20, 20), (60, 80, -40, 40))
        chart, homeland = chart_of(atlas)
        coast, landing = chart.homeward(chart.ground((64, 64, 30)), homeland)
        self.assertEqual((point_of(coast)[0], point_of(landing)[0]), (60, 20))
        self.assertIsNone(chart.homeward(homeland, homeland))

    def test_home_over_a_bank_he_can_climb(self):
        # Eve sat below a cliff and swam to the foot of it four times, with a beach further along (2026-12-31).
        chart, homeland = chart_of(Land((-20, 20, -40, 40), (32, 40, -36, -28)))
        ground = chart.ground((36, 64, -32))
        chart.heights.update({c: 63 for c, kind in chart.cells.items() if kind == "water"})
        chart.heights.update({c: 90 for c in homeland if point_of(c)[1] < 20})
        landing = chart.homeward(ground, homeland)[1]
        self.assertGreaterEqual(point_of(landing)[1], 20)
        again = chart.homeward(ground, homeland, [landing])[1]
        self.assertGreater(max(abs(again[0]-landing[0]), abs(again[1]-landing[1])), 3)
        chart.heights.update({c: 90 for c in homeland})
        self.assertIsNotNone(chart.homeward(ground, homeland))  # A cliff is better than nothing.

    def test_the_quickest_swim_counts_the_walk(self):
        chart, ground = chart_of(Land((-60, 20, -8, 8), (-60, -40, 16, 40), (44, 70, -8, 8)))
        self.assertEqual(point_of(chart.across(ground, (0, 64, 0))[1])[1], 16)
        self.assertEqual(point_of(chart.soonest(ground, (16, 64, 0), (0, 64, 0))[1])[0], 44)

    def test_a_narrow_channel_is_no_land(self):
        chart, ground = chart_of(Land((-20, 20, -20, 20), (28, 60, -20, 20)))
        self.assertLessEqual(max(point_of(c)[0] for c in ground), 20)
        self.assertIsNotNone(chart.homeward(chart.ground((29, 64, 0)), ground))
        heights = chart.heights
        for cell in heights:
            heights[cell] = 90 if cell == (0, 0) else 64
        self.assertGreater(len(chart.ground((0, 90, 0))), 50)  # Down from a peak.
        self.assertNotIn((0, 0), chart.ground((4, 64, 0)))  # But not up to it.

    def test_swims_to_someone(self):
        chart, ground = chart_of(Land((-20, 20, -20, 20), (60, 80, -40, 40)))
        coast, landing = chart.swim_to(ground, (0, 64, 0), (76, 64, 0), False)
        self.assertEqual((point_of(coast)[0], point_of(landing)[0]), (20, 60))
        coast, spot = chart.swim_to(ground, (0, 64, 0), (40, 62.6, 0), True)
        self.assertEqual(point_of(coast)[0], 20)
        self.assertLessEqual(abs(point_of(spot)[0]-40), 4)
        self.assertIsNone(chart.swim_to(ground, (0, 64, 0), (400, 64, 0), False))

    def test_every_direction_once(self):
        chart, ground = chart_of(Land((-20, 20, -20, 20)))
        tried = []
        while option := chart.outward(ground, (0, 64, 0)):
            tried.append(option[0])
            chart.headings.add(option[0])
        self.assertEqual(sorted(tried), ["east", "north", "south", "west"])

    def test_progress_is_kept_and_damage_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "deep" / "chart.json"
            chart = Chart(RULES, path)
            chart.headings.add("west")
            chart.away.append(((1, 2), (30, 4)))
            chart.skip((5, 6))
            chart.reached((9, 9))
            again = Chart(RULES, path)
            self.assertEqual((again.headings, again.away, again.skipped, again.visited),
                             ({"west"}, [((1, 2), (30, 4))], {(5, 6)}, {(2, 2)}))
            for text in ("{", '{"skipped": [[1]]}', "[]"):
                path.write_text(text)
                self.assertEqual(Chart(RULES, path).away, [])

    def test_launch_only_from_the_bank(self):
        for x, y, z in launches(Land((-20, 20, -20, 20)), (20, 0))[:5]:
            self.assertEqual((x, y), (20, 64))


class VoyageTests(unittest.TestCase):
    def sail(self, land, *, target=None, late=False, hurt_at=None, ending=None):
        chart, _ = chart_of(land)
        state = dict(x=20.5, z=.5, afloat=False)
        said, seen = [], []

        async def command(action, plan):
            result = {}
            if action == "cross":
                if state["x"] == hurt_at:
                    return False, [None, None, dict(result=dict(failure="health-dropped"))]
                if land.kind(*plan["to"]) != "~":
                    return False, [None, None, dict(result=dict(failure="no-water-route"))]
                state.update(x=plan["to"][0]+.5, z=plan["to"][1]+.5, afloat=True)
                seen.append(state["x"])
            elif action == "swim":
                state.update(afloat=False, x=state["x"] + (8 if land.kind(state["x"]+8, state["z"]) == "." else -8))
                if land.kind(state["x"], state["z"]) != ".":
                    return False, [None, None, dict(result=dict(failure="swim-failed"))]
            result["afloat"] = state["afloat"]
            return True, [None, dict(state=dict(position=[state["x"], 63, state["z"]])), dict(result=result)]

        async def tell(reply):
            said.append(reply)

        voyage = Voyage(command, chart, land, (20, 64, 0), target=target, heading="east", late=lambda: late, ending=ending, tell=tell)
        return asyncio.run(voyage.execute()), said, max(seen, default=20)

    def test_only_land_the_water_leads_to_is_in_sight(self):
        class Plateau(Land):
            def kind(self, x, z):
                return "!" if 60 <= x <= 90 and abs(z) <= 30 and not (70 <= x <= 80 and abs(z) <= 12) else super().kind(x, z)
        chart, ground = chart_of(Plateau((-20, 20, -20, 20), (70, 80, -12, 12)))
        self.assertIsNone(chart.sight((40, 63, 0), ground))
        chart, ground = chart_of(Land((-20, 20, -20, 20), (70, 80, -12, 12)))
        self.assertIsNotNone(chart.sight((40, 63, 0), ground))

    def test_gives_up_when_it_gets_no_nearer(self):
        chart, ground = chart_of(Land((-20, 20, -20, 20)))
        legs = []

        async def command(action, plan):
            if action == "survey":
                spot = [30, 63, 8*(len(legs) % 2)]  # Back and forth before the same shore.
                return True, [{}, dict(state=dict(position=spot)), dict(result=dict(afloat=True))]
            legs.append(action)
            return action == "swim" or len(legs) % 3 > 0, [dict(result=dict(failure="no-water-route"))]

        voyage = Voyage(command, chart, Land((-20, 20, -20, 20)), (20, 64, 0), target=(20, 0))
        self.assertEqual(asyncio.run(voyage.execute()), "back")
        self.assertLess(len(legs), 30)

    def test_turns_back_when_there_is_only_water(self):
        outcome, said, far = self.sail(Land((-20, 20, -20, 20), known=12))
        self.assertEqual((outcome, said), ("back", ["turning"]))
        self.assertLessEqual(far, 20+RULES["out"]+RULES["leg"])

    def test_turns_back_early_when_it_gets_late(self):
        _, said, far = self.sail(Land((-20, 20, -20, 20), known=12), late=True)
        self.assertEqual(said, ["turning"])
        self.assertLessEqual(far, 21+RULES["leg"])

    def test_lands_on_other_land(self):
        outcome, said, _ = self.sail(Land((-20, 20, -20, 20), (70, 110, -20, 20), known=12))
        self.assertEqual((outcome, said), ("landed", []))

    def test_goes_to_land_first_when_told_to_stop(self):
        async def ending():
            return "stop"
        outcome, said, _ = self.sail(Land((-20, 20, -20, 20), known=12), ending=ending)
        self.assertEqual((outcome, said), ("back", ["ashore"]))



class Gully:
    """A slope at height 100 with one spot in a gully, twelve blocks lower, right beside where he stands."""
    def every(self):
        for cx in range(-3, 3):
            for cz in range(-3, 3):
                yield dict(chunk=[cx, cz], step=4, kinds="."*16, heights=[88 if (cx, cz, n) == (0, 0, 5) else 100 for n in range(16)])


class GullyTests(unittest.TestCase):
    def test_he_is_on_the_slope_and_not_at_the_bottom_of_the_gully(self):
        chart = Chart(RULES)
        chart.read(Gully())
        self.assertEqual(len(chart.ground((6, 88, 6))), 1)
        self.assertGreater(len(chart.ground((6, 100, 6))), 500)


if __name__ == "__main__":
    unittest.main()
