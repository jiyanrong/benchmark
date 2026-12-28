import csv
import struct
import tempfile
import unittest
from pathlib import Path
from benchmark import ENGINES, grid, memory, metrics, passed, prepare, query, evaluate
from build import build


class Fair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.home = Path(cls.tmp.name)
        cls.workers = build(cls.home/'bin')
        cls.stream = cls.home/'stream'

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_threshold(self):
        r = metrics({0,1}, {0:200,1:199,2:201}, 200)
        self.assertEqual((r['tp'],r['fp'],r['fn']), (1,1,1))
        self.assertTrue(passed(r,50))
        self.assertFalse(passed(r,70))
        self.assertEqual(metrics({0},{},1)['precision'],0)
        self.assertIsNone(metrics(set(),{1:2},1)['recall'])
        self.assertFalse(passed(metrics(set(),{},1),50))

    def test_bad_records(self):
        for data in (b'', b'x'*14):
            with self.assertRaises(ValueError):
                prepare(data,self.stream)

    def test_model(self):
        self.assertEqual(memory('HeavyLocker',9,7),(432,2,16))
        self.assertEqual(memory('SpaceSaving',3),(24,198,8))
        self.assertEqual(memory('ElasticSketch',1,256),(56,260,4))
        self.assertEqual(memory('CMHeap',4,3,5),(92,72,24))
        for cap in (1,55,101,256,512,8192,65536):
            for cfg in grid(cap):
                self.assertLessEqual(sum(memory(*cfg)),cap)
                self.assertGreater(cfg[1],0)
                self.assertGreaterEqual(min(cfg[2:]),0)

    def test_exact_and_replay(self):
        keys = [0,0xffffffff,0x80000000,0,0xffffffff,0]
        data = b''.join(struct.pack('<I9s',x,bytes([i])*9) for i,x in enumerate(keys))
        counts=prepare(data,self.stream)
        self.assertEqual(counts,{0:3,0xffffffff:2,0x80000000:1})
        for cfg in grid(8192,True):
            with self.subTest(name=cfg[0]):
                first=query(self.workers,self.stream,cfg,13,1)
                self.assertEqual(first[0],counts)
                self.assertEqual(first,query(self.workers,self.stream,cfg,13,1))

    def test_collisions(self):
        # Exactly one SpaceSaving slot. The new key inherits the previous count.
        self.stream.write_bytes(struct.pack('<IIII',1,1,1,2))
        result,_=query(self.workers,self.stream,('SpaceSaving',1,0,0),13,1)
        self.assertEqual(result,{2:4})
        # StableSketch: S=V=70000 forces a denominator above 32 bits.
        self.stream.write_bytes(struct.pack('<I',1)*70000+struct.pack('<I',2))
        result,_=query(self.workers,self.stream,('StableSketch',1,1,0),13,1)
        self.assertIn(result[1],(69999,70000))

    def test_summary(self):
        path=self.home/'small.dat'
        path.write_bytes(struct.pack('<I9x',123)*10001)
        info=evaluate(path,self.stream,self.workers,sorted(grid(1024,True)),[13,37,101],self.home)
        self.assertEqual(info['observations'],84)
        with (self.home/'small_summary.csv').open() as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(rows),84)
        self.assertEqual({r['algorithm'] for r in rows},set(ENGINES))
        self.assertTrue(all(r['status']=='PASS' for r in rows))
        self.assertEqual({int(r['threshold']) for r in rows},{2,3,6,11})
        best=min(int(r['logical_B']) for r in rows)
        self.assertTrue(all(int(r['best_in_grid'])==(int(r['logical_B'])==best) for r in rows))


if __name__=='__main__':
    unittest.main(verbosity=2)
