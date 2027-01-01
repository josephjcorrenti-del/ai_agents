import re
import unittest
from pathlib import Path

from minecraft_knowledge.vanilla import POLICY

SOURCE = (Path(__file__).parents[1] / "src/minecraft_interface/live.py").read_text()


class ReasonsTest(unittest.TestCase):
    def test_every_reason_has_words_and_all_words_are_used(self):
        used = set()
        for call in re.findall(r"\b(?:because|blocked)\(([^\n]*)", SOURCE):
            used |= {word for word in re.findall(r'"([a-z_]+)"', call) if word in POLICY["requests"]["reasons"]}
            if call.startswith('"'):
                self.assertIn(re.match(r'"([a-z_]*)"', call)[1], POLICY["requests"]["reasons"])
        self.assertEqual(set(POLICY["requests"]["reasons"])-used, set())

    def test_no_reason_is_written_in_the_code(self):
        self.assertEqual(re.findall(r'(?:TaskBlocked|Hopeless)\(f?"[^\n]*|leave\("[^\n]*|\.(?:why|trouble) = f?"[^"]* [^\n]*', SOURCE), [])


if __name__ == "__main__":
    unittest.main()
