import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai_agent_core.diary import Diary
from minecraft_agent_core.initiative import ideas
from minecraft_agent_core.bases import allowance, supplies
from minecraft_agent_core.mine import CAVERNS, Mine, charge, excess, fillers, lumps, plenty, shortage, treasures, vein, worth
from minecraft_agent_core.production import production
from minecraft_agent_core.places import MINE, recall, remark
from minecraft_knowledge.vanilla import DEFAULT

RULES = DEFAULT.policy["mine"]
STAIRS = [(n, 64-n, 0) for n in range(40)]


def view(places=STAIRS, ores=(), spawners=(), sky=(), lights=()):
    return dict(places=[list(p) for p in places], sky=[list(p) for p in sky], lights=[list(p) for p in lights], spawners=[list(p) for p in spawners],
                ores=[dict(name=n, at=list(at), hard=hard) for n, at, hard in ores])


def known(**options):
    mine = Mine()
    mine.begin((0, 64, 0))
    mine.take(view(**options), (0, 64, 0))
    return mine

GOODS = RULES["room"]["supplies"]

class MineTest(unittest.TestCase):
    def test_follows_the_stairs_and_not_a_cave_beside_them(self):
        cave = [(x, 44, z) for x in range(20, 32) for z in range(1, 12)] + [(25, 43-n, 6) for n in range(4)]
        self.assertEqual(known(places=STAIRS+cave).spine(), STAIRS)

    def test_leaves_the_ore_somebody_else_is_going_for(self):
        # Adam and Eve both walked to the same coal and stood in the same place (2026-12-28).
        ores = [("coal_ore", (20, 45, 1), False), ("coal_ore", (21, 45, 1), False), ("iron_ore", (30, 34, 4), False)]
        mine = known(ores=ores)
        self.assertEqual(mine.ore((10, 54, 0), RULES)[0], (20, 45, 1))
        self.assertEqual(mine.ore((10, 54, 0), RULES, others={vein((20, 45, 1))})[0], (30, 34, 4))
        self.assertIsNone(known(ores=ores[:2]).ore((10, 54, 0), RULES, others={vein((20, 45, 1))}))

    def test_nearest_ore_first_and_a_short_way_to_one_behind_rock(self):
        mine = known(ores=[("iron_ore", (20, 45, 1), False), ("coal_ore", (30, 34, 4), False)])
        at, stand, cells, path = mine.ore((10, 54, 0), RULES)
        self.assertEqual((at, stand, cells), ((20, 45, 1), (20, 44, 0), []))
        self.assertEqual(path[0], (10, 54, 0))
        mine.refused[at] = "water"
        at, stand, cells, _ = mine.ore((10, 54, 0), RULES)
        self.assertEqual(at, (30, 34, 4))
        self.assertTrue(1 <= len(cells) <= RULES["detour"] and all(c[1] == stand[1] for c in cells))

    def test_ore_in_a_floor_is_dug_from_beside_it_and_only_with_something_to_close_the_hole(self):
        level = [(40+n, 25, 0) for n in range(9)]
        mine, at = known(places=STAIRS+level, ores=[("coal_ore", (45, 24, 0), False)]), (45, 24, 0)
        self.assertIsNone(mine.ore((41, 25, 0), RULES))
        self.assertEqual(mine.ore((41, 25, 0), RULES, True)[:3], (at, (44, 25, 0), []))
        self.assertEqual(mine.beside_ores((44, 25, 0)), [])
        self.assertEqual(mine.beside_ores((44, 25, 0), True), [at])
        self.assertEqual(mine.beside_ores((45, 25, 0), True), [])  # Not what he stands on.
        self.assertNotIn(at, mine.refused)
        mine.ores[45, 25, 1] = "iron_ore"  # In the wall.
        self.assertEqual(mine.ore((41, 25, 0), RULES, True)[0], (45, 25, 1))

    def test_ore_out_of_sight_in_a_corner_is_not_gone(self):
        mine, at, here = known(ores=[("copper_ore", (21, 46, 0), False)]), (21, 46, 0), (20, 44, 0)
        mine.take(dict(view(), near=[list(at)]), here)
        self.assertIn(at, mine.ores)
        mine.take(dict(view(), near=[]), here)
        self.assertNotIn(at, mine.ores)

    def test_what_he_came_for_is_worth_a_longer_way(self):
        mine = known(ores=[("copper_ore", (12, 53, 1), False), ("deepslate_coal_ore", (30, 35, 1), False)])
        self.assertEqual(mine.ore((10, 54, 0), RULES)[0], (12, 53, 1))
        self.assertEqual(mine.ore((10, 54, 0), RULES, goal="coal")[0], (30, 35, 1))

    def test_common_ore_he_did_not_come_for_is_not_worth_the_stairs(self):
        mine = known(ores=[("copper_ore", (35, 30, 1), False)])
        self.assertIsNotNone(mine.ore((5, 59, 0), RULES))
        self.assertIsNone(mine.ore((5, 59, 0), RULES, goal="coal"))
        self.assertIsNotNone(mine.ore((25, 39, 0), RULES, goal="coal"))
        mine.ores[35, 30, 1] = "gold_ore"
        self.assertIsNotNone(mine.ore((5, 59, 0), RULES, goal="coal"))

    def test_a_tunnel_begun_far_from_the_wanted_height_waits(self):
        mine = known(places=STAIRS+[(34, 30, -n) for n in range(5)])
        begun = dict(start=(34, 30, 0), direction="north", length=4, why="")
        mine.tunnels = [begun]
        self.assertGreater(mine.tunnel(50, RULES)["start"][1], 46)
        self.assertIs(mine.tunnel(30, RULES), begun)

    def test_ore_beside_a_floor_is_reached_from_on_top(self):
        level = [(40+n, 25, 0) for n in range(9)]
        mine = known(places=STAIRS+level, ores=[("coal_ore", (45, 24, 1), False)])
        self.assertEqual(mine.ore((41, 25, 0), RULES, True)[1:3], ((45, 25, 0), [(45, 25, 1)]))

    def test_a_few_pieces_of_rubble_stay_to_close_holes_with(self):
        self.assertEqual(fillers(dict(cobblestone=3, gravel=9, coal=2), DEFAULT), dict(cobblestone=3))
        keep = RULES["filler"]
        self.assertEqual(excess(dict(cobblestone=keep, gravel=9), DEFAULT), dict(gravel=9))
        self.assertEqual(excess(dict(cobblestone=40), DEFAULT), dict(cobblestone=40-keep))

    def test_leaves_ore_near_a_spawner_and_what_is_too_hard(self):
        self.assertIsNone(known(ores=[("iron_ore", (20, 45, 1), False)], spawners=[(22, 44, 5)]).ore((10, 54, 0), RULES))
        mine = known(ores=[("diamond_ore", (20, 45, 1), True)])
        self.assertIsNone(mine.ore((10, 54, 0), RULES))
        mine.take(view(ores=[("diamond_ore", (20, 45, 1), False)]), (10, 54, 0))  # With a better pickaxe.
        self.assertIsNotNone(mine.ore((10, 54, 0), RULES))

    def test_a_better_pickaxe_brings_back_ore_and_tunnels_out_of_sight(self):
        mine = known(ores=[("gold_ore", (31, 34, -3), True)])
        mine.tunnels = [dict(start=(30, 34, 0), direction="north", length=2, why="hard"), dict(start=(30, 34, 0), direction="south", length=2, why="hard")]
        mine.ores[30, 35, -3] = "redstone_ore"
        mine.refused[30, 35, -3] = "hard"
        self.assertTrue(mine.too_hard())
        mine.take(view(), (10, 54, 0))
        self.assertTrue(mine.too_hard())
        mine.take(dict(view(), breaks=["gold_ore", "redstone_ore"]), (10, 54, 0))
        self.assertFalse(mine.too_hard())
        self.assertEqual([t["why"] for t in mine.tunnels], ["", "hard"])

    def test_ore_he_gave_up_on_gets_another_chance_but_not_for_ever(self):
        mine, at = known(ores=[("iron_ore", (20, 45, 1), False)]), (20, 45, 1)
        for trip in range(4):
            mine.trips = trip
            mine.begin(mine.entrance, RULES["tries"])
            mine.begin(mine.entrance, RULES["tries"])  # Going on after a call is not a new trip.
            self.assertEqual(at in mine.refused, trip == 3)
            mine.refuse(at, "no way there") if trip < 3 else None
        mine.refused[at] = "lava"
        mine.trips, mine.tries = 9, {}
        mine.begin(mine.entrance, RULES["tries"])
        self.assertIn(at, mine.refused)

    def test_tunnels_leave_the_stairs_sideways_near_the_wanted_height(self):
        mine = known()
        first = mine.tunnel(30, RULES)
        self.assertEqual((first["start"][1], first["direction"]), (30, "north"))
        self.assertEqual(mine.cells(first, RULES, 4), [(34, 30, -n) for n in (1, 2, 3, 4)])
        self.assertIs(mine.tunnel(30, RULES), first)
        first["why"] = "water"
        self.assertEqual(mine.tunnel(30, RULES)["direction"], "south")
        mine.tunnels[-1]["why"] = "cave"
        third = mine.tunnel(30, RULES)
        self.assertGreaterEqual(abs(third["start"][1]-30), RULES["apart"])

    def dug_out(self, length):
        """All ground beside the stairs is used up. One tunnel at height 30 runs north."""
        mine = known()
        mine.tunnels = [dict(start=p, direction=d, length=0, why="water") for p in STAIRS for d in ("north", "south")]
        mine.tunnels.append(dict(start=(34, 30, 0), direction="north", length=length, why="it is long enough"))
        mine.places |= {(34, 30, -n) for n in range(length+1)}
        return mine

    def test_he_digs_across_a_tunnel_first_and_makes_it_longer_after_that(self):
        mine = self.dug_out(32)
        begun = []
        while (branch := mine.tunnel(30, RULES)) and "limit" in branch:
            self.assertEqual(branch["start"][2] % RULES["apart"], 0)
            self.assertIn(branch["direction"], ("east", "west"))
            self.assertLessEqual(len(mine.cells(branch, RULES, 64)), RULES["branch"])
            begun.append((branch["start"], branch["direction"]))
            branch["why"] = "cave"
        self.assertEqual(len(begun), len(set(begun)))
        self.assertEqual(len(begun), 2*32//RULES["apart"])
        self.assertEqual((branch["length"], branch["why"]), (32, ""))
        self.assertEqual(len(mine.cells(branch, RULES, 64)), RULES["length"]-32)

    def test_a_tunnel_that_failed_for_no_known_reason_is_tried_on_the_next_trip(self):
        mine = known(ores=[])
        mine.begin(mine.entrance)
        mine.tunnels = [dict(start=(30, 34, 0), direction=way, length=2, why=why) for way, why in (("north", "refused"), ("south", "water"))]
        mine.begin(mine.entrance)  # Going on after a call is not a new trip.
        self.assertEqual([t["why"] for t in mine.tunnels], ["refused", "water"])
        mine.trips += 1
        mine.begin(mine.entrance)
        self.assertEqual([t["why"] for t in mine.tunnels], ["", "water"])

    def test_across_a_tunnel_goes_before_a_new_one_off_the_stairs(self):
        mine = known(places=STAIRS+[(34, 30, -n) for n in range(33)])
        mine.tunnels = [dict(start=(34, 30, 0), direction="north", length=32, why="it is long enough")]
        self.assertIn(mine.tunnel(30, RULES)["direction"], ("east", "west"))

    def test_branches_keep_away_from_other_ways_and_the_room(self):
        mine = self.dug_out(RULES["length"])
        mine.places |= {(44, 31, -n) for n in range(60)}  # Another way ten blocks to the east.
        self.assertEqual(mine.clearance((34, 30, -8), "east", 24, RULES), 8)
        self.assertEqual(mine.clearance((34, 30, -8), "west", 24, RULES), 24)
        mine.spawners = {(20, 30, -8)}
        self.assertEqual(mine.clearance((34, 30, -8), "west", 24, RULES), 0)

    def test_ore_out_of_sight_is_tried_from_other_places(self):
        mine = known(ores=[("iron_ore", (20, 46, 1), False)])
        for x in (20, 21, 19):
            self.assertNotIn((20, 46, 1), mine.refused)
            mine.miss((20, 46, 1), (x, 44, 0), "hidden")
            self.assertEqual(mine.beside_ores((x, 44, 0)), [])
        self.assertEqual(mine.refused[(20, 46, 1)], "hidden")
        mine.miss((30, 35, 1), (30, 34, 0), "water")
        self.assertEqual(mine.refused[(30, 35, 1)], "water")

    def test_no_tunnel_begins_where_a_torch_hangs(self):
        self.assertNotEqual(known(lights=[(34, 31, 0)]).tunnel(30, RULES)["start"], (34, 30, 0))
        mine = known(lights=[(34, 31, 0)])
        mine.take(view(), (33, 31, 0))  # Somebody took it away.
        self.assertEqual(mine.tunnel(30, RULES)["start"], (34, 30, 0))

    def test_no_tunnel_close_under_the_ground(self):
        self.assertIsNone(known(places=STAIRS[:6]).tunnel(16, RULES))

    def test_open_ground_is_not_the_mine(self):
        field = [(x, 60, 30) for x in range(-20, 20)]
        mine = known(places=STAIRS+field, sky=field+STAIRS[:3])
        self.assertFalse(set(field) & mine.places)
        self.assertFalse(mine.inside((0, 60, 30)))
        self.assertTrue(mine.inside((10, 54, 0)))
        self.assertFalse(mine.inside((1, 63, 0)))

    def test_remembers_between_sessions_and_starts_over_elsewhere(self):
        with tempfile.TemporaryDirectory() as home:
            path = Path(home)/"mines"/"x.json"
            mine = Mine(path)
            mine.begin((0, 64, 0))
            mine.take(view(ores=[("iron_ore", (20, 45, 1), False)]), (0, 64, 0))
            mine.tunnel(30, RULES)
            mine.trips = 2
            mine.save()
            again = Mine(path)
            self.assertEqual((again.places, again.ores, again.tunnels, again.trips), (mine.places, mine.ores, mine.tunnels, 2))
            again.begin((100, 70, 100))
            self.assertEqual((again.places, again.trips), (set(), 0))
            path.write_text("{broken")
            self.assertIsNone(Mine(path).entrance)

    def test_a_refused_step_is_not_walked_again(self):
        mine = known()
        mine.shut.add(((5, 59, 0), (6, 58, 0)))
        self.assertIsNone(mine.way((0, 64, 0), (10, 54, 0)))

    def test_side_tunnels_also_leave_a_tunnel_that_ended_at_water(self):
        level = [(30, 34, n) for n in range(1, 21)]
        mine = known(places=STAIRS+level)
        mine.tunnels = [dict(start=(30, 34, 0), direction="south", length=20, why="water")]
        branch = mine.tunnel(34, RULES)
        self.assertEqual((branch["start"][1], branch["limit"] > 0), (34, True))
        starts = {t["start"][2] for _, t in mine.openings(34, RULES) if "limit" in t}
        self.assertEqual(starts, {4, 8, 12, 16})  # Not at 20, where the water is.
        self.assertFalse(any(t is mine.tunnels[0] for _, t in mine.openings(34, RULES)))  # Nor does he go on into it.

    def test_only_heights_within_reach_and_where_nobody_digs(self):
        mine = known()
        heights = {t["start"][1] for _, t in mine.openings(40, RULES, 6)}
        self.assertTrue(heights and all(34 <= y <= 46 for y in heights))
        self.assertFalse({37, 38, 39, 40, 41, 42, 43} & {t["start"][1] for _, t in mine.openings(40, RULES, 6, {40})})
        self.assertIsNone(mine.tunnel(40, RULES, 6, range(34, 47)))
        # Stairs that do not go down far enough are used as far as they go.
        self.assertTrue(known(places=STAIRS[:20]).openings(0, RULES, 4))

    def test_the_stairs_go_on_down_from_their_end(self):
        mine = known()
        self.assertIsNone(mine.deepen(25, RULES))  # They are deep enough.
        self.assertIsNotNone(mine.deepen(-20, RULES, begin=False))
        self.assertEqual(mine.stairs, [])
        stairs = mine.deepen(-20, RULES)
        self.assertEqual((stairs["start"], stairs["direction"], stairs["limit"]), ((39, 25, 0), "east", 45))
        self.assertEqual(mine.cells(stairs, stairs, 3, 1), [(40, 24, 0), (41, 23, 0), (42, 22, 0)])
        mine.places |= set(mine.cells(stairs, stairs, 3, 1))
        stairs["length"] = 3
        self.assertIs(mine.deepen(-20, RULES), stairs)
        stairs["why"] = "lava"
        other = mine.deepen(-20, RULES)
        self.assertEqual(other["start"], (42, 22, 0))
        self.assertNotEqual(other["direction"], "west")
        for s in mine.stairs:
            s["why"] = "lava"
        mine.stairs *= RULES["stairs"]
        self.assertIsNone(mine.deepen(-20, RULES))  # Tried often enough.

    def test_stairs_keep_away_from_open_places_below(self):
        mine = known(places=STAIRS+[(x, 14, z) for x in range(45, 60) for z in range(-6, 7)])
        self.assertLess(mine.deepen(-20, RULES)["limit"], 15)

    def test_in_a_cavern_he_goes_to_what_he_has_not_seen(self):
        cave = [(x, 44, z) for x in range(20, 32) for z in range(1, 30)]
        mine, here = known(), (20, 44, 0)
        mine.take(dict(view(places=STAIRS+cave), unseen=[list(p) for p in cave if p[2] > 15]), here)
        place, path = mine.frontier(here, RULES)
        self.assertEqual((place[2], path[0], path[-1]), (16, here, place))
        mine.take(view(places=cave), place)
        self.assertIsNone(mine.frontier(place, RULES))
        mine.take(dict(view(places=cave), unseen=[list(p) for p in cave]), place)
        self.assertIsNone(mine.frontier(place, RULES))  # What he has seen once stays seen.

    def test_stays_out_of_the_part_near_a_spawner(self):
        cave = [(x, 44, z) for x in range(20, 32) for z in range(1, 30)]
        mine = known()
        mine.take(dict(view(places=STAIRS+cave, spawners=[(25, 44, 25)]), unseen=[list(p) for p in cave if p[2] > 15]), (20, 44, 0))
        self.assertIsNone(mine.frontier((20, 44, 0), RULES))

    def test_opens_a_cave_a_tunnel_ended_at_only_once(self):
        mine = known(places=STAIRS+[(20, 44, -n) for n in range(6)])
        mine.tunnels = [dict(start=(20, 44, 0), direction="north", length=5, why="cave")]
        tunnel, path = mine.breach((20, 44, 0), RULES)
        self.assertEqual(path[-1], (20, 44, -5))
        tunnel["why"] = "opened"
        self.assertIsNone(mine.breach((20, 44, 0), RULES))

    def test_opens_no_cave_close_to_a_spawner(self):
        # He keeps further away than elsewhere, because he digs on a little to get through.
        for far, opens in ((RULES["keep_off"]+RULES["detour"]+1, True), (RULES["keep_off"]+1, False)):
            mine = known(places=STAIRS+[(20, 44, -n) for n in range(6)])
            mine.tunnels = [dict(start=(20, 44, 0), direction="north", length=5, why="cave")]
            mine.spawners = {(20, 44, -5-far)}
            self.assertEqual(mine.breach((20, 44, 0), RULES) is not None, opens)

    def test_ore_beside_a_cave_gets_one_more_chance_from_the_other_side(self):
        at = (22, 45, 4)
        mine = known(ores=[("diamond_ore", at, False)])
        mine.refuse(at, "cave")
        mine.take(view(places=[(22, 44, 5)], ores=[("diamond_ore", at, False)]), (22, 44, 5))
        self.assertNotIn(at, mine.refused)
        mine.refuse(at, "cave")
        mine.take(view(places=[(22, 44, 6)], ores=[("diamond_ore", at, False)]), (22, 44, 5))
        self.assertIn(at, mine.refused)
        self.assertEqual(mine.spare(), {at})

    def test_every_ore_near_him_counts_in_a_cavern(self):
        cave = [(x, 44, z) for x in range(20, 32) for z in range(1, 14)]
        mine = known(places=STAIRS+cave, ores=[("coal_ore", (25, 45, 14), False)])
        self.assertEqual(mine.ore((20, 44, 0), RULES, goal=CAVERNS)[0], (25, 45, 14))

    def test_steps_nobody_can_climb_are_no_way_and_are_remembered(self):
        with tempfile.TemporaryDirectory() as folder:
            mine = Mine(Path(folder)/"mine.json")
            mine.begin((0, 64, 0))
            low, high = (20, 44, 0), (19, 45, 0)
            mine.take(dict(view(), barred=[[list(low), list(high)]], whole=True), (18, 46, 0))
            self.assertIsNone(mine.way(high, low))
            self.assertIsNone(mine.way(low, high))
            mine.save()
            mine = Mine(mine.path)
            self.assertIsNone(mine.way(low, high))
            mine.take(dict(view(), barred=[], whole=True), (18, 46, 0))  # Somebody made room above it.
            self.assertTrue(mine.way(low, high))

    def test_forgets_places_that_are_gone(self):
        flat = [(x, 44, 1) for x in range(20, 60)]
        mine, here = known(places=STAIRS+flat), (20, 44, 0)
        seen = dict(view(places=STAIRS+[p for p in flat if p[0] < 25 or p[0] > 25 and p[0] < 30]), barred=[])
        mine.take(dict(seen, whole=False), here)
        self.assertIn((30, 44, 1), mine.places)  # Too far away to be sure in a crowd.
        mine.take(dict(seen, whole=True), here)
        self.assertNotIn((25, 44, 1), mine.places)
        self.assertNotIn((30, 44, 1), mine.places)
        self.assertIn((31, 44, 1), mine.places)  # Out of sight now, so it may still be there.

    def test_notices_that_a_step_is_gone(self):
        mine, here = known(places=STAIRS), (20, 44, 0)
        gone = (19, 45, 0)
        self.assertIn(gone, mine.places)
        # The block under the step was taken, so he can stand a block lower there, and the next step is too high.
        mine.take(dict(view(places=[here, (19, 44, 0)]), barred=[], whole=True), here)
        self.assertNotIn(gone, mine.places)
        top = mine.beside(mine.entrance, 6)
        self.assertEqual(mine.gaps(here, top)[0], (here, (19, 44, 0)))
        # An opening beside the step changes nothing, and neither does a hole elsewhere that leads nowhere.
        mine, side = known(places=STAIRS), (19, 45, 1)
        mine.places |= {(20, 43, 1), (20, 43, 2)}
        mine.take(dict(view(places=[here, (19, 44, 0), side]), barred=[], whole=True), here)
        self.assertNotIn(gone, mine.places)
        self.assertEqual(mine.gaps(here, top)[0], (here, (19, 44, 0)))
        self.assertIsNone(mine.way(here, mine.beside(mine.entrance, 6)))

    def test_ordinary_trips_stay_out_of_caves(self):
        cave = [(x, 44, z) for x in range(20, 32) for z in range(1, 14)]
        mine = known(places=STAIRS+cave, ores=[("iron_ore", (25, 45, 14), False), ("iron_ore", (30, 35, 0), False)])
        here = (20, 44, 0)
        self.assertEqual(mine.ore(here, RULES, goal="raw_iron")[0], (30, 35, 0))
        del mine.ores[30, 35, 0]
        self.assertIsNone(mine.ore(here, RULES, goal="raw_iron"))
        self.assertEqual(mine.ore(here, RULES, goal=CAVERNS)[0], (25, 45, 14))
        self.assertFalse(mine.caves() & set(STAIRS))
        self.assertTrue(mine.way((25, 44, 10), here))  # Out of one he always finds his way.

    def test_a_small_hole_he_dug_is_no_cave(self):
        hole = [(x, 44, z) for x in range(20, 24) for z in range(1, 5)]
        self.assertFalse(known(places=STAIRS+hole).caves())

    def test_no_tunnel_beyond_a_cave(self):
        cave = [(x, 44, z) for x in range(20, 32) for z in range(1, 14)]
        beyond = [(25, 44, z) for z in range(14, 40)]
        mine = known(places=STAIRS+cave+beyond)
        mine.tunnels = [dict(start=(25, 44, 18), direction="south", length=10, why="")]
        self.assertNotEqual((mine.tunnel(44, RULES) or {}).get("start"), (25, 44, 18))

    def test_goes_only_for_what_the_mine_still_offers(self):
        mine = known()
        self.assertTrue(mine.offers("coal", RULES, range(99)))  # He has not seen it all yet.
        mine.toured = True
        self.assertTrue(mine.offers("coal", RULES))
        self.assertFalse(mine.offers("coal", RULES, range(99)))
        mine.ores[20, 45, 1] = "coal_ore"
        self.assertTrue(mine.offers("coal", RULES, range(99)))
        self.assertFalse(mine.offers("raw_iron", RULES, range(99)))
        self.assertEqual(shortage({}, RULES, ["raw_copper", "coal"]), "coal")
        self.assertIsNone(shortage({}, RULES, []))

    def test_shortage(self):
        self.assertEqual(shortage({}, RULES), "raw_iron")
        self.assertEqual(shortage(dict(raw_iron=40, raw_copper=90), RULES), "coal")

    def test_low_only_below_what_is_wanted(self):
        self.assertLess(plenty("coal", dict(coal=20, charcoal=4), RULES), 1)
        self.assertGreaterEqual(plenty("coal", dict(coal=150), RULES), 1)

    def test_what_the_room_has_no_use_for_goes_home(self):
        held = dict(diamond=8, lapis_lazuli=189, brown_wool=1, coal=40, spruce_log=52, oak_planks=2, stick=4, torch=9, cobblestone=32, chest=1,
                    raw_iron=70, iron_ingot=5, stone_pickaxe=1, stone_shovel=1, redstone=0)
        self.assertEqual(treasures(held, DEFAULT), dict(diamond=8, lapis_lazuli=189, brown_wool=1))

    def test_naming_the_mine(self):
        requests = dict(DEFAULT.policy["requests"], name="Adam")
        for text in ("Adam, this is the mine", "adam this is my mine", "Adam, this is the mine now", "mark this place as the mine, Adam"):
            self.assertEqual(remark(text, requests), ("mark", MINE, None), text)
        self.assertIsNone(remark("Adam, go to the mine", requests))
        self.assertEqual(recall([dict(name=MINE, position=[1, 2, 3])], "the mine", (0, 0, 0), requests["items"])["position"], [1, 2, 3])


class SpawnerTest(unittest.TestCase):
    def test_a_lit_spawner_is_safe_until_it_is_dark_and_a_broken_one_is_forgotten(self):
        nest, here = (25, 39, 6), (25, 39, 0)
        mine = known(spawners=[nest])
        def look(spawners, lit, at=here):
            mine.take(dict(view(spawners=spawners), lit=[list(p) for p in lit], judge=24), at)
            return mine.quiet(here, RULES)
        self.assertFalse(look([nest], []))
        self.assertTrue(look([nest], [nest]))
        self.assertTrue(look([], [], at=(0, 64, 0)))  # From far away he cannot tell. What he knew stays.
        self.assertFalse(look([nest], []))
        self.assertTrue(look([], []))
        self.assertEqual((mine.spawners, mine.lit), (set(), set()))

    def test_the_light_is_kept_and_shared(self):
        with tempfile.TemporaryDirectory() as home:
            first = Mine(Path(home)/"m.json")
            first.begin((0, 64, 0))
            first.take(dict(view(spawners=[(20, 44, 5)]), lit=[[20, 44, 5]], judge=24), (20, 44, 0))
            first.save()
            self.assertEqual(Mine(Path(home)/"m.json").lit, {(20, 44, 5)})

    def test_goes_far_for_common_ore_only_beside_a_cave(self):
        cave = [(x, 44, z) for x in range(20, 32) for z in range(1, 12)]
        ores = [("iron_ore", (32, 45, 9), False)]
        self.assertEqual(known(places=STAIRS+cave, ores=ores).ore(STAIRS[0], RULES, goal=CAVERNS)[0], (32, 45, 9))
        self.assertIsNone(known(ores=[("iron_ore", (35, 30, 1), False)]).ore(STAIRS[0], RULES, goal=CAVERNS))


class StopTest(unittest.TestCase):
    def test_a_closed_tunnel_stays_closed_for_the_whole_trip(self):
        mine = known()
        mine.seal(STAIRS[18], "south")
        self.assertIsNone(mine.breach(STAIRS[5], RULES))
        mine.trips += 1
        mine.begin((0, 64, 0))
        tunnel, path = mine.breach(STAIRS[5], RULES)
        self.assertEqual((tunnel["start"], tunnel["direction"], path[-1]), (STAIRS[18], "south", STAIRS[18]))
        tunnel.update(length=3, why="opened")
        mine.seal(STAIRS[18], "south")  # Closed once more, it is the same tunnel.
        self.assertEqual((len(mine.tunnels), tunnel["length"], tunnel["why"]), (1, 0, "cave"))

    def test_no_way_to_ore_over_a_hole(self):
        ore, stand = [("iron_ore", (20, 46, 4), False)], (20, 44, 0)
        self.assertEqual(known(ores=ore).ore(stand, RULES)[2], [(20, 44, 1), (20, 44, 2), (20, 44, 3)])
        found = known(places=[*STAIRS, (20, 43, 2)], ores=ore).ore(stand, RULES)
        self.assertNotIn((20, 44, 2), found[2] if found else [])

    def test_the_main_way_down_is_opened_again_on_the_next_trip(self):
        with tempfile.TemporaryDirectory() as home:
            first, second = Mine(Path(home)/"m.json"), Mine(Path(home)/"m.json")
            first.begin((0, 64, 0))
            first.take(view(), (0, 64, 0))
            first.save()
            second.refresh()
            first.stop(STAIRS[18], STAIRS[19])
            first.save()
            self.assertIsNone(first.reopen(STAIRS[5], RULES))  # Not while what chased him is still behind it.
            self.assertEqual(first.spine()[-1], STAIRS[18])
            second.trips += 1
            second.save()  # The other agent learns of it.
            place, path = second.reopen(STAIRS[5], RULES)
            self.assertEqual((place, path[-1]), (STAIRS[19], STAIRS[18]))
            second.places.add(place)
            self.assertIsNone(second.reopen(STAIRS[5], RULES))
            second.save()
            again = Mine(Path(home)/"m.json")
            again.begin((0, 64, 0))
            self.assertEqual((again.stops, again.spine()), (set(), STAIRS))


class RoomTest(unittest.TestCase):
    def furnished(self):
        mine = known()
        self.assertTrue(mine.plot(RULES))
        mine.room.dug = True
        mine.room.placed = [(item, at) for item, _, at in mine.room.lots()["put"]]
        return mine

    def test_the_room_lies_beside_the_stairs_and_can_be_dug_in_one_go(self):
        mine = known()
        self.assertTrue(mine.plot(RULES))
        start, lots = mine.room.start, mine.room.lots()
        self.assertGreaterEqual(start[1], 24)
        self.assertIn(start, STAIRS)
        chain = [start, *lots["dig"]]
        self.assertTrue(all(abs(a[0]-b[0])+abs(a[2]-b[2]) == 1 and a[1] == b[1] for a, b in zip(chain, chain[1:])))
        self.assertFalse(set(lots["dig"]) & mine.places)
        floor = set(lots["dig"])-{at for _, _, at in lots["put"]}
        for _, stand, at in lots["put"]:
            self.assertIn(stand, floor)
            self.assertEqual(abs(stand[0]-at[0])+abs(stand[2]-at[2]), 1)
        chests = [at for item, _, at in lots["put"] if item == "chest"]
        self.assertEqual(sum(abs(a-b) for a, b in zip(*chests)), 1)
        self.assertTrue({lots["post"], lots["torch"]} <= floor)

    def test_stays_away_from_where_he_ran_from_a_monster(self):
        mine = known()
        self.assertTrue(mine.quiet((10, 54, 0), RULES))
        mine.wary.add((13, 54, 0))
        self.assertFalse(mine.quiet((10, 54, 0), RULES))
        self.assertTrue(mine.quiet((3, 61, 0), RULES))

    def test_a_bad_place_is_not_tried_twice_and_spawners_are_avoided(self):
        mine = known()
        mine.plot(RULES)
        first = mine.room.start, mine.room.direction
        mine.nooks.append(first)
        mine.plot(RULES)
        self.assertNotEqual((mine.room.start, mine.room.direction), first)
        self.assertFalse(known(spawners=[(n, 64-n, 0) for n in range(0, 40, 8)]).plot(RULES))

    def test_the_room_is_remembered(self):
        with tempfile.TemporaryDirectory() as home:
            mine = self.furnished()
            mine.path = Path(home)/"m.json"
            a, b = mine.room.spots("chest")
            mine.room.note(dict(blocks=[list(a), list(b)], items=dict(coal=5)))
            mine.save()
            again = Mine(mine.path)
            self.assertTrue(again.ready())
            self.assertEqual((again.held(), again.lacking(RULES["room"]["stations"])), (dict(coal=5), {}))
            again.room.lose(a)
            self.assertFalse(again.ready())
            self.assertEqual((again.held(), again.lacking(RULES["room"]["stations"])), ({}, dict(chest=1)))

    def test_tunnels_that_ended_at_gravel_get_another_try_once(self):
        with tempfile.TemporaryDirectory() as home:
            mine = self.furnished()
            mine.path = Path(home)/"m.json"
            mine.tunnels = [dict(start=STAIRS[9], direction="north", length=n, why=why) for n, why in enumerate(("falls", "floor", "strange", "water", "cave"))]
            mine.save()
            self.assertEqual([t["why"] for t in Mine(mine.path).tunnels], ["falls", "floor", "strange", "water", "cave"])
            mine.path.write_text(mine.path.read_text().replace('"version": 3', '"version": 1'))
            self.assertEqual([t["why"] for t in Mine(mine.path).tunnels], ["", "", "", "water", "cave"])

    def test_a_quarter_of_what_we_have_but_no_more_than_a_stack(self):
        self.assertEqual(supplies(GOODS, dict(oak_log=60, spruce_log=20, coal=600, charcoal=3), {}, {}, DEFAULT), dict(oak_log=20, coal=64))
        # What is there already counts.
        self.assertEqual(supplies(GOODS, dict(oak_log=60, coal=600), dict(oak_log=20, coal=60), {}, DEFAULT), dict(coal=4))

    def test_the_room_keeps_a_quarter_of_the_coal(self):
        self.assertEqual(allowance("coal", {}, dict(coal=19), dict(coal=42), DEFAULT), 15)
        self.assertEqual(allowance("coal", dict(coal=600), dict(coal=60), {}, DEFAULT), 64)
        self.assertEqual(allowance("coal", {}, {}, {}, DEFAULT), 0)

    def test_the_furnace_keeps_some_coal_for_torches(self):
        self.assertEqual(charge(dict(raw_copper=9, raw_iron=20, charcoal=1, coal=50), DEFAULT), ("raw_iron", 8, "charcoal"))
        self.assertEqual(charge(dict(raw_iron=20, coal=10), DEFAULT), ("raw_iron", 16, "coal"))
        self.assertIsNone(charge(dict(raw_iron=20, coal=8), DEFAULT))
        self.assertIsNone(charge(dict(coal=60), DEFAULT))

    def test_without_fuel_logs_become_charcoal_first(self):
        self.assertEqual(charge(dict(raw_copper=11, oak_log=47), DEFAULT), ("oak_log", 8, "oak_planks"))
        self.assertEqual(charge(dict(raw_copper=11, oak_log=47, charcoal=2), DEFAULT), ("oak_log", 16, "charcoal"))
        self.assertEqual(charge(dict(raw_copper=11, oak_log=30, charcoal=18), DEFAULT), ("raw_copper", 11, "charcoal"))
        self.assertIsNone(charge(dict(raw_copper=11, oak_log=9), DEFAULT))  # The last logs are for tools.
        self.assertEqual((lumps(8, "oak_planks", DEFAULT), lumps(16, "charcoal", DEFAULT)), (6, 2))

    def test_torches_from_charcoal_and_charcoal_from_logs(self):
        steps = production(dict(charcoal=2, stick=2), "torch", 8, {"crafting_table"}, DEFAULT)
        self.assertEqual([dict(s.inputs) for s in steps], [dict(charcoal=1, stick=1)]*2)
        steps = production(dict(coal=2, charcoal=2, stick=2), "torch", 4, {"crafting_table"}, DEFAULT)
        self.assertEqual(dict(steps[0].inputs), dict(coal=1, stick=1))
        steps = production(dict(spruce_log=9), "charcoal", 4, {"crafting_table", "furnace"}, DEFAULT)
        self.assertEqual({n for s in steps if s.product == "charcoal" for n, _ in s.inputs}, {"spruce_log", "spruce_planks"})

    def test_ingots_count_as_ore(self):
        self.assertEqual(shortage(worth(dict(iron_ingot=40), DEFAULT), RULES), "coal")


class TurnsTest(unittest.TestCase):
    def options(self, diary, carried=(), stored=()):
        return [i.kind for i in ideas(dict(carried), dict(stored) | dict(bread=9, stone_pickaxe=1), True, DEFAULT, diary, lambda *_: False, "raw_iron")]

    def test_work_takes_turns_and_short_jobs_come_first(self):
        diary, now = Diary(), datetime.now(timezone.utc)
        self.assertEqual(self.options(diary)[:2], ["farm", "mine"])
        diary.did("farm", now)
        self.assertEqual(self.options(diary)[0], "mine")
        diary.did("mine", now+timedelta(minutes=5))
        diary.did("stock", now+timedelta(minutes=6))
        self.assertEqual(self.options(diary)[0], "farm")
        self.assertEqual(self.options(diary, dict(granite=30))[0], "tidy")

    def test_food_does_not_wait_its_turn(self):
        diary = Diary()
        diary.did("farm")
        found = ideas({}, {}, True, DEFAULT, diary, lambda *_: False, "raw_iron")
        self.assertEqual(found[0].kind, "farm")

    def test_turns_are_kept_between_sessions(self):
        with tempfile.TemporaryDirectory() as home:
            Diary(Path(home)/"d.json").did("mine")
            self.assertIn("mine", Diary(Path(home)/"d.json").last)


if __name__ == "__main__":
    unittest.main()
