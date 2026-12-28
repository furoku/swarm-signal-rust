import unittest
from completion_gate import Manifest,Invalid,Gate
class Bounds(unittest.TestCase):
    def test_manifest_bound(self):
        with self.assertRaises(Invalid):
            Manifest.parse(dict(run_id="r",workers=["w"+str(n) for n in range(10001)],verifiers=["v"],criteria=["c"],candidate_worker="w0"))
    def test_obligation_bound(self):
        workers=frozenset("w"+str(n) for n in range(3335))
        g=Gate(Manifest("r",workers,frozenset(["v"]),frozenset(["c"]),"w0"),"0"*64)
        g.hypotheses=set(workers)
        with self.assertRaises(Invalid):
            g.consume(dict(id="offer",run_id="r",actor="w1",kind="offer",fact="fact",evidence_sha256="0"*64,recipients=sorted(workers-{"w1"})))
        self.assertFalse(g.obligations)
