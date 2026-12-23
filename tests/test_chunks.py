import unittest
from minecraft_knowledge.chunks import ChunkPolicy, chunk, window, active_cells, chunk_records


class ChunkTests(unittest.TestCase):
    def test_negative_coordinates(self):
        self.assertEqual(chunk(-219, 163), (-14, 10))
        self.assertEqual(chunk(-1, -16), (-1, -1))

    def test_rings_and_shift(self):
        p = ChunkPolicy()
        a = window((0,0), p)
        self.assertEqual([list(a.values()).count(i) for i in range(3)], [1,8,16])
        self.assertEqual(len(a.keys() & window((16,0),p).keys()),20)
        self.assertEqual(len(window((0,0),ChunkPolicy(3))),49)

    def test_sparse_unknown(self):
        terrain = {(-1,0):'.', (0,0):'?', (100,0):'.'}
        self.assertEqual(active_cells(terrain,(0,0),ChunkPolicy()),{(-1,0):'.'})
        records = chunk_records(terrain,(0,0),ChunkPolicy())
        self.assertEqual(len(records),25)
        self.assertEqual(next(r for r in records if r['chunk']==[-1,0])['cells'],{'15,0':'.'})

    def test_invalid_policy(self):
        for args in [(0,0,1),(2,2,1),(9,0,1),(True,0,0)]:
            with self.assertRaises(ValueError):
                ChunkPolicy(*args)
