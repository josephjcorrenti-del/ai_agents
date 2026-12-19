from collections import Counter
from importlib.metadata import version
from pathlib import Path
import re
import unittest

import ai_agent_core
from scripts.host_check import java_major


class PhaseZero(unittest.TestCase):
    def test_distribution(self):
        self.assertTrue(ai_agent_core.__file__)
        self.assertTrue(version("ai-agent-core"))

    def test_java_versions(self):
        for major in (21, 25):
            with self.subTest(major=major):
                self.assertEqual(java_major(f'openjdk version "{major}.0.1"'), major)

    def test_unknown_java_output(self):
        self.assertIsNone(java_major("unavailable"))

    def test_original_review_ids_accounted_for_once(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        patterns = {
            "decisions.md": r"^\| (\d{3}) \|",
            "discussed.md": r"^- (\d{3}) →",
            "todo-list.md": r"^- \[[ xX]\] (\d{3}) ",
        }
        ids = []
        for name, pattern in patterns.items():
            text = (docs / name).read_text(encoding="utf-8")
            ids.extend(map(int, re.findall(pattern, text, re.MULTILINE)))
        self.assertEqual(Counter(i for i in ids if i <= 120), Counter(range(1, 121)))
