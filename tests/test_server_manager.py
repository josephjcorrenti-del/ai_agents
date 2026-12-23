import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from minecraft_interface import server_manager as server, player


class MintStartup(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from minecraft_interface.configuration import Configuration
        self.config = Configuration(json.loads((player.ROOT / "tests/fixtures/player.json").read_text()))
        self.config._binding = dict(self.config)
        self.config._managed = True
        self.config.experiment = "example"
        self.config.player = "example"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.controller = AsyncMock(side_effect=["", "active", "active"])
        for mock in (patch.object(server, "systemctl", self.controller),
                     patch.object(server, "installed", return_value=True),
                     patch.object(server.asyncio, "sleep", new_callable=AsyncMock)):
            mock.start()
            self.addCleanup(mock.stop)

    async def test_running_server(self):
        result = await server.ensure_ready(self.config, AsyncMock(return_value="online"), self.folder)
        self.assertEqual(result, "online")
        self.controller.assert_not_awaited()

    async def test_waits_for_readiness(self):
        query = AsyncMock(side_effect=[ConnectionRefusedError, ConnectionRefusedError, "online"])
        self.assertEqual(await server.ensure_ready(self.config, query, self.folder), "online")
        self.assertEqual(query.await_count, 3)
        self.assertEqual([c.args[1] for c in self.controller.await_args_list], ["start","show","show"])

    async def test_no_other_servers(self):
        for key in ("world", "host", "username", "port", "version"):
            with self.assertRaises(ConnectionRefusedError):
                await server.ensure_ready(dict(self.config, **{key:"different"}),
                                          AsyncMock(side_effect=ConnectionRefusedError), self.folder)
        self.controller.assert_not_awaited()

    async def test_not_installed(self):
        with patch.object(server, "installed", return_value=False):
            with self.assertRaises(ConnectionRefusedError):
                await server.ensure_ready(self.config, AsyncMock(side_effect=ConnectionRefusedError), self.folder)
        self.controller.assert_not_awaited()

    async def test_stopped_in_session(self):
        (self.folder / "joined").touch()
        with self.assertRaisesRegex(RuntimeError, "fresh session"):
            await server.ensure_ready(self.config, AsyncMock(side_effect=ConnectionRefusedError), self.folder)
        self.controller.assert_not_awaited()

    async def test_timeout_does_not_start(self):
        with self.assertRaises(TimeoutError):
            await server.ensure_ready(self.config, AsyncMock(side_effect=TimeoutError), self.folder)
        self.controller.assert_not_awaited()

    async def test_failed_service(self):
        self.controller.side_effect = ["", "failed"]
        with self.assertRaisesRegex(RuntimeError, "failed"):
            await server.ensure_ready(self.config, AsyncMock(side_effect=ConnectionRefusedError), self.folder)

    async def test_ready_never_logs_in(self):
        with patch.object(player, "query") as query, patch.object(player, "exchange") as exchange:
            query.return_value.version = self.config["version"]
            query.return_value.protocol = 767
            self.assertEqual(await player.execute(self.config,"ready","auto",self.folder), 0)
            query.return_value.protocol = 779
            with self.assertRaisesRegex(ValueError, "mismatch"):
                await player.execute(self.config,"inspect","auto",self.folder)
            exchange.assert_not_awaited()

    def test_preflight(self):
        world = self.folder / self.config["world"]
        world.mkdir()
        for name in ("level.dat", "session.lock"):
            (world / name).touch()
        props = self.folder / "server.properties"
        base = ("level-name=example_world\nserver-ip=127.0.0.1\nserver-port=25566\n"
                "online-mode=true\nwhite-list=true\nenable-status=true\n")
        props.write_text(base)
        with patch.object(server.socket, "socket") as sock:
            server.preflight(self.folder, self.config)
            sock.return_value.__enter__.return_value.bind.assert_called_once_with((self.config["host"], self.config["port"]))
        for invalid in (base.replace("true","false"), base.replace("25566","25565"),
                        base.replace("example_world","world"), base+"server-port=25565\n"):
            props.write_text(invalid)
            with self.assertRaises(ValueError):
                server.preflight(self.folder, self.config)
