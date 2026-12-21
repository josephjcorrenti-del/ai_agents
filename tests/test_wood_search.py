import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_agent_core.task_core import State
from minecraft_agent_core.crafting import CraftOrder
from minecraft_agent_core.wood_search import WoodSearch, history
from minecraft_agent_core.explore import footprint


def hit(x, y, z, name="oak_log", **extra):
    return dict(position=[x,y,z], name=name, **extra)


def scan(x=0, z=0):
    return dict(survey=dict(center=[x,63,z], rows=["..........."]*11),
                vision=dict(sweep=True, hits=[]), logs=[], daylight=True)


class SearchTests(unittest.TestCase):
    def test_mint_stump_and_forest(self):
        s = scan(-219,164)
        s["survey"]["rows"] = ["........+++", ".........++", ".........++",
                                ".........++", ".....?...++", ".........++",
                                "........+++", "........+++", "........+++",
                                "-----...+++", "........+++"]
        s["logs"] = [hit(-219,63,163,depleted=True)]
        s["vision"]["hits"] = s["logs"] + [hit(-221,65,165,"azalea_leaves")]
        w = WoodSearch()
        w.observe(s)
        self.assertFalse(list(w.clusters(s)))
        seen = footprint(-218,163)|footprint(-221,165)|footprint(-219,164)
        path, reason = w.choose_route(s,seen)
        self.assertEqual((path[-1],reason), ((-219,169),"unexplored terrain"))
        s["vision"]["hits"] += [hit(-260,70,z,"jungle_leaves") for z in range(161,166)]
        path,reason = w.choose_route(s,seen)
        self.assertLess(path[-1][0],-219)
        self.assertEqual(reason,"possible wood cluster")
        self.assertFalse(w.candidates(s,{}))

    def test_world_scope_and_confidence(self):
        s = scan()
        s["vision"]["hits"] = [hit(2,67,0,"oak_leaves")]
        cfg = dict(host="mint",port=25566,version="1.21.1",world="lab",username="fixture")
        def entry(world):
            return json.dumps(dict(observation=dict(scope=dict(cfg,world=world,dimension="overworld")),
                                   passed=True,resources=s))
        with tempfile.TemporaryDirectory() as folder, patch.object(Path,"home",return_value=Path(folder)):
            log=Path(folder)/".local/state/ai_agents/sessions.jsonl"
            log.parent.mkdir(parents=True)
            log.write_text(entry("other")+"\n"+entry("lab")+"\n")
            w=history(cfg)
            self.assertEqual(sum(w.misses.values()),1)
            old=next(w.clusters(s))[1]
            w.observe(s)
            self.assertLess(next(w.clusters(s))[1], old)

    def test_prefer_reachable_trunk_and_reject_unsupported_drop(self):
        s=scan()
        s.update(logs=[hit(1,63,0),hit(-4,63,0)],overhead=[hit(0,67,0),hit(1,69,1)])
        options=WoodSearch().candidates(s,{})
        self.assertEqual(options[0][1],(1,63,0))
        self.assertNotIn((1,69,1),[row[1] for row in options])

    def test_no_repeated_visit(self):
        w=WoodSearch()
        w.visited.update((x,63,z) for x,z in footprint(0,0))
        self.assertEqual(w.choose_route(scan(),set()),(None,None))


class MissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_depleted_to_jungle_to_pickaxe(self):
        x,z=0,0
        actions=[]
        stock=dict(sand=1,crafting_table=2)
        table=None
        cuts=0
        def state():
            return dict(health=20,position=[x+.5,63,z+.5],
                        inventory=[dict(name=k,count=n) for k,n in stock.items()])
        async def command(action,plan):
            nonlocal x,z,cuts,stock,table
            actions.append(action)
            ready=dict(state=state(),dimension="overworld")
            result={}
            if action=="resources":
                result=scan(x,z)
                if not x:
                    result["logs"]=[hit(-1,63,0,depleted=True)]
                    result["vision"]["hits"]=result["logs"]+[hit(40,70,0,"jungle_leaves")]
                else:
                    log=hit(x+1,63,z,"jungle_log",gap=bool(cuts))
                    result["logs"]=[log]
                    result["survey"]["rows"][5]="......#...."
                    result["vision"]["hits"]=[hit(x+1,y,z,"jungle_log") for y in (63,64,65)]
                    result["confirmedLog"]=True
            elif action=="navigate":
                x,z=plan["path"][-1]
                self.assertGreater(x,0)
                result=dict(state=state())
            elif action=="harvest":
                self.assertEqual(plan["item"],"jungle_log")
                self.assertEqual(plan["target"],[x+1,64+cuts,z])
                cuts+=1
                stock["jungle_log"]=stock.get("jungle_log",0)+1
                result=dict(state=state())
            elif action=="confirm-harvest":
                result=dict(removed=True)
            elif action=="inspect":
                result=dict(table=table,spot=[x-1,63,z],daylight=True)
            else:
                self.assertIn(action,("place","craft"))
                self.assertEqual(stock,plan["before"])
                stock=plan["after"]
                if action=="place":
                    table=dict(position=plan["position"],reachable=True)
            return True,[{},ready,dict(result=result)]
        task=CraftOrder(command,lambda:((x,63,z),set()),1,"wooden_pickaxe")
        self.assertEqual(await task.execute(),State.SUCCEEDED)
        self.assertEqual(stock,dict(sand=1,crafting_table=1,jungle_planks=3,stick=2,wooden_pickaxe=1))
        self.assertEqual((cuts,actions.count("place")),(2,1))


class MixedWoodTests(unittest.TestCase):
    def test_two_species_share_pickaxe_order(self):
        from minecraft_agent_core.production import production
        stock = dict(oak_planks=4, jungle_log=1, crafting_table=1)
        for step in production(stock, "wooden_pickaxe", 1):
            self.assertNotEqual(step.action, "gather")
            stock = step.apply(stock)
        self.assertEqual(stock["wooden_pickaxe"], 1)


class FrontierTests(unittest.TestCase):
    def test_reposition_across_remembered_floor_requires_live_clearance(self):
        w=WoodSearch()
        terrain={(x,z):"." for x in range(-18,19) for z in range(-18,19)}
        path, reason=w.choose_route(scan(),terrain)
        self.assertEqual(reason,"mapped route to unexplored terrain")
        self.assertEqual(len(path),6)
        boxed=scan()
        boxed["survey"]["rows"]=["###########"]*11
        boxed["survey"]["rows"][5]="#####.#####"
        self.assertEqual(w.choose_route(boxed,terrain),(None,None))
