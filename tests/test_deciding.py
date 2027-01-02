import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from ai_agent_core.deciding import promise, weigh
from minecraft_agent_core.initiative import Idea
from minecraft_agent_core.motives import motives, ranked, rest_for
from minecraft_knowledge.resolver import resolve

NOW = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
ADAM, EVE = resolve(agent="adam"), resolve(agent="eve")
FULL = {ore: most for ore, most in ADAM.policy["mine"]["wants"].items()}


def diary(results=None, misses=None, last=None, tried=None):
    return SimpleNamespace(tried=tried or {}, results=results or {}, misses=misses or {}, last=last or {})


def first(ideas, who=ADAM, ores=(), wealth=FULL, food=32, notes=None, fed=True, **facts):
    hurry, others = ranked(ideas, ores, who, notes or diary(last=dict.fromkeys(("mine", "farm", "explore", "press"), NOW)), wealth, food, fed, now=NOW, **facts)
    return [*hurry, *(w.option for w in others)][0]


class DecidingTests(unittest.TestCase):
    def test_the_best_sum_wins_and_a_tie_goes_to_the_first(self):
        found = weigh(["a", "b", "c"], lambda o: dict(good=dict(a=.5, b=.5, c=.9)[o], bad=dict(a=0, b=0, c=1)[o]), dict(good=2, bad=-1))
        self.assertEqual([w.option for w in found], ["a", "b", "c"])
        self.assertEqual(found[0].reason(), "good")
        self.assertEqual(weigh([], dict, {}), [])

    def test_what_brought_something_promises_more(self):
        self.assertEqual(promise(()), .5)
        self.assertLess(promise([0, 0, 0]), promise([0, 5, 0]))
        self.assertLess(promise((), misses=3), promise(()))
        self.assertLess(promise([0, 0, 0]), promise([0, 0, 0], age=6, fade=3))  # Bad luck is not held against it forever.

    def test_character_decides_when_nothing_is_needed(self):
        ideas = [Idea("farm"), Idea("mine", "coal")]
        self.assertEqual(first(ideas).kind, "mine")
        self.assertEqual(first([Idea("farm"), Idea("explore")], EVE).kind, "explore")

    def test_need_goes_before_liking(self):
        self.assertEqual(first([Idea("mine", "coal"), Idea("farm")], food=2).kind, "farm")

    def test_what_cannot_wait_stays_in_front(self):
        self.assertEqual(first([Idea("tidy"), Idea("mine", "coal")]).kind, "tidy")
        self.assertEqual(first([Idea("farm"), Idea("mine", "coal")], wealth={}, fed=False).kind, "farm")

    def test_in_the_mine_he_goes_for_what_is_there_and_not_only_for_what_is_missing(self):
        ores, little = ["coal", "diamond"], FULL | dict(diamond=0, coal=FULL["coal"]//2)
        mine, last = [Idea("mine", "diamond")], dict(mine=NOW)
        self.assertEqual(first(mine, ores=ores, wealth=little).goal, "diamond")
        luck = {"mine diamond": [0, 0, 0, 0], "mine coal": [9, 12, 20, 8]}
        self.assertEqual(first(mine, ores=ores, wealth=little, notes=diary(luck, last=last)).goal, "coal")

    def test_what_can_be_had_at_home_goes_before_a_search_far_away(self):
        notes = diary()
        self.assertEqual(first([Idea("stock", "coal", 8, 0), Idea("make", "charcoal", 8, 0)], notes=notes).kind, "make")

    def test_with_full_stores_he_goes_for_what_we_have_least_of(self):
        full, ores = FULL | dict(coal=FULL["coal"]*8, diamond=FULL["diamond"]*2), ["coal", "diamond"]
        luck = {"mine diamond": [5, 0, 3, 0], "mine coal": [25, 12, 20, 8]}
        self.assertEqual(first([Idea("mine", "coal")], ores=ores, wealth=full, notes=diary(luck, last=dict(mine=NOW))).goal, "diamond")

    def test_danger_and_dusk_speak_against_it(self):
        def risk(kind, **facts):
            return motives(Idea(kind), ADAM, diary(), FULL, 32, now=NOW, **facts)["risk"]
        self.assertGreater(risk("explore", health=10), risk("explore"))
        self.assertEqual(risk("explore", daylight=1), 1)
        self.assertEqual(risk("press", daylight=1), 0)

    def test_after_a_long_time_everything_gets_its_turn(self):
        notes = diary(last=dict(mine=NOW, press=NOW-timedelta(hours=5)))
        self.assertEqual(first([Idea("mine", "coal"), Idea("press", "wheat")], notes=notes).kind, "press")

    def test_who_likes_it_is_back_at_it_sooner(self):
        self.assertLess(rest_for("mine", 20, ADAM.policy), 20)
        self.assertGreater(rest_for("farm", 20, EVE.policy), 20)
        self.assertEqual(rest_for("farm", 20, ADAM.policy), 20)
        self.assertEqual(rest_for("mine", 20, ADAM.policy | dict(deciding=dict(mode="turns"))), 20)


if __name__ == "__main__":
    unittest.main()
