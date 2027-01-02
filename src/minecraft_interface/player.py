"""Minecraft player probe. One bounded action per connection, optional temporary sign-in reuse."""
from minecraft_interface.configuration import arguments, from_args
import argparse
import asyncio
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import select
import sys
import hashlib
import fcntl
from contextlib import contextmanager
import stat

from minecraft_knowledge.resolver import supported
from minecraft_knowledge.vanilla import DEFAULT, knowledge_for
from .server_manager import ensure_ready
from minecraft_agent_core.inventory import totals
from minecraft_agent_core.observations import history, observation
from .status import query
from minecraft_agent_core.resources import count, display_resources, valid_scan
from minecraft_agent_core.survey import display, valid_survey
from ai_agent_core.state import append, folder as private
from minecraft_agent_core.routes import DIRECTIONS

ROOT = Path(__file__).resolve().parents[2]
BRIDGE = ROOT / "adapters/mineflayer/bridge.cjs"


def validate(config):
    from minecraft_knowledge.chunks import ChunkPolicy
    if set(config) - {"chunk_memory", "excavation"} != {"host", "port", "username", "version", "auth_ui", "world"}:
        raise ValueError("Check config keys. No credentials belong in this file.")
    try:
        ChunkPolicy(**config.get("chunk_memory", {}))
    except TypeError as exc:
        raise ValueError("Invalid chunk_memory configuration") from exc
    depth = config.get("excavation", {}).get("max_depth", 5)
    if type(depth) is not int or not 1 <= depth <= 5:
        raise ValueError("Excavation depth must be 1-5")
    versions = [entry["scope"]["version"] for entry in supported()["mechanics"]]
    if config["version"] not in versions or config["auth_ui"] not in ("auto", "gui", "terminal"):
        raise ValueError(f"Expected {', '.join(versions)} and auto, gui or terminal.")
    if type(config["port"]) is not int or not 1 <= config["port"] <= 65535:
        raise ValueError("Invalid port")
    if not all(isinstance(config[k], str) and config[k].strip() for k in ("host", "username", "world")):
        raise ValueError("Missing host, username or world")


def valid_contents(value):
    return (isinstance(value, dict) and 1 <= len(value.get("blocks", ())) <= 2 and isinstance(value.get("items"), dict)
            and all(type(n) is int and n > 0 for n in value["items"].values()))


def verify(request, events, knowledge=None):
    knowledge = knowledge or DEFAULT
    if not events or events[-1]["event"] != "end":
        raise ValueError("No session result")
    result = events[-1]["result"]
    if "failure" in result:
        return False
    if [e["event"] for e in events] != ["login", "ready", "end"]:
        raise ValueError("Incomplete session")
    if request["action"] in ("craft", "place", "reclaim"):
        if request["action"] == "place" and request["plan"].get("item", "crafting_table") == "crafting_table":
            table = result.get("table") or {}
            if not table.get("reachable") or table.get("position") != request["plan"]["position"]:
                return False
        if request["action"] == "reclaim" and result.get("removed") is not True:
            return False
        plan = request["plan"]
        before = events[1]["state"]
        after = result["state"]
        return (events[1]["dimension"] == "overworld"
                and after["health"] >= before["health"] >= plan["minimumHealth"]
                and totals(before["inventory"]) == plan["before"]
                and totals(after["inventory"]) == plan["after"])
    if request["action"] in ("harvest", "confirm-harvest"):
        plan = request["plan"]
        state = events[1]["state"]
        if events[1]["dimension"] != "overworld" or state["health"] < plan["minimumHealth"]:
            return False
        item = plan.get("item", "red_sand")
        if item not in knowledge.gather:
            return False
        if request["action"] == "confirm-harvest":
            if plan.get("ground"):
                sample = result.get("survey")
                if result.get("safe") is not True or not valid_survey(sample, state["position"]):
                    return False
                x, y, z = sample["center"]
                a, b, c = plan["target"]
                if ([x,z] != plan["approach"] or y != b+1 or abs(a-x)+abs(c-z) != 1
                        or sample["rows"][5+c-z][5+a-x] != "-"):
                    return False
            return result.get("removed") is True and count(state, item) == plan["before"] + 1
        return (result["target"] == plan["target"] and count(state, item) == plan["before"]
                and count(result["state"], item) == plan["before"] + 1
                and result["state"]["health"] >= state["health"])
    if request["action"] == "excavate":
        before, after = events[1]["state"], result["state"]
        item = request["plan"].get("item", knowledge.gathered_by("mine")[0])
        delta = count(after, item) - count(before, item)
        return (delta == result["excavation"]["collected"] >= 0
                and 0 <= result["excavation"]["depth"] <= request["plan"]["maxDepth"]
                and after["health"] >= before["health"]
                and (result["excavation"].get("recovered") is False
                     or request["plan"].get("recover") is True
                     or [math.floor(n) for n in after["position"]] == [math.floor(n) for n in before["position"]]))
    if request["action"] == "resources":
        return bool(events[1].get("dimension")) and valid_scan(result, events[1]["state"]["position"], knowledge)
    if request["action"] == "survey":
        return bool(events[1].get("dimension")) and valid_survey(
            result.get("survey"), events[1]["state"]["position"])
    if request["action"] in ("up", "down"):
        dx, dz = DIRECTIONS[request["direction"]]
        dy = 1 if request["action"] == "up" else -request["plan"].get("depth", 1) if request.get("plan") else -1
        x, y, z = events[1]["state"]["position"]
        goal = (math.floor(x) + dx + .5, y + dy, math.floor(z) + dz + .5)
        state = result["state"]
        return (result["movement"]["change"] == dy and state["position"][1] == y + dy
                and state["health"] >= events[1]["state"]["health"]
                # The same limit as the adapter: the body stays inside the landing block.
                and max(abs(a - b) for a, b in zip(state["position"], goal)) <= .2)
    if request["action"] == "swim":
        if request["plan"].get("ashore"):
            return result["movement"].get("ashore") is True and result["state"]["position"][1] % 1 == 0
        plan, (dx, dz) = request["plan"], DIRECTIONS[request["direction"]]
        x, y, z = plan["start"]
        far = plan["cells"]+1
        return (result["state"]["health"] >= events[1]["state"]["health"]
                and math.dist(result["state"]["position"], (x+dx*far+.5, y+plan["rise"], z+dz*far+.5)) <= .3)
    if request["action"] == "cross":
        x, _, z = result["state"]["position"]
        a, b = result["movement"]["to"]
        return result["movement"].get("afloat") is True and math.hypot(x-a-.5, z-b-.5) <= 1.5
    if request["action"] == "glide":
        x, y, z = result["state"]["position"]
        a, b, c = request["plan"]["path"][result["movement"]["completed"]]
        # Farmland and paths are a sixteenth lower.
        return y in (b, b-1/16) and math.hypot(x-a-.5, z-c-.5) <= .3
    if request["action"] == "navigate":
        plan = request["plan"]
        halted = result["movement"].get("halted") is True
        # An interrupted walk still has to end at a settled waypoint.
        path = plan["path"][:result["movement"]["steps"]+1] if halted else plan["path"]
        x, z = path[-1]
        start = events[1]["state"]["position"]
        return (events[1].get("dimension") == "overworld"
                and [math.floor(start[0]), math.floor(start[2])] == list(plan["path"][0])
                and start[1] == plan["y"]
                and result["movement"]["steps"] == len(path) - 1
                and (len(path) == 1 and result["state"]["position"][1] == plan["y"]
                     or math.dist(result["state"]["position"], (x + .5, plan["y"], z + .5)) <= .25))
    if request["action"] == "burrow":
        return (result.get("sealed") is True and result["state"]["position"][1]
                == events[1]["state"]["position"][1] - result["depth"] and (not request["plan"].get("hut") or bool(result.get("shell"))))
    if request["action"] == "rest":
        rest = result.get("rest") or {}
        return all(type(rest.get(key)) is bool for key in ("slept", "packed")) and (rest["packed"] or "at" in rest)
    if request["action"] == "lay":
        return type(result.get("laid")) is int and result["laid"] >= 0 and result["state"]["health"] >= events[1]["state"]["health"]
    if request["action"] == "quench":
        done = result.get("quenched", {})
        return type(done.get("made")) is int and done["made"] >= 0 and type(done.get("water")) is bool and result["state"]["health"] >= events[1]["state"]["health"]
    if request["action"] == "spy":
        return isinstance(result.get("spied", {}).get("gate", 0), (list, type(None)))
    if request["action"] == "bore":
        # He stands on the place the count says, unless something has pushed him off his way.
        done = result.get("bored", {})
        return type(done.get("steps")) is int and (done.get("off") is True or
                                                   [math.floor(n+.07) if i == 1 else math.floor(n) for i, n in enumerate(result["state"]["position"])] == list(request["plan"]["path"][done["steps"]]))
    if request["action"] == "pluck":
        return type(result.get("plucked", {}).get("got")) is int
    if request["action"] == "through":
        done = result.get("passed", {})
        return done.get("through") is True and isinstance(done.get("world"), str)
    if request["action"] == "frame":
        return type(result.get("framed", {}).get("missing")) is int
    if request["action"] == "light":
        return result.get("lighted", {}).get("lit") is True
    if request["action"] == "chip":
        return count(result["state"], "obsidian")-count(events[1]["state"], "obsidian") == result.get("chipped", {}).get("got")
    if request["action"] == "fell":
        return type(result.get("felled")) is int and result["felled"] >= 0 and result["state"]["health"] >= events[1]["state"]["health"]
    if request["action"] == "tread":
        # He stands on the place the count says, also when he was called on the way.
        return [math.floor(n) for n in result["state"]["position"]] == list(request["plan"]["path"][result["trod"]["steps"]])
    if request["action"] == "delve":
        done, cells = result.get("delved", {}), request["plan"].get("cells", [])
        return (all(type(done.get(key)) is int and done[key] >= 0 for key in ("steps", "cuts")) and done["steps"] <= len(cells)
                and all(p in request["plan"].get("ores", []) for p in done["taken"])
                and (not done["steps"] or [math.floor(n) for n in result["state"]["position"]] == list(cells[done["steps"]-1])))
    if request["action"] == "stoke":
        stoked, plan = result.get("stoked", {}), request["plan"]
        return (stoked.get("loaded") in (0, plan["quantity"]) and isinstance(stoked.get("got"), dict)
                and all(count(result["state"], name) - count(events[1]["state"], name) == n for name, n in stoked["got"].items())
                and (not stoked["loaded"] or count(events[1]["state"], plan["input"]) - count(result["state"], plan["input"]) == stoked["loaded"]))
    if request["action"] == "torch":
        return result.get("placed") is True
    if request["action"] == "plug":
        return type(result.get("plugged")) is bool
    if request["action"] == "wear":
        return isinstance(result.get("worn"), list)
    if request["action"] == "shed":
        return isinstance(result.get("shed"), dict)
    if request["action"] == "plant":
        # The block is what counts. Another sapling may fall from the leaves into his hands at the same moment.
        sapling = request["plan"]["sapling"]
        return result.get("planted") is True and count(events[1]["state"], sapling) > 0
    if request["action"] == "emerge":
        return (result.get("sealed") is False and result["state"]["position"][1]
                == events[1]["state"]["position"][1] + result["climbed"])
    if request["action"] == "climb":
        return result["state"]["position"][1] == events[1]["state"]["position"][1] + result["climbed"]
    if request["action"] == "alight":
        # On a full block, or on farmland or a path.
        return result["state"]["position"][1] % 1 in (0, 15/16)
    if request["action"] == "fight":
        return type(result.get("fought", {}).get("hits")) is int
    if request["action"] == "smelt":
        plan, (before, after) = request["plan"], (events[1]["state"], result["state"])
        made = count(after, plan["product"]) - count(before, plan["product"])
        return (0 < made <= plan["quantity"] and after["health"] >= before["health"]
                and count(before, plan["input"]) - made == count(after, plan["input"])
                and knowledge.recipes[plan["product"]]["inputs"][0]["item"] in (plan["input"], "$log"))
    if request["action"] == "tend":
        tended = result.get("tended", {})
        return (all(type(tended.get(key)) is int and 0 <= tended[key] <= len(request["plan"]["targets"]) for key in ("cut", "planted"))
                and result["state"]["health"] >= events[1]["state"]["health"])
    if request["action"] == "forage":
        plan, before, after = request["plan"], events[1]["state"], result["state"]
        return (type(result.get("foraged", {}).get("cut")) is int and 0 <= result["foraged"]["cut"] <= len(plan["targets"])
                and after["health"] >= before["health"] and count(after, plan["item"]) >= count(before, plan["item"]))
    if request["action"] in ("trim", "shake"):
        return type(result.get("cut")) is int and all(name in knowledge.mechanics["blocks"]["leaves"] for name in result.get("leaves", ()))
    if request["action"] == "look":
        return valid_contents(result.get("contents"))
    if request["action"] == "post":
        return result.get("posted", {}).get("kind") in ("item", "unsorted")
    if request["action"] == "pass":
        there, door = result.get("passed", {}).get("side"), request["plan"]["door"]
        return isinstance(there, list) and len(there) == 3 and abs(there[0]-door[0])+abs(there[2]-door[2]) == 1
    if request["action"] == "unplace":
        return isinstance(result.get("removed"), list) and 0 < len(result["removed"]) <= 2 and all(len(p) == 3 and all(type(n) is int for n in p) for p in result["removed"])
    if request["action"] == "strike":
        struck = result.get("struck", {})
        return type(struck.get("hits")) is int and type(struck.get("killed")) is bool and isinstance(struck.get("drops"), list)
    if request["action"] == "withdraw":
        got, items = result.get("withdrawn"), request["plan"]["items"]
        return (isinstance(got, dict) and all(0 < n <= items.get(name, 0) for name, n in got.items())
                and all(count(result["state"], name) - count(events[1]["state"], name) == got.get(name, 0) for name in items))
    if request["action"] == "store":
        stored, items = result.get("stored"), request["plan"]["items"]
        return (isinstance(stored, dict) and all(0 < n <= items.get(name, 0) for name, n in stored.items())
                and all(count(events[1]["state"], name) - count(result["state"], name) == stored.get(name, 0) for name in items))
    if request["action"] in ("take", "eat"):
        plan, before, after = request["plan"], events[1]["state"], result["state"]
        change = {name: count(after, name) - count(before, name) for name in knowledge.mechanics["foods"]}
        if request["action"] == "eat":
            return (result.get("ate") == plan["item"] and after["hunger"] > before["hunger"]
                    and change.pop(plan["item"]) == -1 and not any(change.values()))
        taken = result.get("taken")
        return (isinstance(taken, dict) and set(taken) <= set(plan["wanted"]) and sum(taken.values()) <= plan["limit"]
                and {name: n for name, n in change.items() if n} == taken)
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
        stderr=asyncio.subprocess.DEVNULL, umask=0o077)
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
                if event["event"] == "end" and event["result"].get("failure"):
                    print("Adapter failure:", event["result"]["failure"], event["result"].get("stage", ""), event["result"].get("kind", ""), flush=True)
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


@contextmanager
def profile_cache(config):
    root = private() / "auth"
    key = hashlib.sha256(config["username"].casefold().encode()).hexdigest()[:24]
    for folder in (root, root / key):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Authentication directory must be private and owned by this user")
    cache = root / key
    fd = os.open(cache / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        (cache / "joined").unlink(missing_ok=True)
        yield cache
    finally:
        os.close(fd)


def run(args):
    config = from_args(args)
    if args.ui:
        config["auth_ui"] = args.ui
    validate(config)
    with profile_cache(config) as cache:
        if args.action == "serve":
            if not getattr(config, "trial", False) or not getattr(config, "commander", None):
                raise ValueError("No player is authorized to give this agent orders")
            from .host import run as stay
            return stay(config, cache)
        if args.action != "session":
            return asyncio.run(execute(config, args.action, args.direction, cache))
        if not sys.stdin.isatty():
            raise ValueError("Session mode requires an interactive terminal")
        return command_loop(config, cache)


def order_error(words, knowledge):
    """Craft and create orders name a known recipe and an inventory target."""
    top = knowledge.policy["objective_max"]
    if len(words) == 3 and words[1] in knowledge.recipes and words[2] in {str(n) for n in range(1, top + 1)}:
        return None
    return f"Use {words[0]} <{'|'.join(knowledge.recipes)}> N (inventory target 1-{top})."


def usage(knowledge):
    top = knowledge.policy["objective_max"]
    products = "|".join(knowledge.recipes)
    return (f"create <{products}> <1-{top}>, inspect, survey, resources, explore logs, scout logs, revisit log, "
            f"approach log, check crafting_table, craft <{products}> <1-{top}>, "
            f"gather <{'|'.join(knowledge.blocks_gathered)}> <quantity>, travel X Z, navigate X Z, up DIR, down DIR, "
            "walk [north|east|south|west|auto], join, exit")


def command_loop(config, cache):
    knowledge = knowledge_for(config)
    print("Commands: " + usage(knowledge))
    print("Private authentication cache is retained between sessions; prompt expires after 15 minutes.")
    while True:
        print(config["username"] + "> ", end="", flush=True)
        if not select.select([sys.stdin], [], [], 900)[0]:
            print("Idle timeout.")
            return 0
        line = sys.stdin.readline()
        words = line.lower().split()
        if not line or words in (["exit"], ["quit"]):
            return 0
        if words[:1] == ["create"]:
            if error := order_error(words, knowledge):
                print(error)
                continue
            if not getattr(config, "trial", False):
                print("Trial not authorized for this experiment and player.")
                continue
            asyncio.run(assignment_session(config, cache, " ".join(words), work=True))
            continue
        if words == ["join"]:
            if not getattr(config, "commander", None):
                print("No player is authorized to give this agent orders. See commands_from in the README.")
                continue
            from .live import until_enter
            asyncio.run(until_enter(config, cache))
            continue
        crafting = words[:1] == ["craft"]
        if crafting and (error := order_error(words, knowledge)):
            print(error)
            continue
        if crafting or words in (["explore", "logs"], ["scout", "logs"], ["revisit", "log"], ["approach", "log"]):
            if not getattr(config, "trial", False):
                print("Trial not authorized for this experiment and player.")
                continue
            if asyncio.run(assignment_session(config, cache, " ".join(words))):
                return 1
            continue
        if words == ["check", "crafting_table"]:
            from minecraft_agent_core.supplies import check_table
            if asyncio.run(check_table(config, cache, execute)):
                return 1
            continue
        if words[:1] == ["gather"]:
            from minecraft_agent_core.gather import parse_order
            try:
                parse_order(words, knowledge)
            except ValueError as exc:
                print(exc)
                continue
            if not getattr(config, "trial", False):
                print("Trial not authorized for this experiment and player.")
                continue
            if asyncio.run(assignment_session(config, cache, " ".join(words))):
                return 1
            continue
        if len(words) == 3 and words[0] == "travel":
            try:
                goal = int(words[1]), int(words[2])
            except ValueError:
                print("Use travel X Z with integer block coordinates.")
                continue
            if asyncio.run(travel(config, cache, goal)):
                return 1
            continue
        if len(words) == 3 and words[0] == "navigate":
            try:
                plan = prepare_navigation(config, int(words[1]), int(words[2]))
            except (ValueError, OSError) as exc:
                print("No movement.", exc)
                continue
            if asyncio.run(navigate(config, cache, plan)):
                return 1
            continue
        if words in (["inspect"], ["survey"], ["resources"], ["walk"]):
            direction = "auto"
        elif len(words) == 2 and words[0] in ("up", "down") and words[1] in DIRECTIONS:
            direction = words[1]
        elif len(words) == 2 and words[0] == "walk" and words[1] in ("auto", *DIRECTIONS):
            direction = words[1]
        else:
            print("Use " + usage(knowledge) + ".")
            continue
        if asyncio.run(execute(config, words[0], direction, cache)):
            print("Command failed. Closing session.")
            return 1


def prepare_navigation(config, x, z):
    from minecraft_agent_core.routes import route
    from .plan import latest_survey

    log = private() / "sessions.jsonl"
    stamp, sample = latest_survey(log, config, "overworld")
    path = route(sample, (x, z))
    if len(path) == 1:
        raise ValueError("Target is the survey center.")
    if len(path) > 11:
        raise ValueError("Route exceeds ten steps.")
    print(f"Checking {len(path)-1} steps from survey {stamp} against live terrain.")
    return {"path": path, "y": sample["center"][1], "survey_time": stamp}


async def navigate(config, cache, plan):
    from minecraft_agent_core.routes import detour

    for attempt in range(2):
        events = []
        code = await execute(config, "navigate", "auto", cache, plan, events)
        if not code or attempt:
            return code
        alternate = detour(plan, events, datetime.now(timezone.utc).isoformat())
        if alternate is None:
            if events[-1]["result"].get("failure") == "terrain-obstruction":
                print("Stopped. No different route within the remaining step budget.")
            return code
        plan = alternate
        print("Terrain blocked. Checking one alternative:", plan["path"])


async def travel(config, cache, goal):
    return await assignment_session(config, cache, goal)


async def assignment_session(config, cache, goal, *, work=False):
    if isinstance(goal, str) and not getattr(config, "trial", False):
        raise ValueError("Trial not authorized for this experiment and player")
    from dataclasses import asdict
    from minecraft_agent_core.gather import Gather, parse_order
    from ai_agent_core.task_core import State
    from minecraft_agent_core.live_travel import LiveTravel

    from .scout_link import ScoutLink
    link = ScoutLink(BRIDGE, cache, work=work)
    knowledge = knowledge_for(config)
    from minecraft_agent_core.explore import SessionTerrain
    terrain = SessionTerrain(config)

    async def command(action, plan):
        events = []
        direction = (plan or {}).get("direction", "auto")
        kwargs = {}
        if work or (crafting and assignment.phase == "search"):
            kwargs["link"] = link
        elif link.process:
            await link.close()
        code = await execute(config, action, direction, cache, plan, events, task_id=run.id, **kwargs)
        if code == 0 and action == "resources":
            terrain.observe(events)
        return code == 0, events

    crafting = isinstance(goal, str) and goal.startswith(("craft ", "create "))
    if crafting:
        from minecraft_agent_core.crafting import CraftOrder
        from .stations import nearby_memory
        from minecraft_agent_core.wood_search import history as wood_history
        _, product, quantity = goal.split()
        assignment = CraftOrder(command, terrain, int(quantity),
                                product, lambda: nearby_memory(config), wood_history(config),
                                excavation_depth=config.get("excavation", {}).get("max_depth", 5) if work else 0,
                                knowledge=knowledge)
    elif goal in ("explore logs", "scout logs"):
        from minecraft_agent_core.explore import Explore
        from minecraft_agent_core.wood_search import history as wood_history
        assignment = Explore(command, terrain, search=wood_history(config),
                             round_trip=goal == "scout logs", knowledge=knowledge)
    elif goal == "approach log":
        from minecraft_agent_core.approach import Approach
        from minecraft_agent_core.recall import saved_log
        assignment = Approach(command, lambda: saved_log(config), knowledge)
    elif goal == "revisit log":
        from minecraft_agent_core.recall import Revisit, saved_log
        assignment = Revisit(command, lambda: saved_log(config), knowledge)
    elif isinstance(goal, str) and goal.startswith("gather "):
        assignment = Gather(command, *parse_order(goal.split(), knowledge), knowledge=knowledge)
    else:
        assignment = LiveTravel(goal, command)
    run = assignment.run
    print(f"Task {run.id}: {run.task.objective}")
    folder = private()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / "tasks.jsonl").open("a", encoding="utf-8") as log:
        record = dict(task_id=run.id, world=config["world"], goal=goal, source="session")
        print(json.dumps(dict(record, state=run.state, timestamp=run.history[0].timestamp)),
              file=log, flush=True)
        try:
            await assignment.execute()
        except (RuntimeError, ValueError, OSError) as exc:
            print("Task stopped.", exc)
            record["reason"] = type(exc).__name__
        finally:
            try:
                await link.close()
            except (RuntimeError, ValueError, OSError):
                print("Scouting connection closed without confirmation.")
            if goal in ("explore logs", "scout logs"):
                record.update(home=assignment.home, return_paths=assignment.return_paths,
                              search_report=assignment.report)
            record.update(state=run.state, history=[asdict(event) for event in run.history])
            print(json.dumps(record), file=log)
            for event in run.history:
                print(event.state.value, event.detail)
    if run.state == State.BLOCKED and (crafting or isinstance(assignment, Gather) or goal in (
            "scout logs", "explore logs", "revisit log", "approach log")):
        print("Session still open. Retry manually when ready.")
        return 0
    return 0 if run.state == State.SUCCEEDED else 1


async def connect_once_more(request, cache, events, link=None):
    """Only a failed connection with no login or spawn can be repeated."""
    if len(events) != 1 or events[0].get("event") != "end":
        return events
    result = events[0].get("result", {})
    if (result.get("failure") != "client-error" or result.get("stage") != "before-login"
            or result.get("kind") not in {"ECONNRESET", "ETIMEDOUT", "EAI_AGAIN", "EPIPE",
                                         "UND_ERR_CONNECT_TIMEOUT", "UND_ERR_SOCKET",
                                         "http-502", "http-503", "http-504"}):
        return events
    print("Temporary failure before login. Retrying the connection once in five seconds.", flush=True)
    await asyncio.sleep(5)
    status = await ensure_ready(request["config"], query, cache)
    if (status.version, status.protocol) != (request["config"]["version"], knowledge_for(request["config"]).protocol):
        raise ValueError("Server version mismatch. Stopped before retry")
    return await link.exchange(request) if link else await exchange(request, cache)


async def execute(config, action, direction, cache, plan=None, captured=None, *, task_id=None, link=None):
    status = await ensure_ready(config, query, cache)
    if (status.version, status.protocol) != (config["version"], knowledge_for(config).protocol):
        raise ValueError("Server version mismatch. Stopped before sign-in.")
    request = dict(v=1, config=config, action=action, direction=direction, blocks=5)
    if plan is not None:
        request["plan"] = plan
    if action == "ready":
        print(f"Ready: Minecraft {status.version}, protocol {status.protocol}. No login.")
        return 0
    if link and link.process:
        print(f"Continuing live scout session for {action}.", flush=True)
    else:
        print(f"Server ready. Signing in for {action} on {config['world']}.", flush=True)
    if Path(cache).is_dir():
        (Path(cache) / "joined").touch()
    if link:
        first = await link.exchange(request)
        events = await connect_once_more(request, cache, first, link)
    else:
        first = await exchange(request, cache)
        events = await connect_once_more(request, cache, first)
    if captured is not None:
        captured.extend(events)
    passed = verify(request, events, knowledge_for(config))
    last = events[-1]
    record = dict(timestamp=datetime.now(timezone.utc).isoformat(), world=config["world"],
                  action=action, passed=passed, protocol=status.protocol,
                  ping_ms=round(status.latency_ms, 2), peak_rss_kib=last["peak_rss_kib"],
                  elapsed_ms=last["elapsed_ms"], movement=last["result"].get("movement"),
                  failure=last["result"].get("failure"))
    if action == "excavate" and passed:
        record["excavation"] = last["result"]["excavation"]
        print("Excavation:", json.dumps(record["excavation"], separators=(",", ":")))
    if "rss_kib" in last:
        record.update(rss_kib=last["rss_kib"],heap_kib=last["heap_kib"])
    if first is not events:
        record["retry_reason"] = first[0]["result"]["kind"]
    if record["failure"] == "client-error":
        record["connection_stage"] = last["result"].get("stage")
        record["connection_error"] = last["result"].get("kind")
    if passed:
        state = last["result"].get("state", events[1]["state"])
        counts = totals(state["inventory"])
        record["inventory"] = [dict(name=name, count=n) for name, n in counts.items()]
    if action in ("harvest", "confirm-harvest") and passed:
        item = plan.get("item", "red_sand")
        record[f"{item}_count"] = count(last["result"].get("state", events[1]["state"]), item)
    if task_id is not None:
        record["task_id"] = task_id
    if action in ("navigate", "walk", "up", "down", "swim"):
        record["arrival"] = last["result"].get("state", {}).get("position")
    if plan is not None:
        record["plan"] = {k: v for k, v in plan.items() if k != "facilities"}
        if record["failure"] == "terrain-obstruction" and "completed" in last["result"]:  # Only a plain walk tells how far he got.
            record["completed"] = last["result"]["completed"]
            record["obstruction_survey"] = last["result"]["survey"]
    folder = private()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / "sessions.jsonl"
    record["observation"] = observation(config, events)
    if passed and "stations" in last["result"]:
        record["stations"] = last["result"]["stations"]
    # A chest that took only a part of it was opened all the same.
    if (passed or action == "store") and valid_contents(last["result"].get("contents")):
        record["contents"] = last["result"]["contents"]
    if passed and action == "unplace":
        record["removed"] = last["result"]["removed"]
    if passed and last["result"].get("containers"):
        record["containers"] = last["result"]["containers"]
    if passed and (action == "survey" or (action == "confirm-harvest" and plan.get("ground"))):
        record["survey"] = last["result"]["survey"]
        if "chunkSurvey" in last["result"]:
            record["chunkSurvey"] = last["result"]["chunkSurvey"]
        display(record["survey"])
        if "chunkSurvey" in record:
            sample = record["chunkSurvey"]
            print(f"Chunk survey origin {sample['origin']} (16 x 16)")
            for offset, row in enumerate(sample["rows"]):
                print(f"Z {sample['origin'][2]+offset:5}  " + " ".join(row))
        if action == "survey":
            from minecraft_knowledge.chunks import ChunkPolicy, chunk, window
            x, _, z = record["survey"]["center"]
            policy = ChunkPolicy(**config.get("chunk_memory", {}))
            print(f"Current chunk {chunk(x,z)}; active window {len(window((x,z),policy))} chunks (not all observed)")
    if passed and action == "resources":
        record["resources"] = last["result"]
        if task_id is None:
            display_resources(record["resources"], knowledge_for(config))
        else:
            scan = record["resources"]
            print(f"Survey {scan['survey']['center']}: {len(scan.get('mining', {}).get('cuts', []))} exposed mining candidates")
    # Reads the whole journal, for the person at the terminal. A live session shows nothing of it and must not wait.
    seen, changes = (True, []) if getattr(link, "mode", None) == "--live" else history(path, record["observation"])
    if changes is not None:
        print("Route changes since last scan here:", ", ".join(changes) or "none")
    elif seen:
        print("Known block. First scan from this exact position.")
    elif record["observation"]:
        print("First route scan at this position.")
    append(path, json.dumps(record))
    print("PASS" if passed else "FAIL", action, f"Peak Node RSS {record['peak_rss_kib']/1024:.1f} MiB")
    if "rss_kib" in record:
        print(f"Current Node RSS {record['rss_kib']/1024:.1f} MiB; heap {record['heap_kib']/1024:.1f} MiB")
    return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["ready", "inspect", "survey", "resources", "walk", "session", "serve"])
    arguments(parser)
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
