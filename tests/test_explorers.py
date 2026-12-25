import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from minecraft_agent_core.atlas import Atlas
from minecraft_agent_core.explorers import Explorers
from minecraft_knowledge.vanilla import DEFAULT

RULES, NAMES = DEFAULT.policy["expedition"], DEFAULT.policy["council"]["explorers"]
HOME = (0, 64, 0)


def nothing(cell):
    return False


class ExplorersTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "explorers" / "world.json"

    def team(self, home=HOME, **options):
        team = Explorers(NAMES, dict(RULES, **options), self.path)
        team.begin("wool", home, True)
        return team

    def test_every_direction_is_searched_nearby_before_anyone_goes_further(self):
        team, trips = self.team(), []
        while trip := team.next("wool", HOME, nothing):
            trips.append(trip[1])
            team.finished("wool", trip[0])
        self.assertEqual(len(trips), 48)
        self.assertEqual([size for size, _, _ in trips], sorted(size for size, _, _ in trips))
        self.assertEqual({d for _, d, _ in trips[:8]}, set(NAMES))

    def test_the_least_known_direction_goes_first(self):
        direction, *_ = self.team().next("wool", HOME, lambda cell: cell[0] >= 0)
        self.assertEqual(direction, "west")

    def test_seen_ground_is_skipped_and_all_seen_ends_the_search(self):
        near = lambda cell: max(map(abs, cell)) <= 64
        self.assertEqual(self.team().next("wool", HOME, near)[1][0], 100)
        self.assertIsNone(self.team().next("wool", HOME, lambda cell: True))

    def test_a_started_triangle_is_finished_first_even_after_a_restart(self):
        team = self.team()
        direction, trip, points, _ = team.next("wool", HOME, nothing)
        team.reached("wool", direction, 1)
        # What he has passed counts as seen by now, and he stands far away.
        self.assertEqual(self.team().next("wool", (90, 64, 90), lambda cell: True), (direction, trip, points, 1))
        team.reached("wool", direction, len(points))
        self.assertNotEqual(self.team().next("wool", HOME, nothing)[1], trip)

    def test_each_search_has_its_own_progress(self):
        team = self.team()
        team.finished("wool", team.next("wool", HOME, nothing)[0])
        team.begin("iron", HOME, True)
        self.assertEqual(team.searches["iron"]["legs"]["north"], (0, 0))

    def test_moving_home_or_another_pattern_starts_over(self):
        for change in (dict(home=(500, 64, 0)), dict(hop=16)):
            team = self.team()
            for direction in NAMES:
                team.finished("wool", direction)
            self.assertEqual(self.team().searches["wool"]["legs"]["north"], (1, 0))
            self.assertEqual(self.team(**change).searches["wool"]["legs"]["north"], (0, 0))
            self.path.unlink()

    def test_a_search_without_a_home_is_not_kept(self):
        team = Explorers(NAMES, RULES, self.path)
        self.assertEqual(team.begin("wool", HOME, False), HOME)
        self.assertEqual(team.begin("wool", (9, 64, 9), False), HOME)  # It goes on from where it began.
        team.save()
        self.assertEqual(json.loads(self.path.read_text())["searches"], {})

    def test_a_damaged_file_is_ignored(self):
        self.path.parent.mkdir()
        for text in ("", "{", "[]", "{}", '{"searches": {"wool": {}}}', '{"searches": []}'):
            self.path.write_text(text)
            self.assertEqual(Explorers(NAMES, RULES, self.path).searches, {})


class ExploredTests(unittest.TestCase):
    def test_age_and_distance_decide_what_needs_another_look(self):
        now = datetime.now(timezone.utc)
        for ring in (0, 1):
            atlas = Atlas()
            atlas.take(dict(chunks=[dict(chunk=[0, 0], ring=ring, step=1, heights=[64]*256, kinds="."*255+"?", blocks={})]),
                       now=now-timedelta(minutes=90))
            self.assertTrue(atlas.explored((3, 3)))
            self.assertFalse(atlas.explored((3, 3), 60, now=now))
            self.assertTrue(atlas.explored((3, 3), 120, now=now))
            self.assertEqual(atlas.explored((3, 3), close=True), ring == 0)
            self.assertFalse(atlas.explored((15, 15)) or atlas.explored((40, 3)))


if __name__ == "__main__":
    unittest.main()
