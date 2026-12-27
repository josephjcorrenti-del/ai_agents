import json
import tempfile
import unittest
from pathlib import Path

from minecraft_agent_core.routes import directions, route
from minecraft_interface.plan import latest_survey

BEACH = {"center": [18, 63, -2], "rows": [
    "###+#++....", "###+++..p.p", "##++++..p..", "+++++p.....",
    "+#+#.......", "++.........", "...........", "...p.......",
    ".p.........", "...........", "....p.....~"]}


class Planning(unittest.TestCase):
    def test_live_survey(self):
        self.assertEqual(directions(route(BEACH, (23, -2))), "east 5")
        self.assertEqual(route(BEACH, (18, -2)), [(18, -2)])
        for goal in [(23, 3), (14, -2), (24, -2)]:
            with self.assertRaises(ValueError):
                route(BEACH, goal)

    def test_detour_and_isolation(self):
        self.assertEqual(route(BEACH, (18, -4))[-1], (18, -4))  # A harmless plant may be crossed.
        for symbol in "+-v#~!?":
            rows = ["." * 11] * 11
            rows[5] = "......" + symbol + "...."
            points = route(dict(BEACH, rows=rows), (20, -2))
            self.assertEqual(len(points), 5)
            self.assertNotIn((19, -2), points)
            rows[4] = rows[6] = "#" * 11
            with self.assertRaisesRegex(ValueError, "No level route"):
                route(dict(BEACH, rows=rows), (20, -2))

    def test_latest_matching_success(self):
        config = dict(host="mint", port=25566, world="test", username="joe", version="1.21.1")
        scope = dict(config, dimension="overworld", position=[18.32, 63, -1.47])
        record = dict(action="survey", passed=True, observation=dict(scope=scope), survey=BEACH)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sessions.jsonl"
            records = [dict(record, timestamp=t) for t in ("first", "last")]
            records.append(dict(record, timestamp="failed", passed=False))
            for key in config.keys() | {"dimension"}:
                other = dict(scope, **{key: "other"})
                records.append(dict(record, timestamp="other", observation=dict(scope=other)))
            path.write_text("\n".join(map(json.dumps, records)) + "\nbroken\n")
            self.assertEqual(latest_survey(path, config, "overworld"), ("last", BEACH))
            with self.assertRaises(ValueError):
                latest_survey(path, config, "nether")

    def test_optional_elevation(self):
        self.assertEqual(route(BEACH, (14, -2), elevation=True),
                         [(18,-2), (17,-2), (16,-2), (15,-2), (14,-2)])
        rows = ["#" * 11] * 11
        rows[5] = "#####.+-###"
        with self.assertRaises(ValueError):
            route(dict(BEACH, rows=rows), (20, -2), elevation=True)
