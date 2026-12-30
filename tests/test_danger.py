import unittest

from ai_agent_core.task_core import State
from minecraft_agent_core.danger import Escape, bold, winnable
from minecraft_knowledge.vanilla import DEFAULT

RULES, WEAPONS = DEFAULT.policy["danger"], DEFAULT.mechanics["weapons"]


def mob(name="zombie", distance=6):
    return dict(name=name, distance=distance, position=[.5+distance, 64, .5])


class DangerTests(unittest.IsolatedAsyncioTestCase):
    def test_only_good_odds_are_taken(self):
        def odds(*threats, health=20, **stock):
            return winnable(threats, health, stock or dict(stone_sword=1), RULES, WEAPONS, DEFAULT.mechanics["mobs"])

        self.assertTrue(odds(mob()))
        self.assertTrue(odds(mob("spider"), wooden_axe=1))
        self.assertTrue(odds(mob(), health=14))
        self.assertTrue(odds(mob(), mob("skeleton", 15)))
        # Its poison goes on after the fight, so he begins it only when he is well.
        self.assertTrue(odds(mob("cave_spider"), health=18))
        self.assertFalse(odds(mob("cave_spider"), health=17))
        self.assertFalse(odds(mob("cave_spider"), mob("cave_spider", 7)))
        self.assertFalse(odds())
        self.assertFalse(odds(mob(), health=13))
        self.assertFalse(odds(mob(), stone_pickaxe=1))
        self.assertFalse(odds(mob(), dirt=1))
        self.assertFalse(odds(mob(), mob("husk", 11)))
        self.assertFalse(odds(mob(), mob("creeper", 13)))
        for name in ("creeper", "skeleton", "witch", "enderman"):
            self.assertFalse(odds(mob(name)))

    def test_a_lone_archer_is_charged_only_in_good_armour(self):
        suit = ["iron_helmet", "iron_chestplate", "iron_leggings"]

        def go(*threats, health=20, worn=suit, stock=None):
            return bold(threats, health, worn, stock or dict(iron_sword=1), RULES, WEAPONS)

        self.assertTrue(go(mob("skeleton")))
        self.assertFalse(go(mob("skeleton"), mob("zombie", 12)))
        self.assertFalse(go(mob("creeper")))
        self.assertFalse(go(mob("skeleton"), health=15))
        self.assertFalse(go(mob("skeleton"), worn=suit[:2]))
        self.assertFalse(go(mob("skeleton"), worn=["leather_boots", "golden_helmet", *suit[:2]]))
        self.assertFalse(go(mob("skeleton"), stock=dict(dirt=1)))
        self.assertFalse(go())

    async def play(self, scenes, hits=4, rows=("."*11,)*11):
        """Run an escape on open ground. Every survey shows the next scene: threats and health."""
        actions, scenes, now = [], list(scenes), None

        async def command(action, plan):
            nonlocal now
            if action == "survey":
                now = scenes.pop(0)
            else:
                actions.append((action, plan))
            state = dict(position=[.5, 64, .5], health=now[1], hunger=20, inventory=[dict(name="stone_sword", count=1)])
            result = dict(state=state, threats=now[0], movement=dict(steps=1), fought=dict(hits=hits))
            if action == "survey":
                result["survey"] = dict(center=[0, 64, 0], rows=list(rows))
            return True, [dict(event="login"), dict(event="ready", dimension="overworld", state=state), dict(event="end", result=result)]

        order = Escape(command, DEFAULT)
        state = await order.execute()
        return [a for a, _ in actions], actions, state, order

    async def test_he_stands_his_ground_against_one(self):
        names, actions, state, order = await self.play([([mob()], 20), ([], 17)])
        self.assertEqual((names, state, order.safe), (["fight"], State.SUCCEEDED, True))
        self.assertEqual((actions[0][1]["patience"], actions[0][1]["alone"]), (100, True))

    async def test_he_breaks_off_when_hurt_or_outnumbered(self):
        for then in (([mob()], 9), ([mob(), mob("husk", 7)], 20)):
            names, *_ = await self.play([([mob()], 20), then, ([], 20)])
            self.assertEqual(names, ["fight", "navigate"])

    async def test_he_runs_when_the_mob_never_came(self):
        names, *_ = await self.play([([mob()], 20), ([mob()], 20), ([], 20)], hits=0)
        self.assertEqual(names, ["fight", "navigate"])

    async def test_he_does_not_run_from_what_flies(self):
        names, actions, *_ = await self.play([([mob("phantom")], 20), ([], 18)])
        self.assertEqual((names, actions[0][1]["patience"]), (["fight"], 60))

    async def test_a_creeper_is_hit_only_when_there_is_no_way_out(self):
        names, *_ = await self.play([([mob("creeper", 3)], 20), ([], 20)])
        self.assertEqual(names, ["navigate"])
        # Nothing around him that he knows he can walk on. The zombie is nearer, but the creeper decides.
        boxed = ["?"*11]*5 + ["?????.?????"] + ["?"*11]*5
        for near in ([mob("creeper", 3)], [mob("zombie", 2), mob("creeper", 4)]):
            names, actions, *_ = await self.play([(near, 20), ([], 20)], rows=boxed)
            self.assertEqual((names, actions[0][1]["cornered"]), (["fight"], True))
        self.assertIn("creeper", actions[0][1]["foes"])

    async def test_signing_out_still_comes_first(self):
        names, _, _, order = await self.play([([mob()], 6)])
        self.assertEqual((names, order.leave), ([], True))


if __name__ == "__main__":
    unittest.main()
