import asyncio
import unittest

from minecraft_interface.status import handshake, parse_status, query, varint


class StatusTests(unittest.IsolatedAsyncioTestCase):
    def test_handshake(self):
        expected = bytes.fromhex("0b 00 ff ff ff ff 0f 01 78 63 dd 01")
        self.assertEqual(handshake("x", 25565), expected)

    def test_port_range(self):
        with self.assertRaises(ValueError):
            handshake("localhost", 65536)

    def test_lengths(self):
        self.assertEqual(varint(128), b"\x80\x01")
        self.assertEqual(varint(32767), b"\xff\xff\x01")

    def test_hidden_counts(self):
        result = parse_status(b'{"version":{"name":"demo","protocol":1}}', 3)
        self.assertIsNone(result.online)

    def test_invalid_status(self):
        for payload in (b"{}", b"null", b"oops"):
            with self.assertRaises(ValueError):
                parse_status(payload, 0)

    async def test_loopback(self):
        received = []
        payload = (b'{"version":{"name":"test","protocol":123},'
                   b'"players":{"online":0,"max":20},"extra":"' + b"x"*100 + b'"}')

        async def respond(reader, writer):
            try:
                length = (await reader.readexactly(1))[0]
                received.append(await reader.readexactly(length + 2))
                body = b"\x00" + varint(len(payload)) + payload
                writer.write(varint(len(body)) + body)
                await writer.drain()
                writer.write(await reader.readexactly(10))
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        async with await asyncio.start_server(respond, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            result = await query("127.0.0.1", port)
        self.assertTrue(received[0].endswith(b"\x01\x01\x00"))
        self.assertEqual((result.version, result.protocol), ("test", 123))
        self.assertEqual((result.online, result.maximum), (0, 20))
        self.assertGreaterEqual(result.latency_ms, 0)
