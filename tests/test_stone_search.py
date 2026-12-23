import unittest
from minecraft_agent_core.stone_search import StoneSearch


class StoneSearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_moves_and_stops_at_budget(self):
        calls = []
        async def command(action, plan):
            calls.append(action)
            x = 0 if len(calls) == 1 else 5
            scan = dict(survey=dict(center=[x,63,0], rows=['.'*11]*11),
                        daylight=True, mining=dict(tools=[dict(remaining=59)], cuts=[]))
            return True, [{}, {'state': {'health':20}}, {'result':scan}]
        search = StoneSearch(command, limit=1)
        for _ in range(3):
            await search.step()
        self.assertEqual(calls, ['resources','navigate','resources'])
        self.assertTrue(search.finished)
        self.assertFalse(search.found)

    async def test_existing_stone_needs_no_walk(self):
        async def command(action, plan):
            scan = dict(survey=dict(center=[0,63,0], rows=['.'*11]*11),
                        mining=dict(tools=[dict(remaining=59)], cuts=[dict(position=[1,63,0], ground=False, stands=[[0,0]])]))
            return True, [{}, {}, {'result':scan}]
        search = StoneSearch(command)
        await search.step()
        self.assertTrue(search.found and search.finished)
