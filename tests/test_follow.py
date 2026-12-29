"""The journal grows for ever, and a session must not be silent while it reads it."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_agent_core import state
from minecraft_interface.live import LiveLink

ADAPTER = """
const fs = require('node:fs'), first = !fs.existsSync(process.argv[2]); fs.writeFileSync(process.argv[2],'x')
const send = e => process.stdout.write(JSON.stringify({v:1,...e})+'\\n')
let n = 0
require('node:readline').createInterface({input:process.stdin}).on('line',line => {
  const {action} = JSON.parse(line)
  if (!n++) send({event:'login'})
  send({event:'step',result:{did:action}})
  // The first one gives up on the planner after a moment, as the real one does after ten seconds.
  if (first) setTimeout(() => { send({event:'end',result:{failure:'planner-timeout'}}); process.exit(0) },50)
})
"""


class JournalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "log.jsonl"

    def follow(self):
        read = []
        found = state.follow(self.path, "all", list, lambda known, lines: [(known.append(line), read.append(line)) for line in lines])
        return [line.strip() for line in found], len(read)

    def test_only_what_is_new_is_read(self):
        self.path.write_text("one\ntwo\n")
        self.assertEqual(self.follow(), (["one", "two"], 2))
        self.assertEqual(self.follow(), (["one", "two"], 0))
        with self.path.open("a") as log:
            log.write("three\nhal")
        self.assertEqual(self.follow(), (["one", "two", "three"], 1))  # The last one is not finished yet.
        with self.path.open("a") as log:
            log.write("f\n")
        self.assertEqual(self.follow(), (["one", "two", "three", "half"], 1))

    def test_another_log_is_read_from_the_start(self):
        for text in ("one\ntwo\n", "new\n", "other\nthings\nhere\n"):
            self.path.write_text(text)
            self.assertEqual(self.follow(), (text.split(), len(text.split())))

    def test_after_an_error_it_starts_again(self):
        self.path.write_text("one\n")

        def broken(known, lines):
            raise ValueError(next(iter(lines)))
        with self.assertRaises(ValueError):
            state.follow(self.path, "all", list, broken)
        self.assertEqual(self.follow(), (["one"], 1))

    def test_he_signs_in_again_when_he_thought_for_too_long(self):
        bridge = self.path.with_name("bridge.cjs")
        bridge.write_text(ADAPTER)

        async def session(pause, working):
            self.path.unlink(missing_ok=True)
            link = LiveLink(bridge, self.path, "owner", True, "bye")
            link.working = working
            await link.exchange(dict(action="survey"))
            pause and await pause()
            events = await link.exchange(dict(action="say"))
            link.process.kill()
            await link.process.wait()
            return events[-1]["result"]

        async def blocked():
            import time
            time.sleep(.3)  # As when he works something out: nothing else runs meanwhile.
        for pause in (blocked, lambda: asyncio.sleep(.3)):
            for working in (True, False):
                self.assertEqual(asyncio.run(session(pause, working)), dict(did="say"))


if __name__ == "__main__":
    unittest.main()
