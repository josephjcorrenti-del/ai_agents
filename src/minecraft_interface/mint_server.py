"""On-demand startup for the explicitly installed Mint user service only."""
import argparse
import asyncio
import fcntl
from pathlib import Path
import socket

UNIT = "ai-agents-mint.service"
HOST = "192.0.2.10"
PORT = 25566
WORLD = "experiment_002"
VERSION = "1.21.1"


def preflight(folder):
    expected = {"server-ip": HOST, "server-port": str(PORT), "level-name": WORLD,
                "online-mode": "true", "white-list": "true", "enable-status": "true"}
    properties = {}
    for line in (folder / "server.properties").read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and key in expected:
            if key in properties:
                raise ValueError(f"Duplicate {key}")
            properties[key] = value
    for key, value in expected.items():
        if properties.get(key) != value:
            raise ValueError(f"Check {key} in server.properties")
    world = folder / WORLD
    if world.is_symlink() or not (world / "level.dat").is_file():
        raise ValueError("Expected existing experiment_002 world")
    with (world / "session.lock").open("r+b") as lock:
        fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind((HOST, PORT))


async def systemctl(*args):
    process = await asyncio.create_subprocess_exec(
        "/usr/bin/systemctl", "--user", *args, UNIT,
        stdout=asyncio.subprocess.PIPE)
    try:
        output, _ = await process.communicate()
    except asyncio.CancelledError:
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise
    if process.returncode:
        raise RuntimeError(f"Service command failed. Check journalctl --user -u {UNIT} -n 30")
    return output.decode().strip()


def installed():
    return (Path.home() / ".config/systemd/user" / UNIT).is_file()


async def ensure_ready(config, query, cache):
    host, port = config["host"], config["port"]
    try:
        return await query(host, port)
    except ConnectionRefusedError:
        identity = host, port, config["version"], config["world"], config["username"]
        if identity != (HOST, PORT, VERSION, WORLD, "example_player") or not installed():
            raise
        if (Path(cache) / "joined").exists():
            raise RuntimeError("Server stopped during session. Start a fresh session to reconnect.")

    print("Requesting the Mint 1.21.1 service. Waiting for Minecraft...", flush=True)
    try:
        async with asyncio.timeout(120):
            # systemd coalesces concurrent starts of the same unit.
            await systemctl("start")
            while True:
                state = await systemctl("show", "--property=ActiveState", "--value")
                if state != "active":
                    raise RuntimeError(f"Mint service is {state}. Check journalctl --user -u {UNIT}")
                try:
                    return await query(host, port)
                except (ConnectionRefusedError, ConnectionResetError, EOFError, TimeoutError):
                    await asyncio.sleep(1)
    except TimeoutError as exc:
        raise RuntimeError("Mint did not become ready within 120 seconds. No sign-in attempted.") from exc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true", required=True)
    parser.parse_args()
    try:
        preflight(Path.home() / "minecraft/servers/vanilla-1.21.1")
    except (ValueError, OSError) as error:
        parser.exit(1, f"Mint preflight failed: {error}\n")
