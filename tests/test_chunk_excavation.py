import unittest
from minecraft_agent_core.world_map import Level, merge_chunk
from minecraft_agent_core.stone_search import chunk_route
from minecraft_interface.player import verify

class ChunkExcavationTests(unittest.TestCase):
    def test_negative_chunk_alignment(self):
        level = Level()
        merge_chunk(level, {'origin':[-16,63,-32],'rows':['.'*16]*16},(-1,63,-17),'now')
        self.assertEqual(len(level.terrain),256)
        self.assertIn((-16,-32),level.terrain)
        self.assertIn((-1,-17),level.terrain)

    def test_chunk_route_longer_than_local(self):
        scan={'survey':{'center':[1,63,1],'rows':['.'*11]*11},'chunkSurvey':{'origin':[0,63,0],'rows':['.'*16]*16}}
        path=chunk_route(scan,set())
        self.assertTrue(2 <= len(path) <= 11)
        self.assertEqual(path[0],(1,1))

    def test_relocation_with_fully_known_terrain(self):
        from minecraft_agent_core.stone_search import relocation_route
        scan={'survey':{'center':[0,63,0],'rows':['.'*11]*11}}
        path=relocation_route(scan,{(0,0)})
        self.assertEqual(path[0],(0,0))
        self.assertNotEqual(path[-1],(0,0))
        self.assertLessEqual(len(path),11)

    def test_relocation_rejects_disconnected_cells(self):
        from minecraft_agent_core.stone_search import relocation_route
        rows=['#'*11]*11
        rows[5]='#####.##.##'
        self.assertIsNone(relocation_route({'survey':{'center':[0,63,0],'rows':rows}}, {(0,0)}))

    def test_interrupted_excavation_preserves_inventory(self):
        before={'position':[0.5,63,0.5],'health':20,'inventory':[]}
        after={'position':[0.5,59,4.5],'health':20,'inventory':[{'name':'cobblestone','count':1}]}
        events=[{'event':'login'},{'event':'ready','state':before},{'event':'end','result':{'state':after,'excavation':{'depth':4,'collected':1,'recovered':False}}}]
        self.assertTrue(verify({'action':'excavate','plan':{'maxDepth':5}},events))
        after['health']=19
        self.assertFalse(verify({'action':'excavate','plan':{'maxDepth':5}},events))
