import unittest
import copy
from hashlib import sha256
from auth_gate import sign_envelope,envelope_digest,audit_authenticated

ART=b'candidate'; H=sha256(ART).hexdigest(); X='1'*64
KEYS={a:sha256(('test-key-'+a).encode()).digest() for a in ('A','B','V')}
def fixture():
    m=dict(run_id='r',workers=['A','B'],verifiers=['V'],criteria=['q'],candidate_worker='A')
    rows=[
        ('hA','A','hypothesis',dict(text='A approach')),
        ('hB','B','hypothesis',dict(text='B approach')),
        ('o','B','offer',dict(fact='fact',recipients=['A'],evidence_sha256=X)),
        ('r','A','receipt',dict(offer='o')),
        ('d','A','disposition',dict(receipt='r',artifact_sha256=H,outcome='adopted',reason='verified')),
        ('v','V','verdict',dict(disposition='d',artifact_sha256=H,evidence_sha256=X,passed=True)),
        ('c','A','candidate',dict(artifact_sha256=H)),
        ('f','V','final_verify',dict(candidate='c',artifact_sha256=H,evidence_sha256=X,checks={'q':True})),
    ]
    es=[dict(id=i,run_id='r',actor=a,kind=k,**fields) for i,a,k,fields in rows]
    prior={}; seq={}; env=[]
    for e in es:
        a=e['actor']; seq[a]=seq.get(a,0)+1
        p=sign_envelope(m,e,seq[a],prior.get(a,'0'*64),KEYS[a])
        prior[a]=envelope_digest(p);env.append(p)
    return m,env

class Tests(unittest.TestCase):
    def block(self,m,e,k=KEYS,a=ART):
        r=audit_authenticated(m,e,a,k);self.assertEqual(r['status'],'BLOCKED');self.assertTrue(r['blockers'])
        self.assertNotIn(str(KEYS['A']),str(r))
    def test_good(self):
        m,e=fixture();before=copy.deepcopy((m,e))
        self.assertEqual(audit_authenticated(m,e,ART,KEYS),dict(status='PASS',blockers=[],candidate_sha256=H))
        self.assertEqual((m,e),before)
    def test_mutations(self):
        for key,val in [('sequence',True),('sequence',2),('previous',X),('mac',X),('extra',True),('event',[]) ]:
            with self.subTest(key=key,val=val):
                m,e=fixture();e[0][key]=val;self.block(m,e)
        for field,val in [('text','tampered'),('run_id','wrong'),('actor','V'),('id','new')]:
            m,e=fixture();e[0]['event'][field]=val;self.block(m,e)
    def test_manifest(self):
        m,e=fixture();m['criteria'].append('density');self.block(m,e)
        for m in [None,[],{}, {'workers':['A',[]],'verifiers':['V']}]:
            self.block(m,e)
    def test_keys(self):
        m,e=fixture()
        for k in [{},dict(KEYS,A=b'bad'),dict(KEYS,A=KEYS['V']),dict(KEYS,V=KEYS['A']),dict(KEYS,X=b'x'*32),dict(KEYS,A=b'x'*32),None]:
            self.block(m,e,k)
    def test_missing_replays(self):
        m,e=fixture()
        for i in range(len(e)):
            self.block(m,e[:i]+e[i+1:])
            self.block(m,e[:i]+[e[i]]+e[i:])
        e[2],e[3]=e[3],e[2];self.block(m,e)
    def test_sign_rejects(self):
        m,e=fixture();x=e[0]['event']
        for seq in [True,0,-1,2**63,1.5]:
            with self.assertRaises(ValueError):sign_envelope(m,x,seq,'0'*64,KEYS['A'])
        for p in [None,'X'*64,'0']:
            with self.assertRaises(ValueError):sign_envelope(m,x,1,p,KEYS['A'])
        for key in [b'x',None,'y'*32,bytearray(KEYS['A'])]:
            with self.assertRaises(ValueError):sign_envelope(m,x,1,'0'*64,key)
        for x in [dict(x,text=float('nan')),dict(x,text='\ud800'),dict(x,other={1:'bad'}),dict(x,other=object())]:
            with self.assertRaises(ValueError):sign_envelope(m,x,1,'0'*64,KEYS['A'])
    def test_equivalent_hmac_keys(self):
        m,e=fixture()
        # Distinct bytes are equivalent HMAC key material after block normalization.
        k=dict(KEYS,A=b'x'*32,V=b'x'*32+b'\0')
        prev={}; seq={}; fresh=[]
        for envelope in e:
            event=envelope['event']; a=event['actor']; seq[a]=seq.get(a,0)+1
            signed=sign_envelope(m,event,seq[a],prev.get(a,'0'*64),k['A'] if a=='V' else k[a])
            fresh.append(signed);prev[a]=envelope_digest(signed)
        self.block(m,fresh,k)
        # Long key SHA-256 reduction is also equivalent to its digest.
        k=dict(KEYS,A=b'z'*65,V=sha256(b'z'*65).digest())
        prev={};seq={};fresh=[]
        for envelope in e:
            event=envelope['event'];a=event['actor'];seq[a]=seq.get(a,0)+1
            signed=sign_envelope(m,event,seq[a],prev.get(a,'0'*64),k['A'] if a=='V' else k[a])
            fresh.append(signed);prev[a]=envelope_digest(signed)
        self.block(m,fresh,k)
    def test_sign_zero_prior_after_first(self):
        m,e=fixture()
        with self.assertRaises(ValueError):
            sign_envelope(m,e[0]['event'],2,'0'*64,KEYS['A'])
    def test_sign_bad_manifest(self):
        m,e=fixture(); x=e[0]['event']
        for bad in [{},dict(m,workers=['A']),dict(m,criteria=['q','q']),dict(m,verifiers=['A'])]:
            with self.assertRaises(ValueError):sign_envelope(bad,x,1,'0'*64,KEYS['A'])
    def test_copy(self):
        m,e=fixture();x=e[-1]['event'];v=sign_envelope(m,x,1,'0'*64,KEYS['V'])
        x['checks']['q']=False
        self.assertIs(v['event']['checks']['q'],True)
    def test_digest(self):
        self.assertEqual(envelope_digest({'b':2,'a':1}),envelope_digest({'a':1,'b':2}))
        for invalid in [float('inf'),{'s':'\ud800'},{1:'bad'},object()]:
            with self.assertRaises(ValueError):envelope_digest(invalid)
    def test_tampered_chain_resigned(self):
        m,e=fixture()
        e[4]=sign_envelope(m,e[4]['event'],3,X,KEYS['A'])
        self.block(m,e)
if __name__=='__main__': unittest.main()
