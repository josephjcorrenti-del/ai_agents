import unittest

from ai_agent_core.task_core import State
from minecraft_agent_core.crafting import CraftOrder
from minecraft_agent_core.explore import Explore, footprint
from minecraft_agent_core.wood_search import WoodSearch


def scan(x=0,y=64,z=0):
    return dict(survey=dict(center=[x,y,z],rows=["..........."]*11), daylight=True,
                logs=[], vision=dict(hits=[],sweep=True),
                landscape=dict(biome="desert",samples=[],ledges=[]))


class LandscapeTests(unittest.TestCase):
    def test_biome_hint_crosses_familiar_ground_without_authorizing_a_cut(self):
        w=WoodSearch()
        s=scan()
        s["landscape"]["samples"]=[dict(x=-36,z=0,name="jungle")]
        w.observe(s)
        path,reason=w.choose_route(s,footprint(-5,0))
        self.assertEqual(path[-1],(-5,0))
        self.assertIn("jungle",reason)
        self.assertFalse(w.candidates(s,{}))

    def test_old_gap_is_a_hint_only_and_live_absence_invalidates_it(self):
        w=WoodSearch()
        old=scan(-219,63,164)
        del old["landscape"]
        old["logs"]=[dict(name="oak_log",position=[-219,63,163],depleted=True)]
        old["clues"]=[dict(name="oak_log",position=[-219,67,163])]
        w.observe(old)
        self.assertFalse(w.candidates(old,{}))
        now=scan(-158,64,162)
        w.origin=None
        w.observe(now)
        path,reason=w.choose_route(now,footprint(-163,162))
        self.assertEqual(path[-1],(-163,162))
        self.assertIn("stump",reason)
        w.observe(scan(-219,63,164))
        self.assertFalse(w.land.remnants)

    def test_unproductive_direction_cost_and_yield(self):
        w=WoodSearch()
        w.observe(scan())
        w.observe(scan(5))
        a=w.land.adjustment((0,64,0),(5,0),[])[2]
        self.assertGreater(a,1)
        w.observe(scan())
        s=scan(5)
        s["logs"]=[dict(name="oak_log",position=[6,64,0])]
        w.observe(s)
        self.assertLess(w.land.adjustment((0,64,0),(5,0),[])[2],a)

    def test_steps_down_toward_a_trunk_seen_in_a_dip(self):
        # Rows and logs from a live run that paced along the edge until its budget ran out.
        w=WoodSearch()
        s=scan(-1067,70,245)
        s["survey"]["rows"]=["-??---v???-","-----?-??-?","?--..?-?v--","....p.-?v?-",".....p??v?-","......-?v?-",
                             "+++.p.?-?--","+#+p..p-v--","#+#ppp.?v-?","+p.p..-?v?v",".pp...?-vvv"]
        s["vision"]["hits"]=[dict(name="oak_log",position=[-1063,b,251]) for b in (72,69,68)]
        s["landscape"]["ledges"]=[[-1066,69,245]]
        w.observe(s)
        path,reason=w.choose_route(s,set(),elevation=True)
        self.assertEqual((path,reason),([(-1067,245),(-1066,245)],"a tree on another level"))
        # An unconfirmed step is not taken.
        s["landscape"]["ledges"]=[]
        self.assertNotEqual(w.choose_route(s,set(),elevation=True)[0],path)

    def test_height_change_limit_still_applies_to_seen_trees(self):
        w=WoodSearch()
        s=scan()
        s["survey"]["rows"][5]="......-...."
        s["vision"]["hits"]=[dict(name="oak_log",position=[4,62,0])]
        s["landscape"]["ledges"]=[[1,63,0]]
        w.observe(s)
        self.assertEqual(w.toward_tree(s),[(0,0),(1,0)])
        w.land.climbs=w.rules["climb_limit"]
        self.assertIsNone(w.toward_tree(s))

    def test_seen_tree_is_remembered_until_he_stands_beside_its_place(self):
        w=WoodSearch()
        s=scan()
        s["vision"]["hits"]=[dict(name="oak_log",position=[4,62,0])]
        w.observe(s)
        w.observe(scan(-3))
        self.assertEqual(w.trees,{(4,0):62})
        w.observe(scan(3))
        self.assertFalse(w.trees)


class ScoutTests(unittest.IsolatedAsyncioTestCase):
    async def test_checked_rise_requires_fresh_arrival(self):
        s=scan()
        s["landscape"]["ledges"]=[[1,65,0]]
        s["survey"]["rows"][5]="......+...."
        async def command(action,plan):
            if action=="resources":
                return True,[{},dict(dimension="overworld",state=dict(health=20)),dict(result=s)]
            self.assertEqual(action,"up")
            self.assertEqual(plan["direction"],"east")
            self.assertTrue(plan["daylightOnly"])
            return True,[{},dict(dimension="overworld",state=dict(health=20)),dict(result=dict(state=dict(health=20)))]
        task=Explore(command,lambda:((0,64,0),set()),search=WoodSearch(),limit=12)
        await task.step()
        self.assertEqual(task.move_action,"up")
        await task.step()
        with self.assertRaisesRegex(RuntimeError,"Arrival mismatch"):
            await task.step()

    async def test_pickaxe_from_two_remnants(self):
        stock={"sand":1,"crafting_table":2}
        x=0
        cuts=[]
        confirmations=[]
        table=None
        def state():
            return dict(health=20,position=[x+.5,64,.5],
                        inventory=[dict(name=k,count=v) for k,v in stock.items()])
        async def command(action,plan):
            nonlocal x,table,stock
            ready=dict(dimension="overworld",state=state())
            result={}
            if action=="inspect":
                result=dict(spot=[2,64,0],table=table,daylight=True)
            elif action=="resources":
                result=scan(x)
                if not cuts:
                    stump=dict(name="oak_log",position=[1,64,0],remnant=True)
                    result["logs"]=[stump]
                    result["vision"]["hits"]=[stump]
                    result["survey"]["rows"][5]="......?...."
                    result["confirmedLog"]=True
                elif len(cuts)==1:
                    result["overhead" if x==1 else "columns"]=[dict(name="oak_log",position=[1,68,0])]
            elif action=="navigate":
                self.assertEqual(tuple(plan["path"][-1]),(1,0))
                x=1
            elif action=="harvest":
                self.assertEqual(plan["expectedStock"],stock)
                self.assertTrue(plan["overhead" if cuts else "remnant"])
                cuts.append(plan["target"])
                stock["oak_log"]=stock.get("oak_log",0)+1
            elif action=="confirm-harvest":
                confirmations.append(plan["target"])
                result=dict(removed=True)
            else:
                self.assertIn(action,("place","craft"))
                self.assertEqual(plan["before"],stock)
                stock=plan["after"]
                if action=="place":
                    table=dict(position=plan["position"],reachable=True)
            return True,[{},ready,dict(result=result)]
        order=CraftOrder(command,None,1,"wooden_pickaxe")
        self.assertEqual(await order.execute(),State.SUCCEEDED)
        self.assertEqual(cuts,[[1,64,0],[1,68,0]])
        self.assertEqual(confirmations,cuts)
        self.assertEqual(stock,dict(sand=1,crafting_table=1,stick=2,oak_planks=3,wooden_pickaxe=1))

class CrownHistoryTests(unittest.TestCase):
    def test_return_for_live_check_then_retire_missing_crown(self):
        w = WoodSearch()
        old = scan(-224,63,162)
        old["clues"] = [dict(name="oak_log",position=[-219,67,163])]
        w.observe(old)
        now = scan(-237,63,164)
        w.origin = None
        w.observe(now)
        path, reason = w.choose_route(now,footprint(-232,164))
        self.assertGreater(path[-1][0],-237)
        self.assertIn("overhead",reason)
        self.assertFalse(w.candidates(old,{}))
        w.observe(dict(old,columns=[],overhead=[]))
        self.assertFalse(w.land.crowns)

    def test_return_across_levels_needs_a_live_ledge_and_clear_route(self):
        w = WoodSearch()
        w.land.crowns.add((-209,64,176))
        w.trail = [(-207,64,176),(-202,64,176),(-202,65,177)]
        top = scan(-202,65,177)
        top["survey"]["rows"][4] = ".....-....."
        w.observe(top)
        self.assertIsNone(w.return_leg(top,5))
        top["landscape"]["ledges"] = [[-202,64,176]]
        self.assertEqual(w.return_leg(top,5)[-1],(-202,176))
        low = scan(-202,64,176)
        w.observe(low)
        self.assertEqual(w.return_leg(low,5)[-1],(-207,176))
        low["survey"]["rows"][5] = "....!......"
        self.assertIsNone(w.return_leg(low,5))
