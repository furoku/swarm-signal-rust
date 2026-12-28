import copy
import hashlib
import unittest

from completion_gate import audit_completion

ART = b'candidate'
SHA = hashlib.sha256(ART).hexdigest()
EVID = 'a' * 64

def fixture():
    manifest = dict(run_id='run', workers=['a','b','d'], verifiers=['v'], criteria=['correct','safe'], candidate_worker='b')
    def event(id,actor,kind,**extra):
        return dict(id=id,run_id='run',actor=actor,kind=kind,**extra)
    events = [
        event('h1','a','hypothesis',text='idea'),
        event('h2','b','hypothesis',text='another'),
        event('h3','d','hypothesis',text='third'),
        event('o1','a','offer',fact='f',evidence_sha256=EVID,recipients=['b','d']),
        event('r1','b','receipt',offer='o1'),
        event('r2','d','receipt',offer='o1'),
        event('d1','b','disposition',receipt='r1',artifact_sha256=SHA,outcome='adopted',reason='use'),
        event('d2','d','disposition',receipt='r2',artifact_sha256=EVID,outcome='rejected',reason='not useful'),
        event('v1','v','verdict',disposition='d1',artifact_sha256=SHA,passed=True,evidence_sha256=EVID),
        event('v2','v','verdict',disposition='d2',artifact_sha256=EVID,passed=True,evidence_sha256=EVID),
        event('c1','b','candidate',artifact_sha256=SHA),
        event('f1','v','final_verify',candidate='c1',artifact_sha256=SHA,checks={'correct':True,'safe':True},evidence_sha256=EVID),
    ]
    return manifest, events

class GateTests(unittest.TestCase):
    def test_valid(self):
        m,e = fixture()
        self.assertEqual(audit_completion(m,e,ART),dict(status='PASS',blockers=[],candidate_sha256=SHA))

    def blocked(self,m,e,art=ART):
        answer = audit_completion(m,e,art)
        self.assertEqual(answer['status'],'BLOCKED')
        self.assertTrue(answer['blockers'])
        self.assertTrue(all(isinstance(x,str) for x in answer['blockers']))

    def test_wrong_manifest(self):
        for key,value in [('run_id',[]),('run_id',' '),('workers',['a','a']),('workers',['a']),('verifiers',['b']),('criteria',['safe','safe']),('candidate_worker','v'),('extra',True),('workers',[{},'b']),('workers',('a','b')),('criteria',[])]:
            with self.subTest(key=key,value=value):
                m,e=fixture(); m[key]=value; self.blocked(m,e)

    def test_missing_events(self):
        for i in range(12):
            with self.subTest(index=i):
                m,e=fixture(); e.pop(i); self.blocked(m,e)
    
    def test_modified_events(self):
        modifications = [
            (0,'text',' '),(0,'text','x'*1001),(0,'actor','v'),(0,'run_id','other'),
            (0,'id','x'*201),(1,'actor','a'),(3,'fact',''),(3,'recipients',['a','b']),
            (3,'recipients',['b','b']),(3,'recipients',['d']),(3,'evidence_sha256','A'*64),
            (3,'recipients',['v']),(4,'actor','d'),(4,'offer','future'),(6,'receipt','r2'),
            (6,'artifact_sha256',EVID),(6,'outcome',True),(6,'reason',''),
            (8,'actor','a'),(8,'passed',1),(8,'passed',False),(8,'artifact_sha256',EVID),
            (10,'actor','a'),(10,'artifact_sha256',EVID),(11,'candidate','o1'),
            (11,'checks',{'correct':True,'safe':'true'}),(11,'checks',{'correct':True}),
            (11,'checks',{'correct':True,'safe':True,'extra':True}),
            (11,'checks',{'correct':True,'safe':False}),(11,'actor','b'),
            (11,'artifact_sha256',EVID),(11,'evidence_sha256','z'*64),
            (5,'extra',1),(10,'kind',{}),(0,'text','\ud800')
        ]
        for index,key,value in modifications:
            with self.subTest(index=index,key=key,value=repr(value)[:80]):
                m,e=fixture(); e[index][key]=value; self.blocked(m,e)
    
    def test_duplicate_and_order(self):
        for i,j in [(0,1),(3,2),(4,3),(6,4),(8,6),(10,8),(11,10)]:
            with self.subTest(i=i,j=j):
                m,e=fixture()
                if (i,j)==(0,1):
                    e[1]['id']=e[0]['id']
                else:
                    e[i],e[j]=e[j],e[i]
                self.blocked(m,e)
        for i in range(12):
            m,e=fixture(); e.insert(i,copy.deepcopy(e[i])); self.blocked(m,e)
        m,e=fixture(); e.append(dict(e[0],id='late')); self.blocked(m,e)

    def test_bounds_and_malformed(self):
        for art in [None,'abc',bytearray(b'x'),b'',b'x'*(1024*1024+1), b'wrong']:
            m,e=fixture(); self.blocked(m,e,art)
        m,e=fixture(); self.blocked(m, e*1000)
        for v in [None,{},'events',[None],[[]], [{1:'x'}]]:
            m,e=fixture(); self.blocked(m,v)
        self.blocked(None,fixture()[1])
    
    def test_nonvacuous_inbound(self):
        m,e=fixture()
        e[3]['actor']='b'; e[3]['recipients']=['a','d']
        e[4]['actor']='a'; e[6]['actor']='a'
        self.blocked(m,e)
    
    def test_no_private_values_in_blockers(self):
        m,e=fixture(); secret='could-be-secret-value'
        e[0]['actor']=secret
        self.assertNotIn(secret,str(audit_completion(m,e,ART)['blockers']))

if __name__=='__main__':
    unittest.main()
