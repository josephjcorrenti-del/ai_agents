import unittest
from ai_agent_core.task_core import TaskBlocked
from minecraft_agent_core.gather import Gather, mining_plan
from minecraft_agent_core.resources import valid_mining
from minecraft_agent_core.production import production


class MiningTests(unittest.TestCase):
    def setUp(self):
        self.tool = dict(name="wooden_pickaxe", remaining=59)
        self.cut = dict(position=[3,63,0], ground=True, stands=[[2,0]])
        self.report = dict(tools=[self.tool], cuts=[self.cut])
        self.scan = dict(daylight=True, mining=self.report,
                         survey=dict(center=[0,64,0], rows=["."*11]*11))

    def test_approach_uses_feet_height(self):
        task = Gather(None,"cobblestone",3)
        task.select(self.scan,dict(inventory=[dict(name="wooden_pickaxe",count=1)]))
        self.assertEqual(task.phase,"navigate")
        self.assertEqual(task.plan["y"],64)
        self.assertEqual(task.plan["path"][-1],(2,0))

    def test_missing_tool_or_last_use(self):
        for tools in ([],[dict(self.tool,remaining=1)]):
            self.report["tools"]=tools
            with self.assertRaises(TaskBlocked):
                mining_plan(self.scan,set())

    def test_reject_self_and_repeated_cut(self):
        with self.assertRaises(TaskBlocked):
            mining_plan(self.scan,{(3,63,0)})
        self.cut.update(position=[0,63,0],stands=[[1,0]])
        with self.assertRaises(TaskBlocked):
            mining_plan(self.scan,set())

    def test_report_matches_survey(self):
        self.assertTrue(valid_mining(self.report,self.scan["survey"]))
        self.cut["stands"]=[[3,0]]
        self.assertFalse(valid_mining(self.report,self.scan["survey"]))

    def test_plan_uses_only_shortfall(self):
        steps=production(dict(wooden_pickaxe=1,stick=2,cobblestone=2),"stone_pickaxe",1,True)
        self.assertEqual([s.product for s in steps],["cobblestone","stone_pickaxe"])

    def test_adjacent_head_cut_uses_current_stance(self):
        self.report['cuts'] = [dict(position=[1,65,0],ground=False,side=True,stands=[[0,0]])]
        self.assertTrue(valid_mining(self.report,self.scan['survey']))
        task=Gather(None,'cobblestone',1)
        task.select(self.scan,dict(inventory=[dict(name='wooden_pickaxe',count=1)]))
        self.assertEqual(task.phase,'harvest')
        self.assertTrue(task.plan['side'])
        self.report['cuts'][0]['stands']=[[2,0]]
        self.assertFalse(valid_mining(self.report,self.scan['survey']))
