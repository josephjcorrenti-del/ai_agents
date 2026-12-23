"""Recorded actions, plans, end states and inventories. Log wording is free to change.

Regenerate deliberately: python tests/test_golden_traces.py --record"""
import asyncio
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from sim_world import SimWorld
from minecraft_agent_core.crafting import CraftOrder
from minecraft_agent_core.explore import Explore
from minecraft_agent_core.gather import Gather
from minecraft_agent_core.wood_search import WoodSearch

GOLDEN = Path(__file__).parent / "fixtures/golden_traces.json"
KEYS = ("state", "stock", "trace")
KIT = dict(wooden_pickaxe=1, stick=2, crafting_table=1)
AT_TABLE = dict(stock=dict(wooden_pickaxe=1, stick=2), table=(1, 64, 0))
RING = [(x, z) for x in (-13, 13) for z in range(-3, 4)] + [(x, z) for z in (-13, 13) for x in range(-3, 4)]
FAR = [(12, 0), (12, 1), (12, 2)]


def craft(product, n=1, depth=0, **world):
    return world, lambda w: CraftOrder(w.command, w.memory, n, product, excavation_depth=depth)


def gather(item, n, **world):
    return world, lambda w: Gather(w.command, item, n)


def explore(round_trip=False, search=False, **world):
    return world, lambda w: Explore(w.command, w.memory, round_trip=round_trip,
                                    search=WoodSearch() if search else None)


WOODS = [(4, 0), (4, 3), (-4, 1), (-4, -3), (1, -4)]
GROVE = [(4, 0), (4, 3), (-4, 1)]
CASES = {
    "table from tree": craft("crafting_table", trees=[(3, 0)]),
    "table after travel": craft("crafting_table", trees=[(9, 0)]),
    "wooden pickaxe from grove": craft("wooden_pickaxe", trees=GROVE),
    "wooden pickaxe two": craft("wooden_pickaxe", 2, trees=GROVE + [(3, -3)]),
    "stick from logs": craft("stick", 4, stock=dict(oak_log=1), depth=5),
    "no wood anywhere": craft("wooden_pickaxe"),
    "canopy guides search": craft("crafting_table", leaves=[
        dict(name="oak_leaves", position=[20, 69, z]) for z in range(4)], trees=[(18, 1)]),
    "alternative trunk": craft("crafting_table", blocked=[(2, 0)], trees=[(-4, 0)]),
    "alternatives exhausted": craft("crafting_table", blocked=[(2, 0), (0, 3), (-4, 0)], trees=[(4, 4)]),
    "wood search budget": craft("crafting_table", 2, stock=dict(crafting_table=0), trees=[(3, 0)]),
    "stone pickaxe local stone": craft("stone_pickaxe", stone=[(3, 0), (3, 1), (3, 2)], **AT_TABLE),
    "stone pickaxe carried table": craft("stone_pickaxe", stone=[(3, 0), (3, 1), (3, 2)], stock=KIT),
    "stone search": craft("stone_pickaxe", stock=KIT, stone=FAR),
    "stone search extended": craft("stone_pickaxe", depth=5, stock=KIT, stone=FAR),
    "stone search finds": craft("stone_pickaxe", stock=KIT, stone=RING),
    "stone search extended finds": craft("stone_pickaxe", depth=5, stock=KIT, stone=RING),
    "stone search exhausted": craft("stone_pickaxe", stock=KIT),
    "excavate succeeds": craft("stone_pickaxe", depth=5, stock=KIT, digs=[3]),
    "excavate partial": craft("stone_pickaxe", depth=5, stock=KIT, digs=[1, 2]),
    "excavate relocates": craft("stone_pickaxe", depth=5, stock=KIT, digs=[0, 3]),
    "excavate exhausted": craft("stone_pickaxe", depth=5, stock=KIT),
    "excavate interrupted": craft("stone_pickaxe", depth=5, stock=KIT, digs=[-1, 2]),
    "recover blocked": craft("stone_pickaxe", depth=5, stock=KIT, digs=[-1], exits=[False]),
    "recover before search": craft("stone_pickaxe", depth=5, stock=KIT, exits=[True], digs=[3]),
    "recover before wood": craft("wooden_pickaxe", depth=5, stock=KIT | dict(wooden_pickaxe=0),
                                 exits=[True], trees=GROVE),
    "recover budget": craft("wooden_pickaxe", depth=5, exits=[True]*4, trees=GROVE),
    "recover for table site": craft("stone_pickaxe", depth=5, stock=KIT | dict(cobblestone=3), spot=False,
                                    exits=[True]*3),
    "no table site": craft("stone_pickaxe", stock=KIT | dict(cobblestone=3), spot=False),
    "approach table": craft("stone_pickaxe", stock=dict(cobblestone=3, stick=2), table=(5, 64, 0)),
    "missing pickaxe": craft("stone_pickaxe", stock=dict(stick=2, crafting_table=1), stone=[(3, 0)]),
    "worn pickaxe": craft("stone_pickaxe", stock=KIT, uses=1, stone=[(3, 0)]),
    "empty inventory, stone away": craft("stone_pickaxe", depth=5, trees=WOODS, stone=RING),
    "empty inventory, stone near": craft("stone_pickaxe", depth=5, trees=WOODS, stone=[(-3, 4), (-2, 4), (-1, 4)]),
    "night": craft("wooden_pickaxe", daylight=False, trees=GROVE),
    "explore": explore(trees=[(9, 0)]),
    "explore ranked": explore(search=True, trees=[(15, 0)]),
    "scout round trip": explore(True),
    "gather cobblestone": gather("cobblestone", 3, stock=dict(wooden_pickaxe=1), stone=[(3, 0), (3, 1), (-2, 0)]),
    "gather without pickaxe": gather("cobblestone", 1, stone=[(3, 0)]),
    "gather sand": gather("sand", 2, sand=[(3, 0), (0, 4)]),
    "gather sand missing": gather("sand", 1),
}


def play(case):
    world, build = case
    sim = SimWorld(**world)
    task = build(sim)
    error = None
    try:
        asyncio.run(task.execute())
    except (RuntimeError, ValueError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    return dict(trace=sim.trace, state=task.run.state.value, error=error, stock=dict(sorted((+sim.stock).items())),
                history=[e.detail for e in task.run.history])


class GoldenTraces(unittest.TestCase):
    maxDiff = 3000

    def test_recorded_behavior(self):
        golden = json.loads(GOLDEN.read_text())
        self.assertEqual(set(golden), set(CASES))
        for name, case in CASES.items():
            with self.subTest(name):
                actual = json.loads(json.dumps(play(case)))
                self.assertEqual({key: actual[key] for key in KEYS}, golden[name])


if __name__ == "__main__":
    if sys.argv[1:] == ["--record"]:
        rows = {name: play(case) for name, case in CASES.items()}
        GOLDEN.write_text("{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps({f: v[f] for f in KEYS})}" for k, v in rows.items()) + "\n}\n")
        for name, row in rows.items():
            print(f"{name:28} {row['state']:10} {len(row['trace']):3} {(row['error'] or row['history'][-1])[:90]}")
    else:
        unittest.main()
