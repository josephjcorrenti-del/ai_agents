"""Query one Java Edition server using Server List Ping, without logging in."""
import argparse
import asyncio
import json
import secrets
import struct
from dataclasses import dataclass
from time import perf_counter


@dataclass(frozen=True)
class Status:
    version: str
    protocol: int
    online: int | None
    maximum: int | None
    latency_ms: float
    names: tuple = ()  # Who is online, as far as the server tells.


def varint(value: int) -> bytes:
    if not 0 <= value <= 0x7fffffff:
        raise ValueError("Invalid length")
    data = bytearray()
    while value >= 128:
        data.append((value & 127) | 128)
        value >>= 7
    data.append(value)
    return bytes(data)


async def read_length(reader):
    value = 0
    for shift in (0, 7, 14):
        byte = (await reader.readexactly(1))[0]
        value |= (byte & 127) << shift
        if byte < 128:
            return value
    raise ValueError("Invalid packet length")


def handshake(host, port):
    address = host.encode("utf-8")
    if not address or len(address) > 255 or not 1 <= port <= 65535:
        raise ValueError("Invalid server address or port")
    # Packet 0, protocol -1 for discovery, host, unsigned port, status state 1.
    body = b"\x00\xff\xff\xff\xff\x0f" + varint(len(address)) + address
    body += struct.pack(">HB", port, 1)
    return varint(len(body)) + body


def parse_status(payload, latency):
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Expected a status object")
    version = data.get("version")
    players = data.get("players", {})
    if not isinstance(version, dict) or not isinstance(players, dict):
        raise ValueError("Invalid version or players object")
    if not isinstance(version.get("name"), str) or type(version.get("protocol")) is not int:
        raise ValueError("Missing server version or protocol")
    for key in ("online", "max"):
        if key in players and (type(players[key]) is not int or players[key] < 0):
            raise ValueError("Invalid player count")
    sample = players.get("sample") or []
    names = tuple(p["name"] for p in sample if isinstance(p, dict) and isinstance(p.get("name"), str)) if isinstance(sample, list) else ()
    return Status(version["name"], version["protocol"], players.get("online"),
                  players.get("max"), latency, names)


async def query(host, port=25565, timeout=5):
    request = handshake(host, port) + b"\x01\x00"
    async with asyncio.timeout(timeout):
        reader, writer = await asyncio.open_connection(host, port)
        try:
            writer.write(request)
            await writer.drain()
            size = await read_length(reader)
            if await reader.readexactly(1) != b"\x00":
                raise ValueError("Expected status response")
            length = await read_length(reader)
            if length > 131068 or size != 1 + len(varint(length)) + length:
                raise ValueError("Invalid status response length")
            payload = await reader.readexactly(length)
            ping = b"\x09\x01" + secrets.token_bytes(8)
            start = perf_counter()
            writer.write(ping)
            await writer.drain()
            if await reader.readexactly(len(ping)) != ping:
                raise ValueError("Unexpected pong")
            return parse_status(payload, (perf_counter() - start) * 1000)
        finally:
            writer.close()
            await writer.wait_closed()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    from .configuration import arguments, from_args
    arguments(parser)
    args = parser.parse_args()
    try:
        config = from_args(args)
        result = asyncio.run(query(config["host"], config["port"]))
    except TimeoutError:
        parser.exit(1, "Server status timed out.\n")
    except (OSError, EOFError, ValueError) as exc:
        parser.exit(1, f"Status query failed: {exc}\n")
    print(f"Minecraft {result.version!r} | protocol {result.protocol}")
    print(f"Players {result.online}/{result.maximum}" if result.online is not None
          and result.maximum is not None else "Player counts unavailable")
    print(f"Ping round trip {result.latency_ms:.2f} ms")


if __name__ == "__main__":
    main()
