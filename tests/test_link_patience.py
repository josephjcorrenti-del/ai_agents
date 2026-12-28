import re
import unittest
from pathlib import Path

from minecraft_interface.live import LiveLink


class PatienceTests(unittest.TestCase):
    def test_the_adapter_gives_up_first(self):
        """The session ended while four pieces of mutton were still cooking, because it only waited 40 seconds."""
        link = LiveLink("bridge", "cache", "owner", True, "bye")
        link.process = object()
        bridge = (Path(__file__).parents[1] / "adapters/mineflayer/bridge.cjs").read_text()
        limits = [int(ms)/1000 for ms in re.findall(r"arm\((\d+), ?'(?:action|excavation|planner|world)-timeout'", bridge)]
        self.assertGreater(len(limits), 8)
        start = 30  # Before an action begins, it may wait for the world this long.
        for longest in (max(limits), 8*12+40):
            self.assertGreater(link.patience(dict(action="smelt")), start+longest)
