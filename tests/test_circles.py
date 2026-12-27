import unittest

from ai_agent_core.task_core import State
from minecraft_agent_core.atlas import Atlas
from minecraft_agent_core.come import CIRCLES, ComeHere, Ground


class CirclesTests(unittest.IsolatedAsyncioTestCase):
    def test_grass_on_a_bank_is_not_forgotten_from_below_or_above(self):
        for symbol, height in (("#", 63), ("v", 65)):
            ground = Ground()
            ground.record(["p."], 0, 64, 0)
            ground.record([symbol*2], 0, height, 0)
            self.assertEqual(ground.level, {(0, 0): (64, True)})  # Bare ground would have been visible.

    async def test_a_walk_that_returns_to_the_same_blocks_gives_up(self):
        surveys = 0

        async def command(action, plan):
            nonlocal surveys
            state = dict(position=[.5, 64, .5], health=20, hunger=20, inventory=[])
            result = dict(state=state, movement=dict(steps=1))
            if action == "survey":
                surveys += 1
                result = dict(survey=dict(center=[0, 64, 0], rows=["."*11]*11))
            return True, [dict(event="login"), dict(event="ready", dimension="overworld", state=state), dict(event="end", result=result)]

        async def quiet(*_):
            return False

        order = ComeHere(command, quiet, quiet, goal=(30, 64, 0))
        self.assertEqual(await order.execute(), State.BLOCKED)
        self.assertEqual(surveys, CIRCLES+1)

    async def walked(self, known, goal=(30, 64, 0), refuse=None):
        """What he does on the way to the goal when the atlas knows the ground up to x = known."""
        actions, x, atlas = [], 0, Atlas()
        atlas.at = lambda cell: (64 + (cell[0] >= 12), ".") if cell[0] <= known else None

        async def command(action, plan):
            nonlocal x
            before = dict(position=[x+.5, 64 + (x >= 12), .5], health=20, hunger=20, inventory=[])
            actions.append(action)
            events = [dict(event="login"), dict(event="ready", dimension="overworld", state=before)]
            if action == "survey":
                survey = dict(center=[x, 64 + (x >= 12), 0], rows=["?"*11]*11)
                return True, [*events, dict(event="end", result=dict(survey=survey, speaker=dict(position=[30.5, 65, .5])))]
            if len(actions) == refuse:
                return False, [*events, dict(event="end", result=dict(failure="unsafe-ledge", state=before))]
            x = plan["path"][-1][0] if action in ("navigate", "glide") else x+1
            state = dict(before, position=[x+.5, 64 + (x >= 12), .5])
            return True, [*events, dict(event="end", result=dict(state=state, movement=dict(steps=1)))]

        async def quiet(*_):
            return False

        order = ComeHere(command, quiet, quiet, goal=goal, atlas=atlas)
        return await order.execute(), actions

    async def test_on_charted_ground_he_looks_around_after_three_moves(self):
        state, actions = await self.walked(99, goal=(30, 65, 0))
        self.assertEqual(state, State.SUCCEEDED)
        self.assertEqual(actions, ["survey", "navigate", "glide", "navigate", "survey"])

    async def test_he_looks_around_first_where_the_chart_ends_or_a_move_was_refused(self):
        self.assertEqual((await self.walked(10))[1][:3], ["survey", "navigate", "survey"])
        self.assertEqual((await self.walked(99, goal=(30, 65, 0), refuse=3))[1][:4], ["survey", "navigate", "glide", "survey"])

    async def test_steps_that_do_not_go_in_one_go_are_taken_one_by_one(self):
        state, actions = await self.walked(99, goal=(30, 65, 0), refuse=3)
        self.assertEqual(state, State.SUCCEEDED)
        self.assertEqual(actions[2:6], ["glide", "survey", "navigate", "up"])

    async def test_behind_the_owner_he_looks_around_after_every_move(self):
        self.assertEqual((await self.walked(99, goal=None))[1][:4], ["survey", "navigate", "survey", "glide"])


if __name__ == "__main__":
    unittest.main()
