import hashlib
import unittest
from evaluation_policy import evaluate_policy

def fixture():
    ev={}
    def evidence(s):
        b=s.encode();h=hashlib.sha256(b).hexdigest();ev[h]=b;return h
    policy={'stages':{'transport':8,'certificate':10},'focus':'certificate','focus_reason':'higher user impact','focus_evidence_sha256':evidence('impact comparison'),'stop_reason':None,
            'improvements':{'fast':{'mechanism':'cache','points':70},'safe':{'mechanism':'strict parser','points':60}},
            'regressions':['integrity']}
    results=[dict(id='fast',passed=True,adopted=True,independently_verified=True,evidence_sha256=evidence('speed benchmark')),dict(id='safe',passed=True,adopted=True,independently_verified=True,evidence_sha256=evidence('parser test'))]
    regressions=[dict(id='integrity',passed=True,independently_verified=True,evidence_sha256=evidence('integrity test'))]
    loops=[dict(id=str(i),stage='certificate',outcome='accepted',independently_verified=True,evidence_sha256=evidence('loop'+str(i))) for i in range(5)]
    active=[dict(stage='certificate',start=0,end=1800,independently_verified=True,evidence_sha256=evidence('activity'))]
    return policy,results,regressions,loops,active,ev

class Tests(unittest.TestCase):
    def test_uncapped(self):
        r=evaluate_policy(*fixture());self.assertEqual(r['status'],'PASS');self.assertEqual(r['score'],130);self.assertEqual(r['focus_loops'],5)
    def test_duplicate_or_untested_no_credit(self):
        p,im,reg,loops,active,ev=fixture()
        im.append(im[0].copy())
        im[1]['passed']=False
        r=evaluate_policy(p,im,reg,loops,active,ev);self.assertEqual(r['score'],70)
        im[1]['passed']='true'
        r=evaluate_policy(p,im,reg,loops,active,ev);self.assertEqual(r['score'],70)
    def test_shared_mechanism_and_evidence_not_double_count(self):
        p,im,reg,loops,active,ev=fixture()
        p['improvements']['safe']['mechanism']='cache'
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['score'],70)
        p['improvements']['safe']['mechanism']='other';im[1]['evidence_sha256']=im[0]['evidence_sha256']
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['score'],70)
    def test_regressions_not_offset(self):
        p,im,reg,loops,active,ev=fixture()
        reg[0]['passed']=False
        r=evaluate_policy(p,im,reg,loops,active,ev);self.assertEqual(r['score'],130);self.assertEqual(r['status'],'BLOCKED')
    def test_time_union_and_focus(self):
        p,im,reg,loops,active,ev=fixture()
        loops=loops[:2]
        def proof(content):
            value=content.encode();digest=hashlib.sha256(value).hexdigest();ev[digest]=value;return digest
        active += [dict(stage='certificate',start=900,end=2700,independently_verified=True,evidence_sha256=proof('900 to 2700')),
                   dict(stage='transport',start=0,end=9999,independently_verified=True,evidence_sha256=proof('transport time'))]
        r=evaluate_policy(p,im,reg,loops,active,ev);self.assertEqual(r['focus_seconds'],2700);self.assertEqual(r['status'],'BLOCKED')
        active.append(dict(stage='certificate',start=2700,end=3600,independently_verified=True,evidence_sha256=proof('2700 to 3600')))
        r=evaluate_policy(p,im,reg,loops,active,ev);self.assertEqual(r['focus_seconds'],3600);self.assertEqual(r['status'],'PASS')
    def test_conflicting_interval_evidence_reuse(self):
        p,im,reg,loops,active,ev=fixture();loops=loops[:2]
        self.assertEqual(evaluate_policy(p,im,reg,loops,active*2,ev)['focus_seconds'],1800)
        active.append(dict(active[0],start=1800,end=3600))
        result=evaluate_policy(p,im,reg,loops,active,ev)
        self.assertEqual(result['focus_seconds'],0)
        self.assertEqual(result['status'],'BLOCKED')

    def test_duplicate_loops_and_wrong_focus(self):
        p,im,reg,loops,active,ev=fixture();loops=[loops[0]]*6
        r=evaluate_policy(p,im,reg,loops,active,ev);self.assertEqual(r['focus_loops'],1);self.assertEqual(r['status'],'BLOCKED')
        p['focus']='transport'
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['status'],'BLOCKED')
    def test_adopted_independence_stop(self):
        p,im,reg,loops,active,ev=fixture()
        im[0]['adopted']=False;im[1]['independently_verified']=False
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['score'],0)
        p['stop_reason']='user'
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['status'],'STOPPED')
        p['stop_reason']='convenience'
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['status'],'BLOCKED')
    def test_evidence_integrity(self):
        p,im,reg,loops,active,ev=fixture();del ev[im[0]['evidence_sha256']]
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['score'],60)
        ev[reg[0]['evidence_sha256']]=b'altered'
        self.assertEqual(evaluate_policy(p,im,reg,loops,active,ev)['status'],'BLOCKED')
if __name__=='__main__':unittest.main()

class LoopConflictTests(unittest.TestCase):
    def test_conflicting_ids_digests_and_stage_permutations(self):
        import itertools
        p,im,reg,loops,active,ev=fixture()
        # Three conflicting rows share either id or digest: all excluded.
        a,b,c=loops[:3]
        rows=[a,dict(a,outcome='rejected'),dict(b,evidence_sha256=a['evidence_sha256']),c,
              dict(c,stage='transport')]
        for sample in itertools.permutations(rows):
            result=evaluate_policy(p,im,reg,list(sample),[],ev)
            self.assertEqual(result['focus_loops'],0)
            self.assertEqual(result['status'],'BLOCKED')
    def test_malformed_unverified_not_poisoning(self):
        p,im,reg,loops,active,ev=fixture()
        a=loops[0]
        rows=loops+[dict(a,independently_verified=False,outcome='rejected'),
                    dict(a,stage='unknown'),dict(a,evidence_sha256='f'*64),
                    dict(a,outcome='invalid'),a.copy()]
        r=evaluate_policy(p,im,reg,rows,active,ev)
        self.assertEqual(r['focus_loops'],5);self.assertEqual(r['status'],'PASS')
    def test_other_stage_digest_reuse(self):
        p,im,reg,loops,active,ev=fixture()
        rows=loops+[dict(loops[0],id='outside',stage='transport')]
        self.assertEqual(evaluate_policy(p,im,reg,rows,[],ev)['focus_loops'],4)
