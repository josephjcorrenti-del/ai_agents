"""Run whole orders through the real session, bridge and adapter in a simulated 3D world.

Only the Minecraft server is replaced. Logs go to a temporary home folder.
"""
import argparse
import asyncio
import contextlib
import io
import json
import os
import random
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from minecraft_interface import player
from minecraft_interface.configuration import Configuration
from minecraft_knowledge.vanilla import DEFAULT

ORDER = "create stone_pickaxe 1"
MEADOW = dict(start=[.42, 64, .55], grass=3, trees=[[4, 0], [4, 6], [-5, 2], [-3, -6], [1, 9]])
SCENARIOS = {
    "meadow, empty inventory": MEADOW,
    "beside the trunk, close": dict(MEADOW, start=[3.44, 64, .503], stock=dict(oak_planks=4)),
    "bare ground": dict(MEADOW, grass=0),
    "terraces": dict(MEADOW, terraces=[dict(axis="z", **{"from": 3}, rise=1), dict(axis="z", **{"from": 8}, rise=1)]),
    "pickaxe in hand, no trees": dict(start=[.42, 64, .55], grass=4,
                                      stock=dict(wooden_pickaxe=1, stick=2, crafting_table=1)),
    "half-cut trunk, log on the far side": dict(MEADOW, start=[3.44, 64, .49], stock=dict(oak_planks=4),
                                                blocks={"4,65,0": "air"}, items=[["oak_log", [4.95, 65.1, .4]]]),
    "steep hillside": dict(MEADOW, trees=[[4, 0], [-5, -2], [0, -6], [7, -5]], terraces=[
        dict(axis="z", rise=-1, **{"from": z}) for z in (2, 3, 4)] + [dict(axis="z", rise=-1, **{"from": -4})]),
    # Copied from a live run: one tree, rooted a block below the player, middle already cut.
    "last logs of a lone hillside tree": dict(
        start=[3.46, 64, .49], grass=3, trees=[[4, 0]], stock=dict(oak_planks=6, stick=4),
        terraces=[dict(axis="x", rise=-1, **{"from": x}) for x in (4, 7)],
        blocks={"4,65,0": "air", "4,66,0": "air", "4,68,0": "oak_log",
                **{f"{x},67,{z}": "air" for x, z in ((3, 0), (5, 0), (4, 1), (4, -1))}}),
    "start at the edge of a drop": dict(MEADOW, start=[.69, 64, .5], trees=[[-4, 0], [-5, 6], [-3, -6]],
                                        terraces=[dict(axis="x", rise=-2, **{"from": 1})]),
    "start at the corner of two drops": dict(MEADOW, ground=62, start=[.69, 64, .31], trees=[[-4, 2], [-5, 7]], terraces=[
        dict(axis="x", rise=-1, **{"from": 1}), dict(axis="z", rise=1, **{"from": 0})]),
    "table already placed": dict(start=[.42, 64, .55], stock=dict(wooden_pickaxe=1, stick=2),
                                 blocks={"1,64,0": "crafting_table"}),
}


def recorded(rows):
    """Rebuild the ground around the start from a survey. Heights beyond one block are estimates."""
    top = {".": 63, "p": 63, "+": 64, "#": 65, "-": 62, "?": 62, "v": 60}
    blocks = {}
    for z, row in enumerate(rows, -5):
        for x, symbol in enumerate(row, -5):
            for y in range(top[symbol]+1, 66):
                blocks[f"{x},{y},{z}"] = "air"
            for y in range(64, top[symbol]+1):
                blocks[f"{x},{y},{z}"] = "dirt"
            blocks[f"{x},{top[symbol]},{z}"] = "grass_block"
    return blocks


# Copied from a live run: cobblestone in hand, but two staircases and a slope all around.
SCENARIOS["hillside after two mines, table in hand"] = dict(
    start=[.366, 64, .499], stock=dict(cobblestone=3, crafting_table=1, stick=2, oak_planks=3, wooden_pickaxe=1),
    blocks={**recorded(["#+#+p.p..p.", "##++#.v..--", "####+pv.?--", "+#++.pvp--v", "#+++p.----v", ".vvv-..?-?v",
                        "p.#....--vv", "---------vv", "vvvv?vvvvvv", "vvvvvvvvvvv", "vvvvvvvvv?-"]),
            "2,63,0": "oak_log", "2,64,0": "oak_log"})

# Copied from a live run: the only tree nearby is half cut and stands in a dip to the east.
SCENARIOS["tree in a dip"] = dict(
    start=[.5, 64, .5], trees=[[-9, -9]],
    blocks={**recorded(["+......-?v?", "++++.p.?-?-", "++#+p..p-v-", "##+#ppp.?v-", "++p.p..-?v?", "..pp...?-vv",
                        "-?--pvvv-.?", "v???-p----v", "vvvvvvvvvvv", "vvvvvvvvvvv", "vvvvvvvvvvv"]),
            **{f"5,{y},1": "oak_log" for y in (61, 62, 63, 66)}, "5,64,1": "air", "5,65,1": "air",
            **{f"{x},67,{z}": "oak_leaves" for x in (4, 5, 6) for z in (0, 1, 2)}})


def random_world(seed, wood=7, hills=False):
    """Varied trees, slopes, soil depth, plants and an off-centre start."""
    r = random.Random(seed)
    spots = [[x, z] for x in range(-12, 13) for z in range(-12, 13) if abs(x)+abs(z) > 3]
    r.shuffle(spots)
    trees = []
    for spot in spots:
        if len(trees) < wood and all(max(abs(spot[0]-a), abs(spot[1]-b)) > 3 for a, b in trees):
            trees.append(spot)
    slopes = [dict(axis=r.choice("xz"), rise=1, **{"from": r.randint(2, 9)}) for _ in range(r.randint(0, 2))]
    if hills:  # Falls away on one side and rises on the other, one block at a time.
        axis, down, up = r.choice("xz"), r.randint(1, 4), r.randint(-6, -2)
        slopes = [dict(axis=axis, rise=-1, **{"from": down + i*r.randint(1, 4)}) for i in range(4)]
        slopes += [dict(axis=axis, rise=-1, **{"from": up - 3*i}) for i in range(3)]
    pockets = {f"{r.randint(-14, 14)},{r.randint(56, 61)},{r.randint(-14, 14)}": r.choice(["water", "lava"])
               for _ in range(60)}
    base = 63 + 3*hills  # Keep the starting block at the same level.
    return dict(seed=seed, ground=base, blocks=pockets, start=[r.uniform(.3, .7), 64, r.uniform(.3, .7)], grass=r.choice([0, 2, 3, 5]), dirt=r.randint(1, 3),
                trees=trees, terraces=slopes)


def breaches(world):
    """Dug blocks that touch a fluid pocket."""
    cells = {tuple(map(int, at.split(","))): name for at, name in world["blocks"].items()}
    sides = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
    return [p for p, name in cells.items() if name == "air" and any(
        cells.get(tuple(a+b for a, b in zip(p, side))) in ("water", "lava") for side in sides)]


def run(name, wood=7, hills=False):
    """Return the final state, inventory, world changes and transcript of one order."""
    world = random_world(name, wood, hills) if isinstance(name, int) else SCENARIOS[name]
    with tempfile.TemporaryDirectory() as home:
        cache = Path(home) / "cache"
        cache.mkdir()
        (cache / "world.json").write_text(json.dumps(world))
        config = Configuration(host="127.0.0.1", port=25565, version=DEFAULT.version, world="simulation",
                               username="fixture", auth_ui="terminal")
        config.knowledge = DEFAULT
        config._binding, config._trial = dict(config), True

        async def ready(*_):
            return SimpleNamespace(version=DEFAULT.version, protocol=DEFAULT.protocol, latency_ms=0)

        text = io.StringIO()
        with patch.dict(os.environ, HOME=home), patch.object(player, "ensure_ready", ready), \
                patch.object(player, "BRIDGE", player.BRIDGE.with_name("world-sim.cjs")), \
                contextlib.redirect_stdout(text):
            code = asyncio.run(player.assignment_session(config, cache, ORDER, work=True))
        return name, code, json.loads((cache / "world.json").read_text()), text.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--random", type=int, default=0, metavar="N", help="also try N random worlds")
    parser.add_argument("--seed", type=int, default=0, help="first random world")
    parser.add_argument("--trees", type=int, default=7, help="trees in each random world")
    parser.add_argument("--hills", action="store_true", help="put random worlds on a hillside")
    parser.add_argument("only", nargs="?", default="")
    args = parser.parse_args()
    names = [n for n in SCENARIOS if args.only in n] + list(range(args.seed, args.seed+args.random))
    failed = 0
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        for name, code, world, text in pool.map(run, names, [args.trees]*len(names), [args.hills]*len(names)):
            made = world["stock"].get("stone_pickaxe", 0)
            opened = breaches(world)
            good = code == 0 and made == 1 and not opened
            failed += not good
            print("PASS" if good else "FAIL", name, world["stock"], f"OPENED FLUID AT {opened}" if opened else "")
            if args.verbose or not good:
                print("   ", "\n    ".join(l for l in text.splitlines() if not l.startswith(
                    ("PASS", "Current Node", "Continuing", "Route changes", "First route", "Survey"))))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
