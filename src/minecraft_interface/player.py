"""Mint player probe. One bounded action per connection, optional temporary sign-in reuse."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import select
import sys
import tempfile

from .observations import compare, observation
from .status import query
from .survey import display, valid_survey

ROOT = Path(__file__).resolve().parents[2]
BRIDGE = ROOT / "adapters/mineflayer/bridge.cjs"
DIRECTIONS = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}


def validate(config):
    if set(config) != {"host", "port", "username", "version", "auth_ui", "world"}:
        raise ValueError("Check config keys. No credentials belong in this file.")
    if config["version"] != "1.21.1" or config["auth_ui"] not in ("auto", "gui", "terminal"):
        raise ValueError("Expected 1.21.1 and auto, gui or terminal.")
    if type(config["port"]) is not int or not 1 <= config["port"] <= 65535:
        raise ValueError("Invalid port")
    if not all(isinstance(config[k], str) and config[k].strip() for k in ("host", "username", "world")):
        raise ValueError("Missing host, username or world")


def verify(request, events):
    if not events or events[-1]["event"] != "end":
        raise ValueError("No session result")
    result = events[-1]["result"]
    if "failure" in result:
        return False
    if [e["event"] for e in events] != ["login", "ready", "end"]:
        raise ValueError("Incomplete session")
    if request["action"] == "survey":
        return bool(events[1].get("dimension")) and valid_survey(
            result.get("survey"), events[1]["state"]["position"])
    if request["action"] == "inspect":
        return result.get("inspected") is True
    direction = result["movement"]["direction"]
    if request["direction"] not in ("auto", direction):
        return False
    dx, dz = DIRECTIONS[direction]
    x, y, z = events[1]["state"]["position"]
    target = (x + dx * request["blocks"], y, z + dz * request["blocks"])
    return math.dist(result["state"]["position"], target) <= 0.25


async def exchange(request, cache, bridge=BRIDGE):
    env = {k: v for k, v in os.environ.items()
           if k not in {"DEBUG", "NODE_DEBUG", "NODE_OPTIONS"}}
    process = await asyncio.create_subprocess_exec(
        "node", str(bridge), str(cache), env=env,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL)
    events = []
    try:
        async with asyncio.timeout(410):
            process.stdin.write(json.dumps(request).encode())
            await process.stdin.drain()
            process.stdin.close()
            async for line in process.stdout:
                event = json.loads(line)
                if event["v"] != 1 or event["event"] not in ("login", "ready", "end"):
                    raise ValueError("Unknown adapter event")
                events.append(event)
                print(json.dumps(event), flush=True)
            if await process.wait():
                raise RuntimeError("Adapter exited unexpectedly. Check npm ci and the server console.")
    finally:
        if process.returncode is None:
            try:
                process.terminate()
                await asyncio.wait_for(process.wait(), 6)
            except TimeoutError:
                process.kill()
                await process.wait()
            except ProcessLookupError:
                pass
    return events


def run(args):
    config = json.loads(args.config.read_text())
    if args.ui:
        config["auth_ui"] = args.ui
    validate(config)
    with tempfile.TemporaryDirectory(prefix="adam-", dir="/dev/shm") as cache:
        if args.action != "session":
            return asyncio.run(execute(config, args.action, args.direction, cache))
        if not sys.stdin.isatty():
            raise ValueError("Session mode requires an interactive terminal")
        return command_loop(config, cache)


def command_loop(config, cache):
    print("Commands: inspect, survey, walk [north|east|south|west|auto], exit")
    print("Temporary cache is removed on exit or after 15 minutes at the prompt.")
    while True:
        print("adam> ", end="", flush=True)
        if not select.select([sys.stdin], [], [], 900)[0]:
            print("Idle timeout.")
            return 0
        line = sys.stdin.readline()
        words = line.lower().split()
        if not line or words in (["exit"], ["quit"]):
            return 0
        if words in (["inspect"], ["survey"], ["walk"]):
            direction = "auto"
        elif len(words) == 2 and words[0] == "walk" and words[1] in ("auto", *DIRECTIONS):
            direction = words[1]
        else:
            print("Use inspect, survey, walk [direction], or exit.")
            continue
        if asyncio.run(execute(config, words[0], direction, cache)):
            print("Command failed. Closing session.")
            return 1


async def execute(config, action, direction, cache):
    status = await query(config["host"], config["port"])
    if (status.version, status.protocol) != (config["version"], 767):
        raise ValueError("Server version mismatch. Stopped before sign-in.")
    request = dict(v=1, config=config, action=action, direction=direction, blocks=5)
    print(f"Server ready. Signing in for {action} on {config['world']}.", flush=True)
    events = await exchange(request, cache)
    passed = verify(request, events)
    last = events[-1]
    record = dict(timestamp=datetime.now(timezone.utc).isoformat(), world=config["world"],
                  action=action, passed=passed, protocol=status.protocol,
                  ping_ms=round(status.latency_ms, 2), peak_rss_kib=last["peak_rss_kib"],
                  elapsed_ms=last["elapsed_ms"], movement=last["result"].get("movement"),
                  failure=last["result"].get("failure"))
    folder = Path.home() / ".local/state/ai_agents"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / "sessions.jsonl"
    record["observation"] = observation(config, events)
    if passed and action == "survey":
        record["survey"] = last["result"]["survey"]
        display(record["survey"])
    changes = compare(path, record["observation"])
    if changes is not None:
        print("Route changes since last scan here:", ", ".join(changes) or "none")
    elif record["observation"]:
        print("First route scan at this position.")
    with path.open("a", encoding="utf-8") as log:
        print(json.dumps(record), file=log)
    print("PASS" if passed else "FAIL", action, f"Peak Node RSS {record['peak_rss_kib']/1024:.1f} MiB")
    return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["inspect", "survey", "walk", "session"])
    parser.add_argument("--config", type=Path, default=ROOT / "config/mint.json")
    parser.add_argument("--direction", choices=["auto", *DIRECTIONS], default="auto")
    parser.add_argument("--ui", choices=["auto", "gui", "terminal"])
    try:
        return run(parser.parse_args())
    except KeyboardInterrupt:
        print("Cancelled")
        return 130
    except TimeoutError:
        parser.exit(1, "Server or adapter timeout.\n")
    except (OSError, ValueError, EOFError, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(1, f"Player probe stopped: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
