import unittest
from unittest.mock import AsyncMock

from minecraft_agent_core.supplies import check_table, table_readiness


class TableCheck(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.rows = ["." * 11] * 11
        self.rows[5] = ".......#..."
        self.scan = dict(survey=dict(center=[18, 63, -2], rows=self.rows),
                         logs=[dict(name="oak_log", position=[20, 63, -2])])

    def test_inventory_first(self):
        for item, count, expected in (("crafting_table", 1, "Already held"),
                                      ("oak_planks", 4, "Craft one table"),
                                      ("oak_log", 1, "Convert")):
            self.assertIn(expected, table_readiness({item: count}, self.scan))

    def test_approach(self):
        self.assertIn("via (19, -2)", table_readiness({}, self.scan))
        self.rows[5] = "......~#~.."
        self.rows[4] = self.rows[6] = ".......~..."
        self.assertIn("no level approach", table_readiness({}, self.scan))

    def test_unsupported(self):
        self.scan["logs"][0]["name"] = "unknown_log"
        self.assertIn("no supported log", table_readiness({}, self.scan))

    def test_bad_observations(self):
        for point in (None, [20, 64, -2], [21, 63, -2], [100, 63, -2]):
            self.scan["logs"][0]["position"] = point
            with self.assertRaises(ValueError):
                table_readiness({}, self.scan)
        with self.assertRaises(ValueError):
            table_readiness({}, {})

    async def test_only_one_read(self):
        async def read(config, action, direction, cache, captured):
            self.assertEqual(action, "resources")
            captured.extend([{}, dict(dimension="overworld", state=dict(inventory=[])),
                             dict(result=dict(self.scan, logs=[]))])
            return 0
        execute = AsyncMock(side_effect=read)
        self.assertEqual(await check_table({"version": "1.21.1"}, None, execute), 0)
        execute.assert_awaited_once()

    async def test_failed_scan_stops(self):
        execute = AsyncMock(return_value=1)
        self.assertEqual(await check_table({}, None, execute), 1)
        execute.assert_awaited_once()
