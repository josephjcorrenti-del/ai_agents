"""Acceptance tests: behavior changes through JSON, and invalid JSON never reaches a decision."""
import asyncio
import json
import shutil
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from ai_agent_core.choice import rank
from ai_agent_core.methods import NoMethod, Strategy
from ai_agent_core.task_core import TaskBlocked
from minecraft_agent_core.approach import approach_path
from minecraft_agent_core.crafting import CraftOrder, drop_path, lost
from minecraft_agent_core.explore import next_route
from minecraft_agent_core.gather import mining_plan, trunk_target
from minecraft_agent_core.production import production
from minecraft_interface import player
from minecraft_interface.configuration import resolve as configure
from minecraft_interface.plan import grid_route, route
from minecraft_knowledge.resolver import ROOT, compose, resolve
from minecraft_knowledge.vanilla import DEFAULT
from sim_world import SimWorld

KIT = dict(wooden_pickaxe=1, stick=2, crafting_table=1)
GROVE = [(4, 0), (4, 3), (-4, 1), (-4, -3), (1, -4)]
RING = [(x, z) for x in (-13, 13) for z in range(-3, 4)] + [(x, z) for z in (-13, 13) for x in range(-3, 4)]


def override(policy, layer="agent", name="a"):
    return dict(schema_version=1, kind="override", scope=dict(domain="minecraft", layer=layer, id=name), policy=policy)


def tuned(policy, layer="agent"):
    return compose(DEFAULT.mechanics, DEFAULT.policy, [override(policy, layer)])


def put(value, path, new):
    *parents, last = path.split("/")
    for key in parents:
        value = value[key]
    value[last] = new


def conformance(name):
    return json.loads((ROOT / "conformance" / f"{name}.json").read_text())


def play(product, knowledge=None, n=1, **world):
    sim = SimWorld(**world)
    task = CraftOrder(sim.command, sim.memory, n, product, excavation_depth=5, knowledge=knowledge)
    asyncio.run(task.execute())
    return sim, task


class Conformance(unittest.TestCase):
    def test_resolution(self):
        for case in conformance("resolution")["cases"]:
            with self.subTest(case["name"]):
                policy = compose(DEFAULT.mechanics, DEFAULT.policy, case["overrides"]).policy
                for path, expected in case["expect"].items():
                    value = policy
                    for key in path.split("/"):
                        value = value[key]
                    self.assertEqual(value, expected)

    def test_invalid(self):
        for case in conformance("invalid")["cases"]:
            with self.subTest(case["name"]):
                data = dict(mechanics=deepcopy(DEFAULT.mechanics), policy=deepcopy(DEFAULT.policy), override=override({}))
                put(data[case["target"]], case["path"], case["value"])
                with self.assertRaises(ValueError):
                    compose(data["mechanics"], data["policy"], [data["override"]])

    def test_decisions(self):
        data = conformance("decisions")
        for case in data["cases"]:
            with self.subTest(case["name"]):
                strategy = Strategy(data["methods"], data["responses"])
                for step in case["steps"]:
                    if "choose" in step:
                        self.assertEqual(strategy.choose(step["on"], step["facts"]).id, step["choose"])
                    else:
                        with self.assertRaises(NoMethod) as stop:
                            strategy.choose(step["on"], step["facts"])
                        self.assertEqual(stop.exception.exhausted, step["exhausted"])
        for case in data["ranking"]:
            best = min(range(len(case["candidates"])), key=lambda i: rank(case["candidates"][i], case["priorities"]))
            self.assertEqual(best, case["best"])


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "knowledge"
        shutil.copytree(ROOT, self.root)

    def edit(self, name, change):
        path = self.root / name
        value = json.loads(path.read_text())
        change(value)
        path.write_text(json.dumps(value))

    def add(self, layer, name, policy):
        folder = self.root / f"{layer}s"
        folder.mkdir(exist_ok=True)  # Git keeps no empty directories, so worlds/ may be absent.
        (folder / f"{name}.json").write_text(json.dumps(override(policy, layer, name)))

    def test_new_recipes_need_only_json(self):
        def recipes(value):
            value["recipes"]["stone_hoe"] = dict(made=1, station="crafting_table",
                                                 inputs=[dict(item="cobblestone", count=2), dict(item="stick", count=2)])
            value["recipes"]["wooden_axe"] = dict(made=1, station="crafting_table",
                                                  inputs=[dict(item="$planks", count=3), dict(item="stick", count=2)])
        self.edit("minecraft/java-1.21.1.json", lambda value: [value["recipes"].pop(name) for name in ("stone_hoe", "wooden_axe")])
        self.edit("minecraft/policy.json", lambda value: value["requests"]["items"]["aliases"].pop("hoe"))
        self.assertIsNotNone(player.order_error(["create", "stone_hoe", "1"], resolve(root=self.root)))
        self.edit("minecraft/java-1.21.1.json", recipes)
        knowledge = resolve(root=self.root)
        self.assertIsNone(player.order_error(["create", "stone_hoe", "1"], knowledge))
        for product in ("stone_hoe", "wooden_axe"):
            sim, task = play(product, knowledge, trees=GROVE, digs=[4, 4])
            self.assertEqual(sim.stock[product], 1, task.run.history[-1])

    def test_world_then_agent_files(self):
        self.add("world", "lab", dict(leg_steps=4, scout_legs=3))
        self.add("agent", "eve", dict(leg_steps=3))
        both = resolve(world="lab", agent="eve", root=self.root).policy
        self.assertEqual((both["leg_steps"], both["scout_legs"]), (3, 3))
        self.assertEqual(resolve(world="other", root=self.root).policy["leg_steps"], 5)
        with self.assertRaises(FileNotFoundError):
            resolve(agent="nobody", root=self.root)
        for name in ("../adam", "a/b", ""):
            with self.assertRaises((ValueError, FileNotFoundError)):
                resolve(agent=name, root=self.root)

    def test_scope_version_and_text_errors(self):
        for change in (dict(version="1.20.1"), dict(edition="bedrock"), dict(rules="modded")):
            with self.assertRaises(ValueError):
                resolve(root=self.root, **change)
        self.add("agent", "eve", {})
        shutil.copy(self.root / "agents/eve.json", self.root / "agents/mallory.json")
        with self.assertRaisesRegex(ValueError, "scope mismatch"):
            resolve(agent="mallory", root=self.root)
        policy = self.root / "minecraft/policy.json"
        text = policy.read_text()
        for bad in (text.replace('"leg_steps": 5', '"leg_steps": 5, "leg_steps": 4'), text.replace("0.95", "NaN", 1), "{"):
            policy.write_text(bad)
            with self.assertRaises(ValueError):
                resolve(root=self.root)

    def test_code_ceilings_survive_an_edited_schema(self):
        self.edit("schemas/policy.schema.json", lambda s: s["properties"]["objective_max"].update(maximum=64))
        self.edit("minecraft/policy.json", lambda p: p.update(objective_max=64))
        with self.assertRaisesRegex(ValueError, "exceeds supported capability"):
            resolve(root=self.root)

    def test_unsupported_schema_keyword_is_an_error(self):
        self.edit("schemas/policy.schema.json", lambda s: s["properties"]["leg_steps"].update(multipleOf=2))
        with self.assertRaisesRegex(ValueError, "keyword"):
            resolve(root=self.root)


class Behavior(unittest.TestCase):
    def test_exploration_changes_through_json(self):
        sample = dict(center=[0, 64, 0], rows=["."*11]*11)
        near = tuned(dict(route_priorities=dict(explore=["steps", "clue", "coverage"])))
        self.assertEqual(len(next_route(sample, set())), 6)
        self.assertEqual(len(next_route(sample, set(), knowledge=near)), 2)

    def test_agents_differ_on_the_same_machinery(self):
        saver = tuned(dict(tool_preference=dict(pickaxe=["stone_pickaxe", "wooden_pickaxe"])))
        scan = dict(survey=dict(center=[0, 64, 0], rows=["."*11]*11), mining=dict(
            tools=[dict(name="wooden_pickaxe", remaining=9), dict(name="stone_pickaxe", remaining=9)],
            cuts=[dict(position=[1, 64, 0], ground=False, stands=[[0, 0]])]))
        self.assertEqual(mining_plan(scan, set())[0]["name"], "wooden_pickaxe")
        self.assertEqual(mining_plan(scan, set(), knowledge=saver)[0]["name"], "stone_pickaxe")

    def test_world_selects_the_production_method(self):
        digger = tuned(dict(responses={"need.mine": ["excavate", "cut"]}), "world")
        world = dict(stock=KIT, stone=[(3, 0), (3, 1), (3, 2)], digs=[3])
        used = [{action for action, _ in play("stone_pickaxe", k, **world)[0].trace} for k in (None, digger)]
        self.assertIn("harvest", used[0])
        self.assertNotIn("excavate", used[0])
        self.assertIn("excavate", used[1])
        self.assertNotIn("harvest", used[1])

    def test_priorities_change_the_plan(self):
        # Vanilla yields never make these priorities disagree, so use a low-yield wood.
        mechanics = deepcopy(DEFAULT.mechanics)
        mechanics["wood"]["bamboo_block"]["made"] = 1
        quick = override(dict(production_priority=["step_count", "gather_count"]))
        plans = [production(dict(bamboo_block=4), "crafting_table", 1, knowledge=compose(mechanics, DEFAULT.policy, layers))
                 for layers in ([], [quick])]
        self.assertEqual([sum(s.action == "gather" for s in plan) for plan in plans], [0, 1])
        self.assertEqual([len(plan) for plan in plans], [5, 3])


class ToolPlanning(unittest.TestCase):
    """Nothing names a wooden pickaxe in the order. The planner has to find it."""
    def test_tool_becomes_a_prerequisite(self):
        products = [s.product for s in production({}, "stone_pickaxe", 1)]
        self.assertLess(products.index("wooden_pickaxe"), products.index("cobblestone"))
        self.assertEqual(products.count("wooden_pickaxe"), 1)

    def test_held_tool_is_reused_and_worn_tool_replaced(self):
        held = dict(wooden_pickaxe=1)
        self.assertNotIn("wooden_pickaxe", [s.product for s in production(held, "stone_pickaxe", 1)])
        self.assertIn("wooden_pickaxe", [s.product for s in production(held, "stone_pickaxe", 1, worn={"wooden_pickaxe"})])

    def test_preferring_the_stone_tool_never_loops(self):
        saver = tuned(dict(tool_preference=dict(pickaxe=["stone_pickaxe", "wooden_pickaxe"])))
        self.assertIn("wooden_pickaxe", [s.product for s in production({}, "stone_pickaxe", 1, knowledge=saver)])

    def test_empty_inventory_to_stone_pickaxe(self):
        for name, world in dict(near=dict(stone=[(-3, 4), (-2, 4), (-1, 4)]), away=dict(stone=RING), buried=dict(digs=[0, 3]),
                                worn=dict(stock=dict(wooden_pickaxe=1), uses=1, digs=[3])).items():
            with self.subTest(name):
                sim, task = play("stone_pickaxe", trees=GROVE, **world)
                self.assertEqual(sim.stock["stone_pickaxe"], 1, task.run.history[-1])
                self.assertLessEqual(len(sim.trace), 300)

    def test_table_is_carried_before_searching(self):
        sim, _ = play("stone_pickaxe", trees=GROVE, stone=RING)
        actions = [a for a, _ in sim.trace]
        self.assertEqual(actions.count("place"), 2)


class LiveFindings(unittest.TestCase):
    """Situations first seen on the live server."""
    def test_grass_does_not_trap_adam(self):
        meadow = [(x, z) for x in range(-20, 21) for z in range(-20, 21) if (x + z) % 3]
        sim, task = play("stone_pickaxe", trees=GROVE, stone=RING, plants=meadow)
        self.assertEqual(sim.stock["stone_pickaxe"], 1, task.run.history[-1])

    def test_jungle_clearing_offers_routes(self):
        rows = ["?????????##", "?????.p??##", "?????.p????", "????...????", ".p.pppppp??", ".pppp...p??",
                "..pp..?..??", ".ppppp.+++?", "p??pppp..##", "p??ppp.pp?#", "ppp.p....??"]
        sample = dict(center=[-363, 63, 232], rows=rows)
        self.assertEqual(route(sample, (-368, 232))[-1], (-368, 232))
        self.assertEqual(route(sample, (-360, 233)), [(-363, 232), (-362, 232), (-361, 232), (-361, 233), (-360, 233)])

    def test_routes_prefer_clear_ground_and_never_climb_from_plants(self):
        grid = {(0, 0): ".", (1, 0): "p", (1, 1): ".", (0, 1): ".", (2, 1): "+"}
        self.assertEqual(grid_route(grid, (0, 0), (1, 1)), [(0, 0), (0, 1), (1, 1)])
        with self.assertRaises(ValueError):
            grid_route({(0, 0): "p", (1, 0): "+"}, (0, 0), (1, 0), elevation=True)

    def test_refused_route_tries_another_destination(self):
        first = next(p["path"][-1] for a, p in play("crafting_table", trees=[(9, 3)])[0].trace if a == "navigate")
        sim, task = play("crafting_table", trees=[(9, 3)], refuse=[first])
        self.assertEqual(sim.stock["crafting_table"], 1, task.run.history[-1])
        self.assertTrue(any("Choosing another" in e.detail for e in task.run.history))

    def test_refused_approach_tries_another_tree(self):
        sim, task = play("crafting_table", trees=[(4, 0), (-5, 0)], refuse=[(2, 0), (3, 0)])
        self.assertEqual(sim.stock["crafting_table"], 1, task.run.history[-1])
        self.assertTrue(any("other_wood" in e.detail for e in task.run.history))

    def test_own_table_is_picked_up_when_wood_is_scarce(self):
        sim, task = play("stone_pickaxe", trees=GROVE[:1], stock=dict(oak_log=2), stone=RING)
        self.assertEqual(sim.stock["stone_pickaxe"], 1, task.run.history[-1])
        self.assertIn("reclaim", [a for a, _ in sim.trace])

    def test_leaves_hiding_the_log_above_do_not_stop_a_cut(self):
        scan = dict(survey=dict(center=[0, 64, 0]), logs=[dict(name="oak_log", position=[1, 64, 0])],
                    vision=dict(hits=[dict(name="oak_log", position=[1, 65, 0])]))
        self.assertEqual(trunk_target(scan, "oak_log"), [1, 65, 0])
        scan["logs"][0]["depleted"] = True
        with self.assertRaises(TaskBlocked):
            trunk_target(scan, "oak_log")

    def test_dropped_items_are_fetched_only_when_reachable(self):
        sample = dict(center=[0, 64, 0], rows=["."*11]*5 + ["......#...."] + ["."*11]*5)
        logs = DEFAULT.gather
        near = drop_path(sample, [dict(name="oak_log", position=[2.4, 65, .5])], logs)
        self.assertLessEqual(max(abs(near[-1][0]+.5-2.4), abs(near[-1][1]+.5-.5)), 1.1)
        self.assertNotIn((1, 0), near)
        for drop in (dict(name="oak_log", position=[2.4, 61, .5]), dict(name="dirt", position=[2.4, 64, .5])):
            self.assertIsNone(drop_path(sample, [drop], logs))
        self.assertTrue(lost(dict(oak_log=2), dict(oak_log=1)))
        self.assertFalse(lost(dict(oak_log=1), dict(oak_log=2, dirt=1)))

    def test_level_stance_beats_a_nearer_ledge(self):
        rows = ["#######++p.", "#####+#+#..", "######++...", "++##++++?.?", "##+#++++..-", "..........-",
                "?----?-----", "?vvvvvv?---", "vvvvvvvvv-?", "vvvvvvvv?vv", "vvvvvvvvvv?"]
        path = approach_path(dict(center=[-1066, 68, 253], rows=rows), (-1063, 68, 251))
        self.assertEqual({y for _, y, _ in path}, {68})
        self.assertEqual(abs(path[-1][0]+1063) + abs(path[-1][2]-251), 1)

    def test_each_log_gets_a_full_travel_budget(self):
        # The second tree is out of reach if the first one's travel still counts.
        sim, task = play("wooden_pickaxe", trees=[(23, 0), (23, 23)])
        self.assertEqual(sim.stock["wooden_pickaxe"], 1, task.run.history[-1])

    def test_missing_wood_for_a_spare_table_does_not_end_the_order(self):
        stock = dict(stone_pickaxe=1, wooden_pickaxe=1, oak_planks=3)
        sim, task = play("stone_pickaxe", n=2, stock=stock, digs=[3])
        self.assertEqual(sim.stock["cobblestone"], 3, task.run.history[-1])
        self.assertEqual(task.run.state.value, "blocked")  # A table still needs one more log.
        table = dict(stock, crafting_table=1)
        self.assertEqual(play("stone_pickaxe", n=2, stock=table, digs=[3])[0].stock["stone_pickaxe"], 2)


class Session(unittest.TestCase):
    def test_agent_field_selects_knowledge_and_errors_stop_early(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            for path in (player.ROOT / "config").glob("*.example.json"):
                (folder / path.name.replace(".example", "")).write_bytes(path.read_bytes())
            players = json.loads((folder / "players.json").read_text())
            players["example"]["agent"] = "adam"
            (folder / "players.json").write_text(json.dumps(players))
            config = configure(folder, "example", "example")
            self.assertEqual(config.knowledge.protocol, 767)
            self.assertNotIn("agent", config)
            players["example"]["agent"] = "missing"
            (folder / "players.json").write_text(json.dumps(players))
            with self.assertRaises(FileNotFoundError):
                configure(folder, "example", "example")

    def test_commands_follow_the_recipes(self):
        self.assertIn("stone_pickaxe", player.usage(DEFAULT))
        for words in (["craft", "stick", "17"], ["craft", "rocket", "1"], ["create", "stick"], ["create", "stick", "0"]):
            self.assertIsNotNone(player.order_error(words, DEFAULT))
