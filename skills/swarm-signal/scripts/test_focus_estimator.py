import unittest,random
from hashlib import sha256
from focus_estimator import rank_focus

def data():
    stages=[dict(id='alpha',impact_weight=1),dict(id='beta',impact_weight=2),dict(id='unknown',impact_weight=99)]
    ev={}
    def obs(i,stage,points,sec,accepted=True,verified=True):
        b=('proof'+i).encode();h=sha256(b).hexdigest();ev[h]=b
        return dict(id=i,stage=stage,accepted=accepted,independently_verified=verified,incremental_gain_points=points,active_seconds=sec,evidence_sha256=h)
    observations=[obs('a','alpha',100,100),obs('b','beta',50,50)]
    return stages,observations,ev,obs
class Tests(unittest.TestCase):
    def test_weighted(self):
        s,o,e,_=data();r=rank_focus(s,o,e)
        self.assertEqual(r['recommended_focus'],'beta')
        self.assertEqual(r['rank'][0],dict(stage_id='beta',gain=50,active_seconds=50,n=1,rate_num=7200,rate_den=1))
        self.assertEqual(r['rank'][-1]['rate_num'],None)
    def test_rejected_effort(self):
        s,o,e,obs=data();o.append(obs('c','beta',999,100,accepted=False))
        r=rank_focus(s,o,e);self.assertEqual(r['recommended_focus'],'alpha')
        b=next(x for x in r['rank'] if x['stage_id']=='beta')
        self.assertEqual((b['gain'],b['active_seconds'],b['n'],b['rate_num'],b['rate_den']),(50,150,2,2400,1))
    def test_exact_rational_and_huge_int(self):
        s,o,e,obs=data();s[0]['impact_weight']=10**100
        o[0]['incremental_gain_points']=10**100;o[0]['active_seconds']=7
        r=rank_focus(s,o,e);self.assertEqual(r['recommended_focus'],'alpha')
        self.assertEqual(r['rank'][0]['rate_num'],10**200*3600);self.assertEqual(r['rank'][0]['rate_den'],7)
    def test_tie_and_zero(self):
        s,o,e,obs=data();o[0]['incremental_gain_points']=200
        self.assertEqual(rank_focus(s,o,e)['recommended_focus'],'alpha')
        o[0]['incremental_gain_points']=o[1]['incremental_gain_points']=0
        r=rank_focus(s,o,e);self.assertEqual([x['stage_id'] for x in r['rank']],['alpha','beta','unknown'])
        self.assertEqual(r['rank'][0]['rate_num'],0)
    def test_conflicts_global(self):
        s,o,e,obs=data();o.append(dict(o[0],stage='unknown'))
        r=rank_focus(s,o,e);self.assertEqual(r['recommended_focus'],'beta')
        self.assertEqual(next(x for x in r['rank'] if x['stage_id']=='alpha')['n'],0)
        o.append(dict(o[1],id='new'))
        self.assertEqual(rank_focus(s,o,e)['status'],'NEEDS_EVIDENCE')
    def test_duplicate_invalid_no_poison(self):
        s,o,e,_=data();o.extend([dict(o[0]),dict(o[0],accepted=False,independently_verified=False),dict(o[0],stage=[]),dict(o[0],accepted='true')])
        self.assertEqual(next(x for x in rank_focus(s,o,e)['rank'] if x['stage_id']=='alpha')['n'],1)
    def test_evidence_tamper(self):
        s,o,e,_=data();e[o[1]['evidence_sha256']]=b'wrong'
        self.assertEqual(rank_focus(s,o,e)['recommended_focus'],'alpha')
    def test_missing(self):
        s,o,e,_=data();r=rank_focus(s,[],e)
        self.assertEqual(r['status'],'NEEDS_EVIDENCE');self.assertIsNone(r['recommended_focus'])
        self.assertEqual([x['stage_id'] for x in r['rank']],['alpha','beta','unknown'])
    def test_invalid_config(self):
        s,o,e,_=data()
        for bad in [[],[dict(id='a',impact_weight=True)],[dict(id='a',impact_weight=0)],s+s]:
            self.assertEqual(rank_focus(bad,o,e)['status'],'BLOCKED')
    def test_order(self):
        s,o,e,obs=data();o+= [obs('c','beta',50,100),dict(o[0],accepted=False)]
        r=rank_focus(s,o,e)
        random.Random(9).shuffle(o);s.reverse()
        self.assertEqual(r,rank_focus(s,o,e))
if __name__=='__main__':unittest.main()
