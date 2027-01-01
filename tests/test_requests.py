import copy
import json
import tempfile
import unittest
from pathlib import Path

from minecraft_agent_core.come import Ground
from minecraft_agent_core.requests import chat_lines, intent, intents
from minecraft_interface.configuration import resolve
from minecraft_interface.player import verify
from minecraft_knowledge.resolver import ROOT, load, resolve as knowledge


class RequestTests(unittest.TestCase):
    def test_shared_phrase_cases(self):
        shared = load(ROOT, "conformance/requests.json")
        policy = knowledge(agent="adam").policy
        rules, directions = policy["requests"], policy["council"]["explorers"]
        self.assertEqual(rules["name"], shared["name"])
        known = knowledge()
        things = [name for names in known.mechanics["kinds"].values() for name in names]
        for text, expected in shared["cases"]:
            found = intent(text, rules, known.recipes, known.gather, directions, known.mechanics["crops"], (), things)
            self.assertEqual(list(found) if isinstance(found, tuple) else found, expected, text)

    def test_one_line_may_hold_several_orders(self):
        known = knowledge()
        def orders(text):
            return intents(text, knowledge(agent="adam").policy["requests"], known.recipes, known.gather, ["north"], known.mechanics["crops"])
        self.assertEqual(orders("Adam, harvest the wheat and then make some bread"), [("farm", "wheat", 1), ("make", "bread", 1)])
        self.assertEqual(orders("Adam, chart the island and beyond"), ["chart"])
        self.assertEqual(orders("Adam, harvest the wheat and dance"), ["unknown"])
        self.assertEqual(orders("nice weather"), [])

    def test_going_to_the_mine_for_something(self):
        known = knowledge()
        def order(text):
            return intent(text, knowledge(agent="adam").policy["requests"], known.recipes, known.gather, (), known.mechanics["crops"], known.mechanics["found"])
        for text in ("Adam, go coal mining", "adam go mining for coal", "Adam, please go mine some coal ore"):
            self.assertEqual(order(text), ("mining", "coal", 1), text)
        self.assertEqual(order("Adam, go copper mining"), ("mining", "raw_copper", 1))
        self.assertEqual(order("Adam, go iron mining"), ("mining", "raw_iron", 1))
        self.assertEqual(order("Adam, go mining"), "mining")
        self.assertEqual(order("Adam mine coal"), ("mining", "coal", 1))
        self.assertEqual(order("Adam, mine 10 coal"), ("get", "coal", 10))

    def test_slips_and_short_ways_to_say_it(self):
        known = knowledge()
        def order(text):
            return intent(text, knowledge(agent="adam").policy["requests"], known.recipes, known.gather, (), known.mechanics["crops"], known.mechanics["found"])
        for text, expected in {"get beat seeds": ("farm", "beetroot", 1), "harvest the weat": ("farm", "wheat", 1), "harvest the pumkins": ("farm", "pumpkin", 1),
                               "make tourches": ("make", "torch", 1), "get cole": ("get", "coal", 1), "get wheat seeds": "seeds", "follow me": "come",
                               "drop off your stuff": "tidy", "deposit your stuff": "tidy", "sort the unsorted chest": "sort"}.items():
            self.assertEqual(order("Adam, "+text), expected, text)
        for text, expected in {"plant spruce": ("trees", "spruce_sapling", 1), "cook your food": "cook_food", "cook the mutton": ("cook", "cooked_mutton", 1), "plant a dark oak tree": ("trees", "dark_oak_sapling", 1), "plant wheat": ("farm", "wheat", 1),
                               "plant trees": "trees", "mine": "mining", "deposit iron sword": ("deposit", "iron_sword", 1), "put the cobblestone away": ("deposit", "cobblestone", 1),
                               "put your stuff away": "tidy", "how many beet seeds do we have": ("held", "beetroot_seeds", 1),
                               "how many beat seeds do we have": ("held", "beetroot_seeds", 1), "how many beets do we have": ("held", "beetroot", 1)}.items():
            things = [name for names in known.mechanics["kinds"].values() for name in names]
            found = intent("Adam, "+text, knowledge(agent="adam").policy["requests"], known.recipes, known.gather, (), known.mechanics["crops"], known.mechanics["found"], things)
            self.assertEqual(found, expected, text)
        # The first word for a crop is the one agents say themselves, so slips come after it.
        words = known.policy["requests"]["items"]["crops"]
        first = {next(word for word, crop in words.items() if crop == named) for named in words.values()}
        self.assertFalse({"beat seeds", "beet seeds", "weat", "pumkin", "pumkins"} & first, first)

    def test_a_long_message_becomes_several_lines(self):
        text = ("I put 39 andesite, 25 coal, 38 cobblestone, 32 copper ingot, 31 diorite, 66 granite, 3 iron ingot, "
                "8 stone pickaxes, 14 torch in the chest.")
        for by in ("", "Hermione"):
            lines = chat_lines(text, by)
            start = f"{by}: " if by else ""
            self.assertEqual(len(lines), 2)
            self.assertTrue(all(len(line) <= 100 and line.startswith(start) for line in lines))
            self.assertEqual(" ".join(line[len(start):] for line in lines), text)
        self.assertEqual(chat_lines("I'm here."), ["I'm here."])
        self.assertEqual(chat_lines("x"*100), ["x"*100])
        # A line may not begin with a sign, such as that of a coordinate.
        self.assertEqual(chat_lines("go to -70 18", most=8), ["go", "to -70", "18"])

    def test_directions_come_from_the_list_of_explorers(self):
        rules = knowledge(agent="adam").policy["requests"]
        self.assertEqual(intent("Adam, explore the northeast", rules, directions=["northeast"]), ("chart", "northeast", 1))
        self.assertEqual(intent("Adam, explore east", rules, directions=["northeast"]), "unknown")

    def test_only_a_bound_grant_names_who_may_give_orders(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            binding = dict(host="h", port=1, version="1.21.1", world="w", username="bot", server="s")
            grant = dict(binding=binding, trial=True, commands_from="boss")
            def write(name, value):
                (folder / f"{name}.json").write_text(json.dumps(value))
            write("servers", dict(s=dict(host="h", port=1, version="1.21.1")))
            write("experiments", dict(e=dict(world="w", server="s")))
            write("players", dict(bot=dict(username="bot", auth_ui="auto"), boss=dict(username="Boss", auth_ui="auto")))
            write("authorization", dict(e=dict(bot=grant)))
            self.assertEqual(resolve(folder, "e", "bot").commander, "Boss")
            for change in (dict(trial=False), dict(binding=dict(binding, world="other")), dict(commands_from=None)):
                write("authorization", dict(e=dict(bot=dict(grant, **change))))
                self.assertIsNone(resolve(folder, "e", "bot").commander)
            write("authorization", dict(e=dict(bot=dict(grant, commands_from="bot"))))
            with self.assertRaises(ValueError):
                resolve(folder, "e", "bot")

    def test_interrupted_walk_must_end_at_its_waypoint(self):
        request = dict(action="navigate", plan=dict(path=[[0, 0], [1, 0], [2, 0], [3, 0]], y=64))
        def events(x, steps):
            return [dict(event="login"), dict(event="ready", dimension="overworld", state=dict(position=[.5, 64, .5])),
                    dict(event="end", result=dict(movement=dict(steps=steps, halted=True), state=dict(position=[x, 64, .5])))]
        self.assertTrue(verify(request, events(2.4, 2)))
        self.assertFalse(verify(request, events(3.4, 2)))
        whole = copy.deepcopy(events(2.4, 2))
        whole[-1]["result"]["movement"].pop("halted")
        self.assertFalse(verify(request, whole))


class GroundTests(unittest.TestCase):
    def sample(self, y=64, **rows):
        grid = ["..........."]*11
        for row, text in rows.items():
            grid[int(row[1:])] = text
        return dict(center=[0, y, 0], rows=grid)

    def test_fluids_block_from_every_height_but_walls_only_from_below(self):
        ground = Ground()
        ground.observe(self.sample(r5=".....~#v..."))
        self.assertIsNone(ground.enter((0, 0), 70, False))
        self.assertIsNone(ground.enter((1, 0), 64, False))
        self.assertIsNotNone(ground.enter((1, 0), 66, False))
        self.assertIsNone(ground.enter((2, 0), 64, False))
        self.assertIsNotNone(ground.enter((2, 0), 62, False))

    def test_known_height_survives_a_view_from_another_level(self):
        ground = Ground()
        ground.observe(self.sample())
        ground.observe(self.sample(67, **{f"r{n}": "vvvvvvvvvvv" for n in range(11)}))
        self.assertEqual(ground.level[1, 0], (64, False))

    def test_unseen_ground_is_marked_uncertain(self):
        self.assertFalse(Ground().enter((40, 0), 64, False)[2])


if __name__ == "__main__":
    unittest.main()
