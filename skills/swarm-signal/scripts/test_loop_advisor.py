import unittest,random
from unittest.mock import patch
from hashlib import sha256
from loop_advisor import advise

def fixture():
    ev={}
    def proof(s):
        b=s.encode();d=sha256(b).hexdigest();ev[d]=b;return d
    p=dict(goal_met=True,regressions_pass=True,focus_loops=5,focus_seconds=0,focus_stage='focus',
           goal_evidence_sha256=proof('goal'),focus_evidence_sha256=proof('effort'),
           unresolved_findings=0,window=2,min_rate_num=100,min_rate_den=1,stop_reason=None)
    def obs(i,seq,gain,seconds,stage='focus',accepted=True,verified=True):
        return dict(id=i,stage=stage,sequence=seq,accepted=accepted,independently_verified=verified,
                    incremental_gain_points=gain,active_seconds=seconds,evidence_sha256=proof('proof'+i))
    return p,ev,obs
class Tests(unittest.TestCase):
    def test_recent_sequence(self):
        p,e,o=fixture();rows=[o('a',1,10000,1),o('b',2,0,100),o('c',3,0,100)]
        r=advise(p,rows,e);self.assertEqual(r['status'],'READY_FOR_FINAL_CHECK');self.assertEqual((r['recent_n'],r['gain'],r['active_seconds']),(2,0,200))
        rows.reverse();self.assertEqual(r,advise(p,rows,e))
    def test_rejected_effort_threshold(self):
        p,e,o=fixture();rows=[o('a',1,1,18),o('b',2,99,18,accepted=False)]
        r=advise(p,rows,e);self.assertEqual(r['rate_num'],100);self.assertEqual(r['rate_den'],1);self.assertEqual(r['status'],'READY_FOR_FINAL_CHECK')
        rows[0]['incremental_gain_points']=2
        self.assertEqual(advise(p,rows,e)['status'],'CONTINUE')
    def test_required_goal_and_effort(self):
        for patch in [dict(goal_met=False),dict(regressions_pass=False),dict(unresolved_findings=1),dict(focus_loops=4,focus_seconds=3599)]:
            p,e,o=fixture();p.update(patch);self.assertEqual(advise(p,[],e)['status'],'CONTINUE')
        p,e,o=fixture();p.update(focus_loops=0,focus_seconds=3600)
        self.assertEqual(advise(p,[],e)['status'],'READY_FOR_FINAL_CHECK')
    def test_no_history_not_hurdle(self):
        p,e,o=fixture();self.assertEqual(advise(p,[],e)['status'],'READY_FOR_FINAL_CHECK')
        self.assertEqual(advise(p,[o('one',1,10**100,1)],e)['status'],'READY_FOR_FINAL_CHECK')
    def test_explicit_stop(self):
        for stop in ['safety','cost','user']:
            p,e,o=fixture();p['stop_reason']=stop;e.pop(p['goal_evidence_sha256'])
            self.assertEqual(advise(p,[],e)['status'],'STOPPED')
    def test_explicit_stop_no_optional_work(self):
        p,e,o=fixture();p['stop_reason']='cost';rows=[o('a',1,20,1)]
        with patch('loop_advisor._recent',side_effect=AssertionError('optional parsing after stop')), patch('loop_advisor.sha256',side_effect=AssertionError('hashing after stop')):
            r=advise(p,rows,e)
        self.assertEqual(r['status'],'STOPPED')
        self.assertEqual((r['recent_n'],r['gain'],r['active_seconds'],r['rate_num'],r['rate_den']),(0,0,0,None,None))
    def test_invalid_proof_and_policy(self):
        p,e,o=fixture();e[p['focus_evidence_sha256']]=b'wrong'
        self.assertEqual(advise(p,[],e)['status'],'NEEDS_EVIDENCE')
        p,e,o=fixture()
        for patch in [dict(min_rate_den=0),dict(goal_met=1),dict(window=101),dict(focus_loops=True)]:
            self.assertEqual(advise(dict(p,**patch),[],e)['status'],'NEEDS_EVIDENCE')
    def test_conflicting_id_digest_and_sequence(self):
        p,e,o=fixture();rows=[o('a',1,3,1),o('b',2,2,1),o('c',3,1,1),o('d',4,88,1)]
        rows.extend([dict(rows[0],stage='other'),dict(rows[1],id='other'),o('e',3,8,1)])
        r=advise(p,rows,e);self.assertEqual(r['recent_n'],1);self.assertEqual(r['gain'],88)
        random.Random(5).shuffle(rows);self.assertEqual(r,advise(p,rows,e))
    def test_invalid_observation_no_poison(self):
        p,e,o=fixture();row=o('a',1,10,10)
        rows=[row,dict(row),dict(row,accepted=False,independently_verified=False),dict(row,stage=[]),dict(row,sequence=True)]
        self.assertEqual(advise(p,rows,e)['recent_n'],1)
    def test_large_integer(self):
        p,e,o=fixture();rows=[o('a',1,10**150,7),o('b',2,0,4)]
        r=advise(p,rows,e);self.assertEqual(r['rate_num'],3600*10**150);self.assertEqual(r['rate_den'],11)
if __name__=='__main__':unittest.main()
