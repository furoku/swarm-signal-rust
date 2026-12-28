import unittest, random, itertools, time
from evaluation_policy import evaluate_policy
from test_evaluation_policy import fixture
from hashlib import sha256

def graph_eval(edges):
    p,_,reg,loops,active,ev=fixture()
    p['improvements']={};rows=[]
    for i,m,d,w in edges:
        b=('digest:'+d).encode();h=sha256(b).hexdigest();ev[h]=b
        p['improvements'][i]={'mechanism':m,'points':w}
        rows.append(dict(id=i,passed=True,adopted=True,independently_verified=True,evidence_sha256=h))
    return evaluate_policy(p,rows,reg,loops,active,ev)

def brute(edges):
    best=0
    for bits in range(1<<len(edges)):
        selected=[e for i,e in enumerate(edges) if bits>>i&1]
        if len({e[1] for e in selected})==len(selected)==len({e[2] for e in selected}):
            best=max(best,sum(e[3] for e in selected))
    return best

class Tests(unittest.TestCase):
    def test_counterexample(self):
        edges=[('a','m1','e1',10),('b','m1','e2',9),('c','m2','e1',9)]
        r=graph_eval(edges);self.assertEqual(r['score'],18);self.assertEqual(set(r['credited']),{'b','c'})
    def test_max_weight_not_cardinality(self):
        edges=[('a','m1','e1',100),('b','m1','e2',1),('c','m2','e1',1)]
        self.assertEqual(graph_eval(edges)['score'],100)
    def test_cycle_parallel_ties(self):
        edges=[('a','m1','e1',5),('b','m1','e2',5),('c','m2','e1',5),('d','m2','e2',5),('e','m2','e2',5)]
        r=graph_eval(edges);self.assertEqual(r['score'],10)
        self.assertEqual(r['credited'],graph_eval(edges[::-1])['credited'])
    def test_random_brute(self):
        rng=random.Random(214)
        for t in range(100):
            edges=[(str(i),'m'+str(rng.randrange(4)),'e'+str(rng.randrange(4)),rng.randrange(1,50)) for i in range(rng.randrange(1,11))]
            self.assertEqual(graph_eval(edges)['score'],brute(edges),edges)
    def test_empty_large_points(self):
        self.assertEqual(graph_eval([])['score'],0)
        self.assertEqual(graph_eval([('a','m','e',2**63-1),('b','n','f',2**63-1)])['score'],2*(2**63-1))
    def test_large_sparse(self):
        # 9,900 uniquely witnessed candidate edges in a single sparse path.
        # Evidence dict cap is 10k including fixed fixture evidence.
        n=9900
        edges=[(str(i),'m'+str((i+1)//2),'e'+str(i//2),1+(i%3)) for i in range(n)]
        start=time.perf_counter();r=graph_eval(edges);elapsed=time.perf_counter()-start
        # Path optimum by weighted independent set recurrence.
        a=b=0
        for e in edges:a,b=b,max(b,a+e[3])
        self.assertEqual(r['score'],b)
        print(f'Sparse {n} edges path optimum={b} total={elapsed:.6f}s')
if __name__=='__main__':unittest.main()
