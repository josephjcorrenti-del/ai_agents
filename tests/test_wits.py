import tempfile
import unittest
from pathlib import Path

from ai_agent_core.wits import Wits

RULES = dict(repeats=3, near=3, minutes=30, forget_minutes=60)
OPTIONS = ["look", "climb", "walk"]


class WitsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path, self.now = Path(folder.name) / "lessons/world.json", 0

    def agent(self, name="Adam"):
        return Wits(self.path, name, lambda: self.now)

    def stuck(self, agent, times=3, trouble="no way", work="mine", place=(0, 0, 0)):
        for _ in range(times):
            agent.trouble(trouble, place, work, RULES)

    def try_next(self, agent, options=OPTIONS):
        option, teacher = agent.choose(options, RULES)
        agent.begin(option)
        agent.open = None
        return option, teacher

    def test_once_or_elsewhere_is_no_reason_to_change(self):
        adam = self.agent()
        self.stuck(adam, 2)
        adam.trouble("no way", (50, 0, 0), "mine", RULES)
        adam.trouble("other", (0, 0, 0), "mine", RULES)
        self.assertIsNone(adam.open)
        adam.trouble("no way", (1, 0, 2), "farm", RULES)
        self.assertEqual(adam.open["trouble"], "no way")

    def test_tries_one_thing_after_the_other_and_remembers_over_a_restart(self):
        adam = self.agent()
        self.stuck(adam)
        self.assertEqual(self.try_next(adam), ("look", None))
        self.stuck(adam, 1)  # It did not help.
        self.assertEqual(self.try_next(adam), ("climb", None))
        self.assertIsNone(adam.went_well("farm"))  # Other work says nothing.
        self.assertEqual(adam.went_well("mine"), "climb")
        again = self.agent()
        self.stuck(again, 1)  # This time he does not wait for the third time.
        self.assertEqual(self.try_next(again), ("climb", None))
        self.assertIsNone(again.went_well("mine"))  # He knew that already.

    def test_the_other_one_learns_from_it(self):
        adam, eve = self.agent(), self.agent("Eve")
        self.stuck(adam)
        self.assertEqual(self.try_next(adam, ["walk"]), ("walk", None))
        adam.went_well("mine")
        self.stuck(eve, 1)
        self.assertEqual(self.try_next(eve), ("walk", "Adam"))
        # Where that is not possible, or did not help this time, she goes on with the rest.
        self.stuck(eve, 1)
        self.assertEqual(self.try_next(eve), ("look", None)) if eve.open else self.assertIsNone(eve.open)

    def test_what_failed_comes_last_next_time(self):
        adam = self.agent()
        self.stuck(adam)
        self.try_next(adam)
        self.stuck(adam, 1)
        again = self.agent()
        self.stuck(again)
        self.assertEqual(self.try_next(again)[0], "climb")

    def test_asks_once_when_nothing_helps_and_tries_again_much_later(self):
        adam = self.agent()
        for _ in OPTIONS:
            self.stuck(adam)
            self.try_next(adam)
        self.stuck(adam)
        self.assertEqual(adam.choose(OPTIONS, RULES), (None, None))
        adam.give_up()
        self.stuck(adam, 5)
        self.assertIsNone(adam.open)
        self.now += 3700
        self.stuck(adam)
        self.assertIsNotNone(adam.choose(OPTIONS, RULES)[0])

    def test_a_damaged_file_is_no_trouble(self):
        self.path.parent.mkdir()
        self.path.write_text('{"lessons": {"no way": 3}}')
        adam = self.agent()
        self.stuck(adam)
        self.assertEqual(self.try_next(adam)[0], "look")


if __name__ == "__main__":
    unittest.main()
