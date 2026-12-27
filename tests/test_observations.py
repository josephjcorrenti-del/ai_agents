import json
import tempfile
import unittest
from pathlib import Path

from minecraft_agent_core.observations import compare, observation


class RouteHistory(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "sessions.jsonl"
        self.config = dict(host="mint", port=25566, version="1.21.1", world="one",
                           username="Adam", token="omit")
        self.ready = dict(event="ready", dimension="overworld", state={"position": [1, 2, 3]},
                          routes={"east": "clear"})
        self.scan = observation(self.config, [self.ready])

    def test_repeat_and_change(self):
        self.assertIsNone(compare(self.path, self.scan))
        self.assertNotIn("omit", json.dumps(self.scan))
        self.path.write_text(json.dumps({"observation": self.scan}) + "\n{}\ninvalid\n")
        self.assertEqual(compare(self.path, self.scan), [])
        self.ready["routes"]["east"] = {"trial": ["dead_bush"]}
        self.assertEqual(compare(self.path, self.scan), ["east"])

    def test_scope(self):
        self.path.write_text(json.dumps({"observation": self.scan}))
        for key in self.scan["scope"]:
            scope = dict(self.scan["scope"], **{key: None})
            self.assertIsNone(compare(self.path, dict(self.scan, scope=scope)), key)
        self.assertIsNone(observation(self.config, []))
        self.ready.pop("dimension")
        self.assertIsNone(observation(self.config, [self.ready]))
