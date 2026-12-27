import json
import tempfile
import unittest
from pathlib import Path

from minecraft_agent_core.observations import history
from minecraft_agent_core.routes import grid_route
from minecraft_agent_core.world_map import rebuild
from test_plan import BEACH

SECOND = {"center": [22, 63, -6], "rows": [
    "+++........", "++++.......", "++++....p..", "#+++...p...", "#++........",
    "++..p.p..p.", "++..p.....~", "+p.......~~", ".........~~", ".........~~", "........~~~"]}
CONFIG = dict(host="mint", port=25566, version="1.21.1", username="joe", world="test")


def row(sample=None, position=None, stamp="first", **scope):
    position = position or sample["center"]
    identity = dict(CONFIG, dimension="overworld", position=position)
    identity.update(scope)
    return json.dumps(dict(action="survey" if sample else "inspect", passed=True,
                           timestamp=stamp, survey=sample, observation={"scope": identity}))


class WorldMapTests(unittest.TestCase):
    def test_round_trip(self):
        logs = [row(BEACH), row(SECOND, stamp="second"), row(position=[18.50, 63, -1.43])]
        level, start, _, scans = rebuild(logs, CONFIG, "overworld")
        self.assertEqual(start, (18, 63, -2))
        self.assertEqual(scans, 2)
        self.assertEqual(len(level.terrain), 193)
        self.assertEqual(level.changes, 0)
        self.assertEqual(level.observed[18, -2], "second")
        self.assertEqual(level.observed[13, 0], "first")
        self.assertEqual(len(grid_route(level.terrain, (18, -2), (22, -10))), 13)

    def test_scoping(self):
        logs = [row(BEACH), "broken", row(SECOND, dimension="nether"), row(SECOND, world="other"),
                row(dict(SECOND, center=[22, 64, -6])), row(position=[18, 63, -2])]
        level, *_ = rebuild(logs, CONFIG, "overworld")
        self.assertEqual(len(level.terrain), 121)
        with self.assertRaises(ValueError):
            grid_route(level.terrain, (18, -2), (22, -10))

    def test_unknown_and_changed(self):
        rows = BEACH["rows"].copy()
        rows[5] = "++....?~..."
        level, *_ = rebuild([row(BEACH), row(dict(BEACH, rows=rows))], CONFIG, "overworld")
        self.assertEqual(level.changes, 1)
        for target in [(19, -2), (20, -2)]:
            with self.assertRaises(ValueError):
                grid_route(level.terrain, (18, -2), target)

    def test_same_block_different_stance(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log"
            path.write_text(row(position=[18.32, 63, -1.47]))
            current = json.loads(row(position=[18.50, 63, -1.43]))["observation"]
            self.assertEqual(history(path, current), (True, None))
            current["scope"]["position"][2] = -0.99
            self.assertEqual(history(path, current), (False, None))

    def test_cross_survey_route(self):
        level, *_ = rebuild([row(BEACH), row(SECOND)], CONFIG, "overworld")
        path = grid_route(level.terrain, (13, 0), (22, -10))
        self.assertEqual(len(path), 20)
        self.assertTrue(all(level.terrain[cell] == "." for cell in path))

    def test_death_invalidates_position_and_stock_until_fresh_read(self):
        from minecraft_agent_core.inventory import latest
        start = json.loads(row(BEACH))
        start["inventory"] = [{"name": "red_sand", "count": 1}]
        logs = [json.dumps(start), json.dumps(dict(start, passed=False, failure="death"))]
        for read in (latest, rebuild):
            with self.assertRaises(ValueError):
                read(logs, CONFIG, "overworld")
        logs.append(json.dumps(dict(start, inventory=[], action="inspect")))
        self.assertEqual(latest(logs, CONFIG, "overworld")[1], {})
        self.assertEqual(rebuild(logs, CONFIG, "overworld")[1], tuple(BEACH["center"]))
