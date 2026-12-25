import asyncio
import contextlib
import io
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from minecraft_interface import player
from minecraft_interface.configuration import Configuration
from minecraft_knowledge.vanilla import DEFAULT


class JournalTests(unittest.TestCase):
    def test_only_a_live_session_skips_reading_the_journal(self):
        config = Configuration(host="127.0.0.1", port=25565, version=DEFAULT.version, world="w", username="fixture", auth_ui="terminal")
        state = dict(position=[.5, 64, .5], health=20, hunger=20, inventory=[])
        events = [dict(event="login"), dict(event="ready", dimension="overworld", state=state, routes={}),
                  dict(event="end", result=dict(inspected=True), peak_rss_kib=1, elapsed_ms=1)]

        async def ready(*_):
            return SimpleNamespace(version=DEFAULT.version, protocol=DEFAULT.protocol, latency_ms=0)

        async def exchange(_):
            return events

        for mode, reads in (("--live", 0), ("--work", 1)):
            link = SimpleNamespace(mode=mode, process=None, exchange=exchange)
            with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, HOME=home), \
                    patch.object(player, "ensure_ready", ready), \
                    patch.object(player, "history", return_value=(False, None)) as history, \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(asyncio.run(player.execute(config, "inspect", "auto", home, link=link)), 0)
                self.assertEqual(history.call_count, reads)


if __name__ == "__main__":
    unittest.main()
