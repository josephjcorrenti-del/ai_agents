import multiprocessing
import tempfile
import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from ai_agent_core import state
from minecraft_agent_core.atlas import Atlas
from minecraft_agent_core.bases import Home, owned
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
    answer.put(state.Claims(Path(home)).take("mine"))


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
