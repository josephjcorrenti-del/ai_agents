import unittest
from datetime import datetime, timedelta, timezone

from minecraft_agent_core.smelting import done, inside, loads, products
from minecraft_knowledge.vanilla import DEFAULT


class SmeltingTests(unittest.TestCase):
    def test_the_most_useful_metal_comes_first(self):
        stock = dict(raw_copper=682, raw_iron=82, raw_gold=7, coal=400)
        self.assertEqual(loads(stock, DEFAULT, 4), [("raw_iron", 64, "coal"), ("raw_iron", 18, "coal"), ("raw_gold", 7, "coal"), ("raw_copper", 64, "coal")])
        self.assertEqual(loads(stock, DEFAULT, 2, only="raw_copper"), [("raw_copper", 64, "coal")]*2)
        self.assertEqual(loads(stock, DEFAULT, 0), [])

    def test_a_handful_waits_for_more_unless_it_is_ordered(self):
        self.assertEqual(loads(dict(raw_gold=7, coal=400), DEFAULT, 4, least=8), [])
        self.assertEqual(loads(dict(raw_gold=7, coal=400), DEFAULT, 4), [("raw_gold", 7, "coal")])

    def test_some_coal_stays_for_torches(self):
        reserve = DEFAULT.policy["smelting"]["reserve"]
        self.assertEqual(loads(dict(raw_copper=200, coal=reserve), DEFAULT, 4), [])
        self.assertEqual(loads(dict(raw_copper=200, coal=reserve+3), DEFAULT, 4), [("raw_copper", 24, "coal")])
        self.assertEqual(loads(dict(raw_copper=200, coal=2, charcoal=reserve+1), DEFAULT, 4), [("raw_copper", 24, "charcoal")])

    def test_never_more_fuel_than_there_is(self):
        for coal in range(60, 100):
            for charcoal in range(0, 40, 3):
                found = loads(dict(raw_copper=500, raw_iron=70, coal=coal, charcoal=charcoal), DEFAULT, 8)
                used = {fuel: sum(-(-n//8) for _, n, f in found if f == fuel) for fuel in ("coal", "charcoal")}
                self.assertLessEqual(used["coal"], coal)
                self.assertLessEqual(used["charcoal"], charcoal)
                self.assertLessEqual(sum(used.values()), max(0, coal+charcoal-DEFAULT.policy["smelting"]["reserve"]))

    def test_when_a_furnace_is_done(self):
        now = datetime.now(timezone.utc)
        entry = dict(position=[0, 64, 0], item="raw_iron", count=6, at=now.isoformat())
        self.assertFalse(done(entry, 10, now+timedelta(seconds=59)))
        self.assertTrue(done(entry, 10, now+timedelta(seconds=60)))
        self.assertEqual(inside([entry, dict(entry, item=None, count=64), dict(entry, count=4)]), dict(raw_iron=10))
        self.assertEqual(products(DEFAULT)["raw_copper"], "copper_ingot")


if __name__ == "__main__":
    unittest.main()
