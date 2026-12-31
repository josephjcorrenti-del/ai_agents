import json
import unittest
from pathlib import Path

from minecraft_knowledge.resolver import check

KNOWLEDGE = Path(__file__).resolve().parents[1] / "knowledge"


class PersonalityTests(unittest.TestCase):
    def test_all_five_follow_the_schema(self):
        schema = json.loads((KNOWLEDGE / "schemas" / "personality.schema.json").read_text())
        found = {p.stem: json.loads(p.read_text()) for p in (KNOWLEDGE / "personalities").glob("*.json")}
        self.assertEqual(set(found), {"sj", "sp", "nt", "nf", "neutral"})
        for name, personality in found.items():
            check(personality, schema)
        with self.assertRaises(Exception):
            check({**found["sj"], "may": ["mine"]}, schema)  # It never says what somebody is allowed to do.
            self.assertEqual(personality["personality"].lower(), name)

    def test_the_neutral_one_leans_nowhere(self):
        neutral = json.loads((KNOWLEDGE / "personalities" / "neutral.json").read_text())
        self.assertEqual({*neutral["traits"].values(), *neutral["interests"].values()}, {.5})


if __name__ == "__main__":
    unittest.main()
