import unittest,random
from hashlib import sha256
from auth_gate import _event_frames, _message, _canonical
from test_auth_gate import fixture,KEYS,ART,H
from auth_gate import sign_envelope,envelope_digest,audit_authenticated

def large_fixture(count):
    m=dict(run_id='r',workers=['A','B'],verifiers=['V'],criteria=['q'],candidate_worker='A')
    events=[];seq={};prior={}
    def emit(actor,i,kind,**fields):
        seq[actor]=seq.get(actor,0)+1
        e=sign_envelope(m,dict(id=i,actor=actor,run_id='r',kind=kind,**fields),seq[actor],prior.get(actor,'0'*64),KEYS[actor])
        prior[actor]=envelope_digest(e);events.append(e)
    emit('A','hA','hypothesis',text='A approach');emit('B','hB','hypothesis',text='B approach')
    for i in range((count-4)//4):
        emit('B','o'+str(i),'offer',fact='fact'+str(i),recipients=['A'],evidence_sha256='f'*64)
        emit('A','r'+str(i),'receipt',offer='o'+str(i))
        emit('A','d'+str(i),'disposition',receipt='r'+str(i),artifact_sha256=H,outcome='adopted',reason='verified')
        emit('V','v'+str(i),'verdict',disposition='d'+str(i),artifact_sha256=H,passed=True,evidence_sha256='f'*64)
    emit('A','c','candidate',artifact_sha256=H);emit('V','f','final_verify',candidate='c',artifact_sha256=H,checks={'q':True},evidence_sha256='f'*64)
    return m,events

class Tests(unittest.TestCase):
    def test_exact_bytes(self):
        m,env=fixture();mh=sha256(_canonical(m)).hexdigest()
        for e in env:
            event,seq,prev,mac,message,canonical=_event_frames(mh,e)
            self.assertEqual(canonical,_canonical(e));self.assertEqual(message,_message(mh,e['event'],e['sequence'],e['previous']))
            self.assertEqual(event,e['event']);self.assertIsNot(event,e['event'])
    def test_unicode_special_fields(self):
        m,e=fixture();x=e[0];x['event']['nest']={'日本語':["x\\\n",'"previous":"foo"',True,None,1.2,10**100]}
        mh=sha256(_canonical(m)).hexdigest()
        event,seq,prev,mac,message,canonical=_event_frames(mh,x)
        self.assertEqual(message,_message(mh,x['event'],seq,prev))
        self.assertEqual(canonical,_canonical(x))
    def test_depth_bound(self):
        m,e=fixture();x=e[0];mh=sha256(_canonical(m)).hexdigest()
        nested=None
        for i in range(31):nested=[nested]
        x['event']['nested']=nested
        # Standalone event depth is 32, but wrapped message depth is 33.
        _canonical(x['event'])
        with self.assertRaises(ValueError):_event_frames(mh,x)
    def test_invalid_values(self):
        m,e=fixture();mh=sha256(_canonical(m)).hexdigest()
        for x in [float('nan'),float('inf'),'\ud800',{1:'bad'},b'raw',10**2000]:
            modified=dict(e[0],event=dict(e[0]['event'],x=x))
            with self.assertRaises(ValueError):_event_frames(mh,modified)
    def test_big_valid(self):
        m,e=large_fixture(100)
        self.assertEqual(len(e),100)
        self.assertEqual(audit_authenticated(m,e,ART,KEYS)['status'],'PASS')
if __name__=='__main__':unittest.main()
