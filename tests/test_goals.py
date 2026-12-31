import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai_agent_core.goals import Goals
from minecraft_agent_core.hermione import losses, to_replace
from minecraft_knowledge.resolver import resolve

SCOPE = dict(host="h", port=1, version="1.21.1", world="w", dimension="overworld")
NOW = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)


def row(minutes, action="survey", **more):
    return json.dumps(dict(timestamp=(NOW+timedelta(minutes=minutes)).isoformat(), action=action, passed=not more.get("failure"), observation=dict(scope=SCOPE), **more))


class GoalTests(unittest.TestCase):
    def test_a_goal_outlasts_the_session(self):
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / "goals.json"
            goals = Goals(path)
            self.assertTrue(goals.turn(2))
            goals.take("discover", dict(land=3, kinds=["sheep"]))
            self.assertEqual(goals.worked(False), 1)
            goals.chore()
            again = Goals(path)
            self.assertEqual(again.now, goals.now)
            self.assertFalse(again.turn(2))
            again.chore()
            self.assertTrue(again.turn(2))
            again.done(60)
            self.assertEqual(Goals(path).open(["armor", "discover"]), ["armor"])
            self.assertEqual([r["kind"] for r in Goals(path).reached], ["discover"])

    def test_only_goes_without_progress_in_a_row_count(self):
        goals = Goals()
        goals.take("armor")
        self.assertEqual([goals.worked(p) for p in (False, False, True, False)], [1, 2, 0, 1])

    def test_a_spoilt_file_is_no_goal(self):
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / "goals.json"
            for text in ("", "{}", "[]", '{"now": {"kind": "armor"}, "due": {}}', '{"now": null, "due": {"armor": "soon"}}'):
                path.write_text(text)
                self.assertIsNone(Goals(path).now)
                self.assertEqual(Goals(path).due, {})

    def test_asked_to_choose_he_leaves_nothing_out(self):
        goals = Goals()
        goals.take("armor")
        goals.drop(1440)
        self.assertEqual(goals.open(["armor"]), [])
        goals.wake()
        self.assertEqual(goals.open(["armor"]), ["armor"])

    def test_each_has_a_taste_of_their_own(self):
        self.assertEqual([resolve("1.21.1", agent=name).policy["goals"]["order"][0] for name in ("adam", "eve")], ["armor", "discover"])


class LostChestTests(unittest.TestCase):
    def missing(self, *rows, now=0, days=7):
        return to_replace(losses(rows, SCOPE), (0, 64, 0), 16, days, NOW+timedelta(minutes=now))

    def test_lost_chests_are_counted_until_there_are_others(self):
        seen = row(-60, containers=[[1, 64, 0], [2, 64, 0], [3, 64, 0], [90, 64, 0]])
        gone = [row(-30+n, "look", failure="chest-changed", plan=dict(position=[x, 64, 0])) for n, x in enumerate((1, 2, 90))]
        self.assertEqual(self.missing(seen), 0)
        self.assertEqual(self.missing(seen, *gone), 2)
        self.assertEqual(self.missing(seen, *gone, row(-10, containers=[[3, 64, 0], [5, 64, 0]])), 1)
        self.assertEqual(self.missing(seen, *gone, row(-10, containers=[[5, 64, 0], [6, 64, 0], [7, 64, 0]])), 0)

    def test_chests_moved_elsewhere_do_not_count(self):
        seen = row(-60, containers=[[1, 64, 0], [2, 64, 0]])
        gone, away = row(-30, "look", failure="chest-changed", plan=dict(position=[1, 64, 0])), row(-20, "unplace", removed=[[2, 64, 0]])
        self.assertEqual(self.missing(seen, away), 0)
        self.assertEqual(self.missing(seen, gone, away, row(-10, containers=[[4, 64, 0]])), 1)

    def test_empty_chests_that_were_tidied_away_are_not_missed(self):
        seen = row(-900, containers=[[x, 64, 0] for x in range(1, 6)])
        gone, away = row(-800, "look", failure="chest-changed", plan=dict(position=[1, 64, 0])), row(-700, "unplace", removed=[[2, 64, 0], [3, 64, 0], [4, 64, 0]])
        self.assertEqual(self.missing(seen, gone, away), 1)
        self.assertEqual(self.missing(seen, gone, away, row(-10, containers=[[9, 64, 0]])), 0)

    def test_an_old_loss_is_let_go(self):
        seen, gone = row(-60, containers=[[1, 64, 0]]), row(-30, "look", failure="chest-changed", plan=dict(position=[1, 64, 0]))
        self.assertEqual(self.missing(seen, gone, now=60*24*8), 0)


class GearTests(unittest.TestCase):
    def test_every_weapon_he_wants_is_one_he_keeps_and_fights_with(self):
        from minecraft_agent_core.danger import weapon
        from minecraft_agent_core.initiative import surplus
        for agent in (None, "eve"):
            knowledge = resolve("1.21.1", agent=agent) if agent else resolve("1.21.1")
            for name in (n for n in knowledge.policy["goals"]["gear"] if n.endswith("_sword")):
                self.assertNotIn(name, surplus({name: 1, "iron_sword": 1}, knowledge))
                self.assertEqual(weapon({name: 1, "iron_sword": 1, "iron_axe": 1}, knowledge.mechanics["weapons"]), name)


if __name__ == "__main__":
    unittest.main()
