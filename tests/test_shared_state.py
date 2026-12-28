import multiprocessing
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from ai_agent_core import state
from minecraft_agent_core.atlas import Atlas
from minecraft_agent_core.bases import Home, MiningRoom, owned
from minecraft_agent_core.initiative import ideas
from minecraft_agent_core.mine import Mine
from minecraft_interface import sites
from minecraft_knowledge.resolver import resolve
from ai_agent_core.diary import Diary

WORLD = dict(host="h", port=1, version="1.21.1", world="w")


def add_marks(home, name):
    with patch.object(sites, "private", lambda: Path(home)):
        for n in range(25):
            sites.change(WORLD, "marks", lambda marks: [*marks, dict(name=f"{name}{n}")])
            state.append(Path(home) / "log", name * 9000)


def claim(home, answer):
    claims = state.Claims(Path(home))
    answer.put(claims.take("mine"))
    claims.free("mine")


def dig_along(home, x):
    mine = Mine(Path(home) / "mine.json")
    for n in range(25):
        mine.places.add((x, 0, n))
        mine.trips += 1
        mine.save()


class SharedFileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def test_two_sessions_lose_nothing(self):
        both = [multiprocessing.Process(target=add_marks, args=(self.home, name)) for name in "ab"]
        [p.start() for p in both]
        [p.join() for p in both]
        with patch.object(sites, "private", lambda: self.home):
            self.assertEqual(len(sites.kept(WORLD, "marks")), 50)
        self.assertEqual({(len(line), len(set(line))) for line in (self.home / "log").read_text().splitlines()}, {(9000, 1)})
        self.assertFalse(list(self.home.glob("*.tmp")))

    def test_a_claim_is_for_one(self):
        ours, answer = state.Claims(self.home), multiprocessing.Queue()
        for free in (False, True):
            if free:
                ours.free("mine")
            else:
                self.assertTrue(ours.take("mine") and ours.take("mine") and not ours.taken("mine"))
            other = multiprocessing.Process(target=claim, args=(self.home, answer))
            other.start()
            self.assertEqual(answer.get(timeout=20), free)
            other.join()

    def test_the_map_keeps_what_either_has_seen(self):
        def part(kind, sight):
            return dict(chunks=[dict(chunk=[0, 0], step=1, heights=[64]*256, kinds=kind*256, blocks={})], sights=[dict(name=sight, at=[1, 60, 1])])

        first, second, now = Atlas(self.home), Atlas(self.home), datetime.now(timezone.utc)
        first.take(part(".", "coal_ore"), now=now)
        second.take(part("p", "iron_ore"), now=now+timedelta(seconds=5))
        second.flush()
        first.flush()
        for atlas in (first, Atlas(self.home)):
            self.assertEqual(atlas.at((1, 1))[1], "p")  # The later view.
            self.assertTrue(atlas.find({"coal_ore"}, (0, 60, 0), 9) and atlas.find({"iron_ore"}, (0, 60, 0), 9))
        # What one finds gone does not come back from the record of the other.
        second.forget([1, 60, 1], {"iron_ore"})
        second.flush()
        self.assertFalse(Atlas(self.home).find({"iron_ore"}, (0, 60, 0), 9))
        self.assertTrue(Atlas(self.home).find({"coal_ore"}, (0, 60, 0), 9))

    def test_the_mine_is_read_again_when_another_worked_in_it(self):
        ours, theirs = Mine(self.home / "mine.json"), Mine(self.home / "mine.json")
        theirs.begin((0, 64, 0), 3)
        theirs.trips = 4
        theirs.save()
        ours.refresh()
        self.assertEqual(ours.trips, 4)

    def two_miners(self):
        first = Mine(self.home / "mine.json")
        first.begin((0, 64, 0))
        first.places, first.ores = {(0, 64, 0), (1, 63, 0)}, {(5, 5, 5): "coal_ore", (6, 6, 6): "diamond_ore"}
        first.refused[6, 6, 6] = "hard"
        first.tunnels = [dict(start=(1, 63, 0), direction="south", length=1, why="")]
        first.save()
        return first, Mine(self.home / "mine.json")

    def test_two_at_work_in_the_mine_lose_nothing(self):
        ours, theirs = self.two_miners()
        ours.places.add((2, 62, 0))
        ours.tunnels[0]["length"] = 7
        ours.trips += 1
        del ours.ores[5, 5, 5]
        theirs.places.add((3, 61, 0))
        theirs.places.discard((1, 63, 0))
        theirs.tunnels.append(dict(start=(3, 61, 0), direction="north", length=2, why="water"))
        theirs.trips += 1
        theirs.room = MiningRoom("mining room", (3, 61, 0), "north")
        room = theirs.room.record()
        for mine in (ours, theirs, ours):
            mine.save()
        for mine in (ours, theirs, Mine(self.home / "mine.json")):
            self.assertEqual(mine.places, {(0, 64, 0), (2, 62, 0), (3, 61, 0)})
            self.assertEqual([t["length"] for t in mine.tunnels], [7, 2])
            self.assertEqual((mine.trips, set(mine.ores)), (2, {(6, 6, 6)}))
            self.assertEqual(mine.room.record(), room)

    def test_each_knows_what_is_too_hard_for_the_own_pickaxe(self):
        iron, stone = self.two_miners()
        del iron.refused[6, 6, 6]
        iron.save()
        stone.places.add((9, 9, 9))
        stone.save()
        self.assertTrue(stone.too_hard())
        iron.save()
        self.assertFalse(iron.too_hard())

    def test_two_processes_dig_in_one_mine(self):
        self.two_miners()
        both = [multiprocessing.Process(target=dig_along, args=(self.home, x)) for x in (50, 60)]
        [p.start() for p in both]
        [p.join() for p in both]
        mine = Mine(self.home / "mine.json")
        self.assertEqual((mine.trips, len(mine.places)), (50, 52))

    def test_miners_keep_apart(self):
        first, second, third = (state.Claims(self.home) for _ in range(3))
        crew = ["mine-1", "mine-2"]
        self.assertEqual([any(c.take(p) for p in crew) for c in (first, second, third)], [True, True, False])
        first.take("mine-height-44")
        first.take("mine-goal-coal")
        self.assertEqual((second.others("mine-height-"), second.others("mine-goal-")), ({"44"}, {"coal"}))
        self.assertEqual(first.others("mine-height-"), set())
        first.free("mine-height-44")
        self.assertEqual(second.others("mine-height-"), set())
        for claims in (first, second):
            for what in list(claims.held):
                claims.free(what)


class EveTests(unittest.TestCase):
    def test_she_has_files_explorers_and_work_of_her_own(self):
        adam, eve = (resolve("1.21.1", agent=name).policy for name in ("adam", "eve"))
        self.assertEqual((adam["council"]["files"], eve["council"]["files"]), ("", "-eve"))
        self.assertTrue(adam["council"]["leads"] and not eve["council"]["leads"])
        self.assertFalse(set(adam["council"]["explorers"].values()) & set(eve["council"]["explorers"].values()))
        for name in eve["council"]["explorers"].values():
            self.assertTrue(resolve("1.21.1", agent=name).policy["requests"]["name"])

    def test_she_explores_and_he_does_not_by_himself(self):
        kinds = {name: [i.kind for i in ideas({"oak_sapling": 2}, {}, True, resolve("1.21.1", agent=name), Diary(), lambda *_: False)] for name in ("adam", "eve")}
        self.assertIn("explore", kinds["eve"])
        self.assertNotIn("trees", kinds["eve"])
        self.assertNotIn("explore", kinds["adam"])

    def test_what_is_owned_counts_every_base(self):
        class Post:
            def held(self):
                return Counter(coal=5)
        self.assertEqual(owned([Post(), Post()], {"coal": 1})["coal"], 11)
