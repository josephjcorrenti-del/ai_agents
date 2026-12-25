import os
import tempfile
import unittest
from unittest.mock import patch

from minecraft_interface import sites
from minecraft_interface.live import Errand
from minecraft_knowledge.vanilla import DEFAULT

WORLD = dict(host="h", port=1, version="1.21.1", world="one")


class HomeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.dict(os.environ, HOME=folder.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_home_is_unset_until_assigned_and_belongs_to_one_world(self):
        self.assertIsNone(sites.home(WORLD))
        sites.settle(WORLD, (1, 64, 2))
        self.assertEqual(sites.home(WORLD)["position"], [1, 64, 2])
        self.assertIsNone(sites.home(dict(WORLD, world="two")))

    def test_moving_home_keeps_the_old_site(self):
        first = sites.settle(WORLD, (1, 64, 2))
        second = sites.settle(WORLD, (50, 70, 2))
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(sites.home(WORLD)["id"], second["id"])
        self.assertEqual(sites.settle(WORLD, (1, 64, 2))["id"], first["id"])
        self.assertEqual(sites.path().stat().st_mode & 0o077, 0)

    def test_an_errand_counts_only_what_was_gathered_for_it(self):
        body = dict(inventory=[dict(name="oak_log", count=2)])
        errand = Errand("$log", 2, body, DEFAULT)
        body["inventory"] = [dict(name="oak_log", count=3), dict(name="spruce_log", count=1), dict(name="dirt", count=9)]
        self.assertEqual((errand.gained(body), errand.missing(body)), ({"oak_log": 1, "spruce_log": 1}, 0))


if __name__ == "__main__":
    unittest.main()
