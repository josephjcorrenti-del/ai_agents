"""Give chat orders through the real live session, bridge and adapter in a simulated 3D world."""
import asyncio
import contextlib
import io
import json
import os
import random
import re
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from math import hypot
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from minecraft_interface import live, player
from minecraft_interface.configuration import Configuration
from minecraft_knowledge.vanilla import DEFAULT

COME = dict(say="Agent, come here")
START = [.5, 64, .5]
MEADOW = dict(trees=[[4, 0], [4, 6], [-5, 2], [-3, -6], [1, 9]])


def pool(xs, zs, name="water", y=63):
    return {f"{x},{y},{z}": name for x in xs for z in zs}


def wall(cells, height=3):
    return {f"{x},{y},{z}": "stone" for x, z in cells for y in range(64, 64+height)}


# Expected replies, then whether he must end up beside the player.
SCENARIOS = {
    "open ground": (dict(player=dict(at=[20.3, 64, 9.7], script=[COME])), ["coming", "arrived"], True),
    "already beside": (dict(player=dict(at=[2, 64, .5], script=[COME])), ["arrived"], True),
    "owner walks on": (dict(player=dict(at=[14.5, 64, .5], script=[COME, dict(after=6, to=[14.5, 64, 15.5])])),
                       ["coming", "arrived"], True),
    "stop on the way": (dict(player=dict(at=[30.5, 64, .5], script=[COME, dict(after=7, say="Agent stop")])),
                        ["coming", "stopped"], False),
    "small talk does not stop him": (dict(player=dict(at=[16.5, 64, .5], script=[
        COME, dict(after=5, say="nice weather")])), ["coming", "arrived"], True),
    "strangers are ignored": (dict(player=dict(at=[16.5, 64, .5], script=[
        dict(COME, **{"from": "stranger"}), COME, dict(after=5, say="Agent stop", **{"from": "stranger"})])),
        ["coming", "arrived"], True),
    "unknown request first": (dict(player=dict(at=[8.5, 64, .5], script=[
        dict(say="Agent, dance"), dict(COME, replies=1)])), ["unknown", "coming", "arrived"], True),
    "up a hill": (dict(player=dict(at=[14.5, 68, .5], script=[COME]), terraces=[
        dict(axis="x", rise=1, **{"from": x}) for x in (3, 6, 8, 11)]), ["coming", "arrived"], True),
    "down a hill": (dict(ground=67, start=[.5, 68, .5], player=dict(at=[14.5, 64, 4.5], script=[COME]), terraces=[
        dict(axis="x", rise=-1, **{"from": x}) for x in (3, 6, 8, 11)]), ["coming", "arrived"], True),
    "around a pond": (dict(player=dict(at=[18.5, 64, .5], script=[COME]), blocks=pool(range(5, 12), range(-9, 7))),
                      ["coming", "arrived"], True),
    "out of a dead end": (dict(player=dict(at=[16.5, 64, .5], script=[COME]), blocks=wall(
        [(9, z) for z in range(-6, 7)] + [(x, z) for x in range(2, 9) for z in (-6, 6)])), ["coming", "arrived"], True),
    "island": (dict(player=dict(at=[16.5, 64, .5], script=[COME]), blocks=pool(
        [*range(-6, -3), *range(4, 7)], range(-6, 7)) | pool(range(-6, 7), [*range(-6, -3), *range(4, 7)])),
        ["water"], False),
    "owner on a tower": (dict(player=dict(at=[8.5, 70, .5], script=[COME]), blocks={
        f"8,{y},0": "stone" for y in range(64, 70)}), ["coming", "blocked"], False),
    "owner out of range": (dict(player=dict(at=[70.5, 64, .5], script=[COME])), ["unseen"], False),
    "owner leaves on the way": (dict(player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, gone=True)])),
                                ["coming", "unseen"], False),
    "make a stone pickaxe": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a stone pickaxe")])), ["making", "made"], None),
    "already made": (dict(MEADOW, stock=dict(stone_pickaxe=1), player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a stone pickaxe")])), ["have"], None),
    "two of an item": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make two crafting tables")])), ["making", "made"], None),
    "unknown item": (dict(player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a diamond sword")])), ["cannot"], None),
    "no wood anywhere": (dict(player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a crafting table")])), ["making", "stuck"], None),
    "stop while working": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a stone pickaxe"), dict(say="Agent, stop", replies=1, wait=120)])), ["making", "stopped"], None),
    "called away from work": (dict(MEADOW, player=dict(at=[10.5, 64, 10.5], script=[
        dict(say="Agent, make a stone pickaxe"), dict(say="Agent, come here", replies=1, wait=120)])),
        ["making", "coming", "arrived"], True),
    "small talk and another order while working": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a stone pickaxe"), dict(say="nice weather", replies=1, wait=60),
        dict(say="Agent, make a stick", replies=1, wait=150)])), ["making", "busy", "made"], None),
    "food from a chest": (dict(food=12, containers={"9,64,3": dict(porkchop=1, beef=3, cooked_porkchop=2)},
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, get food")])), ["fetching", "fed", "ate"], None),
    "only raw pork in the chest": (dict(food=12, containers={"9,64,3": dict(porkchop=4)}, player=dict(at=[2.5, 64, 2.5],
        script=[dict(say="Agent, get food")])), ["fetching", "foodless"], None),
    "no chest": (dict(player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, get food")])), ["fetching", "foodless"], None),
    "chest behind a pond": (dict(food=5, containers={"14,64,0": dict(beef=9)}, blocks=pool(range(5, 9), range(-6, 7)),
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, get food")])), ["fetching", "fed", "ate"], None),
    "eats what he carries": (dict(food=10, stock=dict(bread=2, porkchop=2), player=dict(at=[14.5, 64, 2.5], script=[
        dict(COME, replies=1)])), ["ate", "coming", "arrived"], True),
    "hungry with raw pork only": (dict(food=9, stock=dict(porkchop=2), player=dict(at=[14.5, 64, 2.5], script=[
        dict(COME, replies=1)])), ["hungry", "coming", "arrived"], True),
    "fetches food before work": (dict(MEADOW, food=6, containers={"-3,64,-2": dict(cooked_beef=2)},
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, make a stick")])), ["fetching", "fed", "ate", "making", "made"], None),
    "stop on the way to food": (dict(containers={"-14,64,0": dict(bread=2)}, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, get food"), dict(say="Agent, stop", after=4)])), ["fetching", "stopped"], None),
    "zombie while idle": (dict(mobs=[dict(name="zombie", at=[7.5, 64, .5], hurts=1)], player=dict(at=[-20.5, 64, .5], script=[
        dict(COME, replies=2)])), None, True),
    "zombie on the way": (dict(mobs=[dict(name="zombie", at=[14.5, 64, 6.5], speed=.05)], player=dict(at=[24.5, 64, .5],
        script=[COME])), None, None),
    "creeper while working": (dict(MEADOW, mobs=[dict(name="creeper", at=[14.5, 64, 2.5], speed=.08)], player=dict(at=[2.5, 64, 2.5],
        script=[dict(say="Agent, make a crafting table")])), None, None),
    "cornered by a zombie": (dict(stock=dict(stone_pickaxe=1), blocks=wall([(x, z) for x in range(-2, 5) for z in (-2, 2)] + [(-2, z) for z in range(-1, 2)]),
        mobs=[dict(name="zombie", at=[6.5, 64, .5])], player=dict(at=[3.5, 64, 10.5], script=[dict(COME, replies=2)])),
        ["danger", "safe", "coming", "arrived"], True),
    "cornered and losing": (dict(health=12, blocks=wall([(x, z) for x in range(-2, 5) for z in (-2, 2)] + [(-2, z) for z in range(-1, 2)]),
        mobs=[dict(name="zombie", at=[6.5, 64, .5], health=80, hurts=4, steady=True)], player=dict(at=[3.5, 64, 10.5])), ["danger", "leaving"], False),
    "killed by surprise": (dict(health=7, mobs=[dict(name="zombie", at=[1.8, 64, .5], hurts=4)],
        player=dict(at=[3.5, 64, 10.5])), None, None),
    "calm spider by day": (dict(mobs=[dict(name="spider", at=[6.5, 64, 5.5], hurts=0, speed=0)], player=dict(at=[14.5, 64, .5],
        script=[COME])), ["coming", "arrived"], True),
    "night in a shelter": (dict(player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, time=12100),
        dict(replies=3, wait=100, time=1000)])), ["coming", "dusk", "hidden", "morning", "coming", "arrived"], True),
    "night during work": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, make a stone pickaxe"),
        dict(replies=1, wait=150, time=12100), dict(replies=3, wait=100, time=1000)])),
        ["making", "dusk", "hidden", "morning", "making", "made"], None),
    "shelter beside a hill": (dict(time=12500, blocks={"-1,64,-2": "furnace"}, terraces=[
        dict(axis="x", rise=1, **{"from": x}) for x in range(3, 9)], player=dict(at=[-9.5, 64, .5], script=[
        dict(replies=2, wait=50, time=1000), dict(COME, replies=3)])), ["dusk", "hidden", "morning", "coming", "arrived"], True),
    "called at night": (dict(time=12500, mobs=[dict(name="zombie", at=[20.5, 64, .5])], player=dict(at=[9.5, 64, .5], script=[
        dict(COME, replies=2), dict(replies=3, wait=100, gone=True), dict(replies=3, wait=100, time=1000)])),
        None, None),
    "no ground to dig into": (dict(time=12500, blocks=pool(range(-9, 10), range(-9, 10), "sand"),
        player=dict(at=[8.5, 64, .5], script=[dict(COME, replies=2)])), ["dusk", "exposed", "coming", "arrived"], True),
    "home and back": (dict(orders=3, player=dict(at=[6.5, 64, 6.5], script=[dict(say="Agent, this is home"),
        dict(replies=1, to=[24.5, 64, -20.5]), dict(COME, wait=5), dict(say="Agent, go home", replies=3)])),
        ["settled", "coming", "arrived", "homeward", "homecoming"], None),
    "no home yet": (dict(player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, go home")])), ["homeless"], None),
    "sand for the home chest": (dict(orders=2, blocks=pool(range(14, 20), range(-3, 4), "sand"), containers={"-3,64,2": {}},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Agent, get three sand", replies=1)]),
        chest={"-3,64,2": dict(sand=3)}), ["settled", "getting", "delivered"], None),
    "sand out of sight": (dict(blocks=pool(range(24, 32), range(-3, 4), "sand"), player=dict(at=[2.5, 64, .5], script=[
        dict(say="Agent, get two sand")])), ["getting", "holding"], None),
    "wood for the home chest": (dict(MEADOW, orders=2, stock=dict(oak_log=1), containers={"-3,64,2": dict(beef=1)},
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, this is home"), dict(say="Agent, get two logs", replies=1)]),
        chest={"-3,64,2": dict(beef=1, oak_log=2)}), ["settled", "getting", "delivered"], None),
    "cobblestone with nothing in hand": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, get two cobblestone")])), ["getting", "holding"], None),
    "no sand anywhere": (dict(player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get sand")])), ["getting", "stuck"], None),
    "full chest at home": (dict(orders=2, full=True, blocks=pool(range(5, 9), range(-3, 4), "sand"), containers={"-3,64,2": dict(dirt=64)},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Agent, get sand", replies=1)])),
        ["settled", "getting", "chestless"], None),
    "night during an errand": (dict(orders=2, blocks=pool(range(14, 20), range(-3, 4), "sand"), containers={"-3,64,2": {}},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Agent, get three sand", replies=1),
        dict(replies=2, wait=130, time=12100), dict(replies=4, wait=50, time=1000)]), chest={"-3,64,2": dict(sand=3)}),
        ["settled", "getting", "dusk", "hidden", "morning", "delivered"], None),
    "sand seen before": (dict(orders=3, start=[40.5, 64, .5], blocks=pool(range(42, 48), range(-3, 4), "sand"),
        player=dict(at=[38.5, 64, .5], script=[dict(say="Agent, get sand"), dict(replies=2, to=[.5, 64, .5]), dict(COME, wait=5),
        dict(say="Agent, get sand", replies=4)])), ["getting", "holding", "coming", "arrived", "getting", "holding"], None),
    "stop an errand": (dict(blocks=pool(range(14, 20), range(-3, 4), "sand"), player=dict(at=[2.5, 64, .5], script=[
        dict(say="Agent, get three sand"), dict(say="Agent, stop", after=5)])), ["getting", "stopped"], None),
    "full of food": (dict(stock=dict(bread=5), player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get food")])), ["stocked"], None),
    "night falls on the way": (dict(player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, night=True)])),
                               ["coming", "dark"], False),
}


def random_world(seed):
    """Rolling steps, ponds, grass and pillars between Adam and the player."""
    r = random.Random(seed)
    x, z = r.randint(12, 24), r.randint(-14, 14)
    slopes = [dict(axis="x", rise=r.choice((1, 1, -1)), **{"from": n}) for n in sorted(r.sample(range(2, 11), r.randint(0, 4)))]
    height = lambda a: 63 + sum(s["rise"] for s in slopes if a >= s["from"])
    blocks = {}
    for _ in range(r.randint(0, 3)):
        a, b, size = r.randint(3, x-4), r.randint(-12, 12), r.randint(1, 3)
        for i in range(a, a+size):
            for j in range(b, b+2*size):
                blocks[f"{i},{height(i)},{j}"] = "water"
    for _ in range(r.randint(0, 14)):
        a, b = r.randint(3, x-4), r.randint(-14, 14)
        blocks.update({f"{a},{height(a)+h},{b}": "stone" for h in (1, 2, 3)})
    return dict(grass=r.choice([0, 0, 5, 3]), terraces=slopes, blocks=blocks,
                player=dict(at=[x+r.random(), height(x)+1, z+r.random()], script=[COME])), ["coming", "arrived"], True


def hunted_world(seed):
    """A random world with up to two mobs. He must survive, whatever he manages to do."""
    spec, _, _ = random_world(seed)
    r = random.Random(-seed-1)
    floor = lambda x: 64 + sum(s["rise"] for s in spec["terraces"] if x >= s["from"])
    spec["mobs"] = []
    for _ in range(r.randint(1, 2)):
        x, z = r.randint(-12, 16), r.choice((-1, 1))*r.randint(4, 12)
        name = r.choice(("zombie", "zombie", "creeper"))
        spec["mobs"].append(dict(name=name, at=[x+.5, floor(x), z+.5], speed=.1 if name == "creeper" else .115))
    spec["stock"] = dict(stone_pickaxe=1) if r.random() < .5 else {}
    return spec, None, None


def night_world(seed):
    """Dig in on random ground, climb out, and walk to the player."""
    spec, _, _ = random_world(seed)
    spec.update(time=12500)
    spec["player"]["script"] = [dict(replies=2, wait=20, time=1000), dict(COME, replies=2, wait=2500)]
    return spec, None, True


def matches(said, replies):
    """Placeholders in a reply may stand for anything."""
    return len(said or ()) == len(replies) and all(
        re.fullmatch(re.sub(r"\\\{\w+\\\}", ".+", re.escape(r)), s) for s, r in zip(said, replies))


def run(name):
    spec, replies, beside = (random_world(name) if isinstance(name, int) else
                             hunted_world(int(name[4:])) if name.startswith("mob ") else
                             night_world(int(name[6:])) if name.startswith("night ") and name[6:].isdigit() else SCENARIOS[name])
    spec = json.loads(json.dumps(dict(dict(start=START), **spec)))
    spec["player"]["name"] = "owner"
    with tempfile.TemporaryDirectory() as home:
        cache = Path(home) / "cache"
        cache.mkdir()
        (cache / "world.json").write_text(json.dumps(spec))
        config = Configuration(host="127.0.0.1", port=25565, version=DEFAULT.version, world="simulation",
                               username="fixture", auth_ui="terminal")
        config.knowledge = DEFAULT
        config._binding, config._trial, config._commander = dict(config), True, "owner"

        async def ready(*_):
            return SimpleNamespace(version=DEFAULT.version, protocol=DEFAULT.protocol, latency_ms=0)

        async def limited():
            try:
                async with asyncio.timeout(50):
                    return await live.live_session(config, cache, orders=spec.get("orders", 1))
            except TimeoutError:
                return "timed out"

        text = io.StringIO()
        with patch.dict(os.environ, HOME=home), patch.object(player, "ensure_ready", ready), \
                patch.object(player, "BRIDGE", player.BRIDGE.with_name("world-sim.cjs")), \
                contextlib.redirect_stdout(text):
            code = asyncio.run(limited())
        end = json.loads((cache / "world.json").read_text())
    (x, y, z), (a, b, c) = end["start"], end["player"]["at"]
    moves = [s["to"] for s in end["player"].get("script", ()) if "to" in s]
    a, b, c = moves[-1] if moves else (a, b, c)
    known = DEFAULT.policy["requests"]["replies"]
    arrived = hypot(a-x, c-z) <= 2 and abs(b-y) <= 1.5
    left = "leaving" in (replies or ()) or name == "killed by surprise" or str(name).startswith("mob ")
    talk = replies is None or matches(end.get("said"), [known[r] for r in replies or ()])
    talk = talk and all(end["containers"][at] == held for at, held in spec.get("chest", {}).items())
    good = (code == 0 or left) and talk and not end.get("died") and beside in (None, arrived) and "porkchop" not in end.get("eaten", []) \
        and "creeper" not in end.get("fought", [])
    return name, good, end.get("said"), [round(n, 1) for n in end["start"]], text.getvalue()


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--random", type=int, default=0, metavar="N")
    parser.add_argument("--mobs", type=int, default=0, metavar="N")
    parser.add_argument("--nights", type=int, default=0, metavar="N")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("only", nargs="?", default="")
    args = parser.parse_args()
    names = [n for n in SCENARIOS if args.only in n] + list(range(args.seed, args.seed+args.random))
    names += [f"mob {n}" for n in range(args.seed, args.seed+args.mobs)]
    names += [f"night {n}" for n in range(args.seed, args.seed+args.nights)]
    failed = 0
    with ProcessPoolExecutor(max_workers=min(6, os.cpu_count() or 1)) as workers:
        for name, good, said, end, text in workers.map(run, names):
            failed += not good
            print("PASS" if good else "FAIL", name, said, end, flush=True)
            if args.verbose or not good:
                print("    " + text.replace("\n", "\n    "), flush=True)
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
