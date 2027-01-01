import asyncio
import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace

from minecraft_interface.host import GIVE_UP, host
from minecraft_knowledge.resolver import resolve

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/install_agent_service.py"
spec = importlib.util.spec_from_file_location("install_agent_service", SCRIPT)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class Config(dict):
    """An agent's settings, as far as the host needs them."""
    comeback, returning = None, False


class HostTests(unittest.TestCase):
    def stay(self, sessions, server=lambda now: True, rules=None, online=lambda now: ()):
        """Run with stays of (seconds, how it ended) on a clock of our own. Return the exit code, how often he signed in and what was told."""
        now, left, told, config = [0], list(sessions), [], Config(username="Eve_A_Agent")
        config.comeback, self.times, self.healed = rules, [], []

        async def session():
            self.times.append(now[0])
            self.healed.append(config.returning)
            config.returning = False
            seconds, config.ended = left.pop(0)
            now[0] += seconds
            if config.ended == "crash":
                raise OSError("no route")

        async def sleep(seconds):
            now[0] += seconds

        async def up():
            return server(now[0])

        async def who():
            return online(now[0])
        code = asyncio.run(host(config, session, up, who=who, sleep=sleep, clock=lambda: now[0], tell=lambda *text, **_: told.append(" ".join(map(str, text)))))
        return code, len(sessions)-len(left), told

    def test_he_comes_back_after_a_lost_connection_but_not_after_fleeing(self):
        self.assertEqual(self.stay([(500, "lost"), (500, "crash"), (500, "left"), (1, "lost")])[:2], (0, 3))

    def test_he_waits_while_the_server_is_down_and_says_so_once(self):
        code, stays, told = self.stay([(500, "kicked"), (500, "left")], lambda now: not 400 < now < 2000)
        self.assertEqual((code, stays, told.count("Waiting for the server.")), (0, 2, 1))

    def test_he_stays_out_when_somebody_else_uses_the_account(self):
        self.assertEqual(self.stay([(500, "kicked"), (500, "left")])[:2], (0, 1))

    def test_he_comes_back_to_heal_some_time_after_he_fled(self):
        rules = dict(resolve().policy["comeback"], minutes=10, tries=2, calm_minutes=30)
        code, stays, told = self.stay([(500, "left"), (20, "left"), (20, "left"), (1, "lost")], rules=rules)
        self.assertEqual((code, stays, self.times), (0, 3, [0, 1100, 1720]))  # Not a third time in a row.
        self.assertEqual(self.healed, [False, True, True])
        # A long, quiet stay in between, and the count begins again.
        self.assertEqual(self.stay([(500, "left"), (20, "left"), (2000, "left"), (20, "left"), (20, "left")], rules=rules)[1], 5)

    def test_he_waits_for_the_server_and_leaves_the_account_to_whoever_uses_it(self):
        rules = resolve().policy["comeback"]
        self.assertEqual(self.stay([(500, "left"), (1, "kicked")], rules=rules, online=lambda now: ("joe", "eve_a_agent"))[:2], (0, 1))
        self.stay([(500, "left"), (20, "kicked")], rules=rules, online=lambda now: None if now < 5000 else ("joe",))
        self.assertGreaterEqual(self.times[1], 5000)

    def test_he_gives_up_when_signing_in_keeps_failing(self):
        self.assertEqual(self.stay([(1, "lost")]*20)[:2], (1, GIVE_UP))

    def test_the_service_neither_restarts_by_itself_nor_takes_odd_paths(self):
        config = SimpleNamespace(directory="/a/config", experiment="e", player="eve")
        text = installer.content(config, "/a/python", "/n/bin/node")
        self.assertIn("Restart=no", text)
        self.assertIn('minecraft_interface.player serve "--config-dir" "/a/config"', text)
        self.assertIn('"PATH=/n/bin:', text)
        with self.assertRaises(ValueError):
            installer.content(SimpleNamespace(directory="/a%b", experiment="e", player="eve"), "/a/python", "/n/node")


if __name__ == "__main__":
    unittest.main()
