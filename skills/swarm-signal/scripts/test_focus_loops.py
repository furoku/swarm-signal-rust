import unittest,itertools,random,time
from hashlib import sha256
from evaluation_policy import evaluate_policy
from test_evaluation_policy import fixture

def case():
    p,im,reg,loops,active,ev=fixture();active=[]
    return p,im,reg,loops,active,ev

class Tests(unittest.TestCase):
    def test_conflicting_id(self):
        p,im,reg,loops,active,ev=case()
        loops.append(dict(loops[0],outcome='rejected'))
        r=evaluate_policy(p,im,reg,loops,active,ev)
        self.assertEqual(r['focus_loops'],4);self.assertEqual(r['status'],'BLOCKED')
    def test_conflicting_digest(self):
        p,im,reg,loops,active,ev=case()
        loops.append(dict(loops[0],id='new'))
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['focus_loops'],4)
    def test_other_stage_conflict(self):
        for mode in ('id','digest','both'):
            p,im,reg,loops,active,ev=case()
            conflict=dict(loops[0],stage='transport')
            if mode=='id':
                b=b'other proof';d=sha256(b).hexdigest();ev[d]=b;conflict['evidence_sha256']=d
            elif mode=='digest':conflict['id']='new'
            loops.append(conflict)
            self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['focus_loops'],4)
    def test_bad_rows_no_poison(self):
        p,im,reg,loops,active,ev=case()
        loops.extend([dict(loops[0],outcome='rejected',independently_verified=False),
                      dict(loops[0],stage='unregistered'),
                      dict(loops[0],stage='transport',evidence_sha256='0'*64),
                      dict(loops[0],stage=[]),dict(loops[0],outcome='bad')])
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['focus_loops'],5)
    def test_exact_replay(self):
        p,im,reg,loops,active,ev=case()
        loops.append(dict(loops[0]))
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['focus_loops'],5)
    def test_permutations(self):
        p,im,reg,loops,active,ev=case()
        loops=loops[:3]
        loops.extend([dict(loops[0],stage='transport'),dict(loops[1],id='new')])
        for perm in itertools.permutations(loops):
            self.assertEqual(evaluate_policy(p,im,reg,list(perm),active,ev)['focus_loops'],1)
    def test_scale(self):
        p,im,reg,_,active,ev=case()
        loops=[]
        for i in range(9990):
            b=('bench'+str(i)).encode();d=sha256(b).hexdigest();ev[d]=b
            loops.append(dict(id=str(i),stage='certificate',outcome='accepted',independently_verified=True,evidence_sha256=d))
        loops.extend(dict(loops[i],outcome='rejected') for i in range(10))
        # fixture evidence has 10 entries; total remains within input bound.
        start=time.perf_counter();r=evaluate_policy(p,im,reg,loops,active,ev);elapsed=time.perf_counter()-start
        self.assertEqual(r['focus_loops'],9980)
        random.Random(45).shuffle(loops)
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['focus_loops'],9980)
        print(f'10k loop rows {elapsed:.6f}s, 9980 unconflicted')
if __name__=='__main__':unittest.main()
