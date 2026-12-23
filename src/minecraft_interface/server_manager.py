"""On-demand startup for the explicitly installed user service only."""
import argparse
import asyncio
import fcntl
from pathlib import Path
import socket

def unit(config):
    return f"ai-agents-{config.experiment}-{config.player}.service"


def preflight(folder, config):
    expected = {"server-ip": config["host"], "server-port": str(config["port"]), "level-name": config["world"],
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
    world = folder / config["world"]
    if world.is_symlink() or not (world / "level.dat").is_file():
        raise ValueError("Expected existing configured world")
    with (world / "session.lock").open("r+b") as lock:
        fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind((config["host"], config["port"]))


async def systemctl(config, *args):
    process = await asyncio.create_subprocess_exec(
        "/usr/bin/systemctl", "--user", *args, unit(config),
        stdout=asyncio.subprocess.PIPE)
    try:
        output, _ = await process.communicate()
    except asyncio.CancelledError:
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise
    if process.returncode:
        raise RuntimeError(f"Service command failed. Check journalctl --user -u {unit(config)} -n 30")
    return output.decode().strip()


def installed(config):
    return (Path.home() / ".config/systemd/user" / unit(config)).is_file()


async def ensure_ready(config, query, cache):
    host, port = config["host"], config["port"]
    try:
        return await query(host, port)
    except ConnectionRefusedError:
        if not getattr(config, "managed", False) or not installed(config):
            raise
        if (Path(cache) / "joined").exists():
            raise RuntimeError("Server stopped during session. Start a fresh session to reconnect.")

    print("Requesting the configured server service. Waiting for Minecraft...", flush=True)
    try:
        async with asyncio.timeout(120):
            # systemd coalesces concurrent starts of the same unit.
            await systemctl(config, "start")
            while True:
                state = await systemctl(config, "show", "--property=ActiveState", "--value")
                if state != "active":
                    raise RuntimeError(f"Server service is {state}. Check journalctl --user -u {unit(config)}")
                try:
                    return await query(host, port)
                except (ConnectionRefusedError, ConnectionResetError, EOFError, TimeoutError):
                    await asyncio.sleep(1)
    except TimeoutError as exc:
        raise RuntimeError("Server did not become ready within 120 seconds. No sign-in attempted.") from exc


if __name__ == "__main__":
    from .configuration import arguments, from_args
    parser = argparse.ArgumentParser(description=__doc__)
    arguments(parser)
    config = from_args(parser.parse_args())
    if not config.managed:
        parser.exit(1, "Server startup not authorized.\n")
    preflight(config.folder, config)
