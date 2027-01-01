import unittest

from ai_agent_core.timing import walk_through
from minecraft_knowledge.resolver import resolve

CALM = dict(ordered=False, short=False, waiting=False, health=20, daylight=None)


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.policy = resolve().policy
        self.rules = self.policy["timing"]

    def minutes(self, kind, interest=.5, **facts):
        return walk_through(kind, CALM | facts, self.rules, dict.fromkeys(self.policy["interests"], interest))[0]

    def test_an_order_is_done_to_the_end_and_nothing_else_is_asked(self):
        for kind in self.rules["work"]:
            minutes, answers = walk_through(kind, CALM | dict(ordered=True), self.rules, self.policy["interests"])
            self.assertIsNone(minutes)
            self.assertEqual(answers, [("Did the owner order this?", True)])

    def test_interest_makes_the_time_longer_or_shorter(self):
        usual = self.rules["work"]["mine"]["minutes"]
        self.assertEqual([self.minutes("mine", n) for n in (.25, .5, .75)], [usual/2, usual, usual*1.5])
        self.assertIsNone(self.minutes("mine", .9))  # Devoted to it, he goes on until it is done.

    def test_the_other_answers_count_as_well(self):
        usual = self.minutes("farm")
        self.assertGreater(self.minutes("farm", short=True), usual)
        self.assertLess(self.minutes("farm", waiting=True), usual)
        self.assertLess(self.minutes("farm", health=8), usual)
        self.assertEqual(self.minutes("farm", daylight=3), 3)
        self.assertEqual(self.minutes("farm", daylight=.1), self.rules["least"])

    def test_what_is_only_of_use_when_finished_gets_finished(self):
        self.assertIsNone(self.minutes("make", .1))

    def test_every_question_is_known_and_every_agent_has_an_opinion(self):
        for work in self.rules["work"].values():
            self.assertLessEqual(set(work["ask"]), set(self.rules["questions"]))
        adam, eve = (resolve(agent=name).policy["interests"] for name in ("adam", "eve"))
        self.assertGreater(adam["farming"], eve["farming"])
        self.assertGreater(adam["mining"], eve["mining"])
        self.assertGreater(eve["exploring"], adam["exploring"])


if __name__ == "__main__":
    unittest.main()
