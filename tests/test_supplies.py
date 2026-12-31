import json
import unittest
from datetime import datetime, timedelta, timezone

from minecraft_knowledge.vanilla import DEFAULT
from minecraft_agent_core import hermione
from minecraft_agent_core.supplies import table_plan
from minecraft_agent_core.inventory import latest, totals


class SupplyTests(unittest.TestCase):
    def test_empty_and_unrelated(self):
        for stock in ({}, {"red_sand": 1}):
            tasks = table_plan(stock)
            self.assertEqual(list(tasks), ["locate", "collect", "planks", "table", "verify"])
            prior = set()
            for name, task in tasks.items():
                self.assertEqual(task.prerequisites, prior)
                prior = {name}

    def test_existing_supplies(self):
        self.assertFalse(table_plan({"crafting_table": 1}))
        self.assertEqual(list(table_plan({"oak_planks": 2, "birch_planks": 2})), ["table", "verify"])
        stock = {"oak_log": 2}
        plan = table_plan(stock)
        self.assertEqual(list(plan), ["planks", "table", "verify"])
        self.assertIn("1 oak_log", plan["planks"].objective)
        self.assertEqual(stock, {"oak_log": 2})

    def test_bamboo_yield(self):
        self.assertIn("collect", table_plan({"bamboo_block": 1}))
        self.assertNotIn("collect", table_plan({"bamboo_block": 2}))
        self.assertNotIn("collect", table_plan({"bamboo_block": 1, "oak_planks": 2}))

    def test_stack_totals(self):
        self.assertEqual(totals([dict(name="oak_log", count=n) for n in (64, 3)]), {"oak_log": 67})
        self.assertEqual(totals([]), {})
        for value in (None, 0, -1, True):
            with self.assertRaises(ValueError):
                totals([dict(name="oak_log", count=value)])

    def test_history(self):
        config = dict(username="joe", host="mint", port=25566, world="experiment", version="1.21.1")
        scope = dict(config, dimension="overworld")
        record = dict(action="inspect", passed=True, timestamp="today", observation=dict(scope=scope))
        logs = [json.dumps(dict(record, red_sand_count=1))]
        with self.assertRaises(ValueError):
            latest(logs, config, "overworld")
        logs.append(json.dumps(dict(record, inventory=[dict(name="red_sand", count=1)])))
        for key in scope:
            other = dict(scope, **{key: "other"})
            logs.append(json.dumps(dict(record, observation=dict(scope=other), inventory=[])))
        self.assertEqual(latest(logs, config, "overworld"), ("today", {"red_sand": 1}))
        logs.append(json.dumps(dict(record, action="harvest", passed=False)))
        with self.assertRaises(ValueError):
            latest(logs, config, "overworld")


class PressTests(unittest.TestCase):
    PACKS, RULES = DEFAULT.mechanics["packs"], DEFAULT.policy["chests"]

    def test_blocks_count_as_what_comes_out_of_them(self):
        from minecraft_agent_core import hermione
        chest = frozenset({(0, 64, 0)})
        known = {chest: dict(items=dict(coal_block=2, coal=5, dirt=3), seen=None)}
        self.assertEqual(hermione.stock(hermione.loosened(known, self.PACKS)), dict(coal=23, dirt=3))
        self.assertEqual(known[chest]["items"], dict(coal_block=2, coal=5, dirt=3))  # What lies there is not changed.

    def test_what_to_press(self):
        from minecraft_agent_core.hermione import press
        self.assertIsNone(press(dict(coal=63, coal_block=5, cobblestone=5000), self.PACKS, self.RULES))
        self.assertEqual(press(dict(coal=64), self.PACKS, self.RULES), ("coal", 7))
        self.assertEqual(press(dict(coal=192, copper_ingot=700), self.PACKS, self.RULES), ("copper_ingot", 70))
        self.assertIsNone(press(dict(iron_ingot=127), self.PACKS, self.RULES))  # A stack stays loose for tools and armour.
        self.assertEqual(press(dict(raw_iron=127), self.PACKS, self.RULES), ("raw_iron", 14))

    def test_a_full_chest_is_known_as_such(self):
        from minecraft_agent_core.hermione import full
        single, double = frozenset({(0, 64, 0)}), frozenset({(4, 64, 0), (5, 64, 0)})
        self.assertEqual(full({single: dict(items=dict(dirt=27*64)), double: dict(items=dict(dirt=27*64))}), {(0, 64, 0)})
        self.assertEqual(full({single: dict(items=dict(dirt=26*64)), double: dict(items=dict(dirt=53*64, egg=1))}), {(4, 64, 0), (5, 64, 0)})
        self.assertEqual(full({single: dict(items=dict(iron_pickaxe=9), free=0), double: dict(items=dict(dirt=54*64), free=2)}), {(0, 64, 0)})

    def test_a_chest_that_took_a_part_is_counted_again(self):
        from minecraft_agent_core.hermione import ledger
        config = dict(host="h", port=1, version="v", world="w")
        def row(action, passed, items, minute):
            return json.dumps(dict(timestamp=f"2026-01-01T00:0{minute}:00+00:00", action=action, passed=passed, observation=dict(scope=dict(config, dimension="overworld")),
                                   contents=dict(blocks=[[0, 64, 0]], items=items, free=0)))
        known = ledger([row("look", True, dict(dirt=5), 0), row("store", False, dict(dirt=64), 1), row("withdraw", False, dict(dirt=1), 2)], config)
        self.assertEqual([(e["items"], e["free"]) for e in known.values()], [(dict(dirt=64), 0)])


class SortTests(unittest.TestCase):
    rules = dict(own=16, first=["cobblestone"])
    a, b, c = frozenset({(0, 64, 0)}), frozenset({(4, 64, 0)}), frozenset({(8, 64, 0), (9, 64, 0)})

    def known(self, **chests):
        return {getattr(self, name): dict(items=items) for name, items in chests.items()}

    def test_what_fills_enough_stacks_gets_a_chest_the_most_first(self):
        from minecraft_agent_core.hermione import sort
        known = self.known(a=dict(wheat_seeds=1000, dirt=700), b=dict(wheat_seeds=100, beetroot_seeds=1500))
        self.assertEqual(sort(known, {}, self.rules), ("beetroot_seeds", 1500))
        self.assertIsNone(sort(self.known(a=dict(dirt=15*64)), {}, self.rules))
        self.assertEqual(sort(self.known(a=dict(dirt=15*64+1)), {}, self.rules), ("dirt", 961))
        known = self.known(a=dict(wheat_seeds=3000, cobblestone=1100))
        self.assertEqual(sort(known, {}, self.rules), ("cobblestone", 1100))

    def test_what_has_a_chest_with_room_needs_no_other_and_only_what_lies_elsewhere_is_due(self):
        from minecraft_agent_core.hermione import due, sort
        own = {(8, 64, 0): {"dirt"}, (9, 64, 0): {"dirt"}}
        known = self.known(a=dict(dirt=3, wheat_seeds=700), c=dict(dirt=2000))
        self.assertIsNone(sort(known, own, self.rules))
        self.assertEqual((due(known, own), due(known, own, {"egg"})), (dict(dirt=3), {}))
        # That one is full.
        known = self.known(a=dict(dirt=64), c=dict(dirt=54*64))
        self.assertEqual((sort(known, own, self.rules), due(known, own)), (("dirt", 64), {}))
        # He was told to sort these, so a stack is enough.
        self.assertEqual(sort(self.known(a=dict(egg=70, dirt=2000)), {}, self.rules, {"egg"}), ("egg", 70))

    def test_what_lies_in_the_wrong_chest_is_found(self):
        from minecraft_agent_core.hermione import strays
        own = {(9, 64, 0): {"dirt"}}
        self.assertEqual(strays(self.known(a=dict(egg=1), c=dict(dirt=64, egg=2)), own), [(self.c, dict(egg=2))])
        self.assertEqual(strays(self.known(a=dict(egg=1), c=dict(dirt=64)), own), [])
        # From a chest for more things to one for fewer, while that has room, and not back.
        own = {(0, 64, 0): {"dirt", "granite"}, (9, 64, 0): {"dirt"}}
        self.assertEqual(strays(self.known(a=dict(dirt=5, granite=5), c=dict(dirt=64)), own), [(self.a, dict(dirt=5))])
        self.assertEqual(strays(self.known(a=dict(dirt=5), c=dict(dirt=54*64)), own), [])

    def test_a_sign_that_names_a_thing_goes_before_the_plan_and_the_plan_before_a_whole_kind(self):
        from minecraft_agent_core.hermione import Kept, spent, strays

        def kept(tier, *names):
            it = Kept(names)
            it.tier = tier
            return it
        at, home = (0, 64, 0), (4, 64, 0)
        signs, plan, blocks = kept(0, "dirt", "egg"), kept(1, "dirt"), kept(2, "dirt", "egg", "granite")
        known = self.known(a=dict(dirt=70), b={})
        self.assertEqual(strays(known, {at: plan, home: signs}), [(self.a, dict(dirt=70))])
        self.assertEqual(strays(known, {at: plan, home: blocks}), [])
        # Once it is empty the plan is given up, or when it has a sign now.
        self.assertEqual(spent({at: "dirt"}, known, {at: plan, home: signs}, ()), set())
        known = self.known(a={}, b=dict(dirt=70))
        self.assertEqual(spent({at: "dirt"}, known, {at: plan, home: signs}, ()), {at})
        self.assertEqual(spent({at: "dirt"}, known, {at: plan, home: blocks}, ()), set())
        self.assertEqual(spent({at: "dirt"}, self.known(a=dict(egg=1)), {at: signs}, {at}), {at})

    def test_groups_of_things(self):
        from minecraft_agent_core.hermione import cut, members, slots
        from minecraft_knowledge.resolver import resolve
        known = resolve()
        groups = known.policy["signs"]["groups"]

        def kept(*words):
            return members(words, groups, known.mechanics)
        self.assertEqual(kept("wheat", "hay"), {"wheat", "hay_block"})
        self.assertEqual(kept("coal"), {"coal", "coal_block"})
        self.assertLessEqual({"wheat_seeds", "beetroot_seeds"}, kept("seeds"))
        self.assertLessEqual({"chest", "cobblestone", "hay_block", "spruce_log"}, kept("blocks"))
        self.assertFalse(kept("blocks") & kept("non blocks"))
        self.assertLessEqual({"bread", "torch", "iron_ingot"}, kept("non blocks"))
        self.assertLessEqual({"bread", "beetroot"}, kept("food"))
        self.assertNotIn("rotten_flesh", kept("food"))
        self.assertLessEqual({"spruce_sapling", "sugar_cane", "kelp", "poppy", "oak_leaves", "lily_pad"}, kept("plants"))
        self.assertFalse(kept("plants") & (kept("seeds") | kept("food") | {"wheat", "beetroot"}))
        for name in groups:
            self.assertTrue(kept(name) <= {n for names in known.mechanics["kinds"].values() for n in names}, name)
        self.assertEqual((slots("dirt", 65, known.mechanics), slots("egg", 17, known.mechanics), slots("iron_sword", 3, known.mechanics)), (2, 2, 3))
        self.assertEqual(cut(dict(dirt=200, iron_sword=3, egg=9), 5, known.mechanics), dict(dirt=200, iron_sword=1))

    def test_signs_are_read_again_where_he_looks(self):
        from minecraft_agent_core.hermione import reread
        def sign(x, kind="private", **more):
            return dict(blocks=[[x, 64, 0]], kind=kind, **more)
        known = [sign(1), sign(5), sign(60)]
        # The one at 1 has another sign now, the one at 5 is gone with its chest, and 60 is too far away to tell.
        seen = [dict(sign(1, "item", of=["dirt"]), text="dirt"), dict(sign(3, None), text="")]
        self.assertEqual(reread(known, seen, (0, 64, 0)), [sign(60), sign(1, "item", of=["dirt"])])
        self.assertEqual(reread(known, [dict(sign(1, None), text="")], (0, 64, 0)), [sign(60)])

    def test_a_chest_of_its_own_counts_as_home_wherever_it_stands(self):
        from minecraft_agent_core.hermione import near
        known = self.known(a=dict(dirt=1), c=dict(dirt=2))
        self.assertEqual(set(near(known, (0, 64, 0), 3)), {self.a})
        self.assertEqual(set(near(known, (0, 64, 0), 3, {(9, 64, 0): "dirt"})), {self.a, self.c})


class EmptyChests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 29, 15, tzinfo=timezone.utc)

    def idle(self, known, own=(), leave=(), minutes=60, reserve=1):
        since = {p: self.now-timedelta(minutes=minutes) for blocks in known for p in blocks}
        return {min(b) for b in hermione.idle({frozenset(k): dict(items=v) for k, v in known.items()}, own, leave, since, 10, reserve, self.now)}

    def test_only_empty_ones_nobody_needs(self):
        a, b, c = ((0, 64, 0), (0, 64, 1)), ((5, 64, 0),), ((9, 64, 0),)
        known = {a: {}, b: {}, c: dict(egg=1)}
        self.assertEqual(self.idle(known), {(0, 64, 0), (5, 64, 0)})
        self.assertEqual(self.idle(known, own={(0, 64, 1): {"egg"}}), {(5, 64, 0)})
        self.assertEqual(self.idle(known, leave={(5, 64, 0)}), {(0, 64, 0)})
        self.assertEqual(self.idle(known, minutes=5), set())  # The owner may be about to put up a sign.
        self.assertEqual(self.idle({b: {}, ((5, 65, 0),): dict(egg=1)}), set())  # Part of a pile.

    def test_one_place_for_loose_things_stays(self):
        self.assertEqual(len(self.idle({((0, 64, 0),): {}, ((5, 64, 0),): {}})), 1)

    def test_enough_room_for_loose_things_stays(self):
        plain, small, large = ((0, 64, 0),), ((5, 64, 0),), ((9, 64, 0), (9, 64, 1))
        known = {plain: {f"thing_{n}": 1 for n in range(26)}, small: {}, large: {}}  # One slot is free in the first.
        self.assertEqual(self.idle(known), {(5, 64, 0), (9, 64, 0)})
        self.assertEqual(self.idle(known, reserve=9), {(5, 64, 0)})  # The larger one stays.

    def test_a_sign_whose_chests_are_all_full(self):
        def sign(x, *of, kind="item"):
            return dict(blocks=[[x, 64, 0]], kind=kind, **(dict(of=list(of)) if of else {}))

        signs = [sign(0, "blocks"), sign(1, "blocks"), sign(2, "hay", "wheat"), sign(3, kind="unsorted"), sign(4, "food"), sign(5, kind="private")]
        known = {frozenset({(x, 64, 0)}): dict(items={}, free=free) for x, free in ((0, 0), (1, 3), (2, 0), (3, 0), (5, 0))}
        self.assertEqual(hermione.crowded(signs, known), [(("hay", "wheat"), [(2, 64, 0)]), (("unsorted",), [(3, 64, 0)])])
        known[frozenset({(1, 64, 0)})]["free"] = 0
        self.assertEqual(hermione.crowded(signs, known)[0], (("blocks",), [(1, 64, 0)]))

    def test_pumpkins_go_to_the_plants_before_the_blocks(self):
        groups, own = DEFAULT.policy["signs"]["groups"], {}
        for x, word in enumerate(("blocks", "plants")):
            own[x, 64, 0] = kept = hermione.Kept(hermione.members([word], groups, DEFAULT.mechanics))
            kept.tier = 2 if hermione.broad([word], groups) else 0
        known = {frozenset({(0, 64, 0)}): dict(items=dict(pumpkin=300, melon=2, jack_o_lantern=1, dirt=5)), frozenset({(1, 64, 0)}): dict(items={})}
        self.assertEqual(hermione.strays(known, own), [(frozenset({(0, 64, 0)}), dict(pumpkin=300, melon=2))])

    def test_what_fits_on_a_sign(self):
        self.assertEqual(hermione.lettering(["wheat_seeds"]), "Wheat seeds")
        self.assertEqual(hermione.lettering(["bread", "hay", "wheat"]), "Bread and hay\nand wheat")
        self.assertIsNone(hermione.lettering(["light_blue_glazed_terracotta"]*3))
        self.assertIsNone(hermione.lettering(["supercalifragilistic"]))

    def test_loose_things_go_to_the_unsorted_chest_while_it_has_room(self):
        plain, inbox, kept = frozenset({(0, 64, 0)}), frozenset({(5, 64, 0)}), frozenset({(9, 64, 0)})
        known = {plain: dict(items=dict(egg=3)), inbox: dict(items={}, free=4), kept: dict(items=dict(dirt=1))}
        self.assertEqual(hermione.unboxed(known, {(9, 64, 0): {"dirt"}}, {(5, 64, 0)}), ([(plain, dict(egg=3))], 4))
        self.assertEqual(hermione.unboxed(known, {(9, 64, 0): {"dirt"}}, {(5, 64, 0)}, {(0, 64, 0)})[0], [])
        known[inbox]["free"] = 0
        self.assertEqual(hermione.unboxed(known, {}, {(5, 64, 0)}), ([], 0))
        self.assertEqual(hermione.unboxed(known, {}, ()), ([], 0))
