import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from auth_gate import sign_envelope,envelope_digest
from transport_gate import Server,Client
from test_transport_gate import M,KEYS,event
from append_observed import append_observed

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.server=Server(Path(self.tmp.name)/'journal.sqlite',M,KEYS)
        self.addr=self.server.start();self.addCleanup(self.server.stop)
        self.a=Client(self.addr,M,'A',KEYS['A'])
        self.b=Client(self.addr,M,'B',KEYS['B'])
        self.e=sign_envelope(M,event('A','hypothesis','hA',text='synthetic'),1,'0'*64,KEYS['A'])
    def check(self,actual,status,authenticated):
        self.assertEqual(actual,dict(status=status,authenticated_response=authenticated))
    def test_actual_lost_response_and_signed_rejection(self):
        self.check(append_observed(self.b,self.e),'REJECTED',True)
        self.assertEqual(self.a.events()['events'],[])
        with patch.object(self.server,'_signed',side_effect=ConnectionError('drop response')):
            self.check(append_observed(self.a,self.e),'UNKNOWN',False)
        self.assertEqual(self.b.events()['events'],[self.e])
        self.check(append_observed(self.a,self.e),'DUPLICATE',True)
        self.assertEqual(self.b.events()['events'],[self.e])
    def test_authenticated_accept_gap_and_duplicate(self):
        second=sign_envelope(M,event('A','offer','oA',fact='synthetic',recipients=['B'],evidence_sha256='f'*64),2,envelope_digest(self.e),KEYS['A'])
        self.check(append_observed(self.a,second),'GAP',True)
        self.check(append_observed(self.a,self.e),'ACCEPTED',True)
        self.check(append_observed(self.a,second),'ACCEPTED',True)
        self.check(append_observed(self.a,second),'DUPLICATE',True)
    def test_not_sent_preflight_and_connect(self):
        with patch('transport_gate.socket.create_connection') as connect:
            self.check(append_observed(self.a,[]),'LOCAL_NOT_SENT',False)
            self.check(append_observed(self.a,{'x':float('nan')}),'LOCAL_NOT_SENT',False)
            self.check(append_observed(self.a,{'x':'x'*(1024*1024)}),'LOCAL_NOT_SENT',False)
            self.check(append_observed(Client(('8.8.8.8',1),M,'A',KEYS['A']),self.e),'LOCAL_NOT_SENT',False)
            connect.assert_not_called()
        with patch('transport_gate.socket.create_connection',side_effect=ConnectionRefusedError):
            self.check(append_observed(self.a,self.e),'LOCAL_NOT_SENT',False)
        self.assertEqual(self.b.events()['events'],[])
    def test_wrong_key_and_bad_signed_response_remain_unknown(self):
        wrong=Client(self.addr,M,'A',b'x'*32)
        self.check(append_observed(wrong,self.e),'UNKNOWN',False)
        self.assertEqual(self.b.events()['events'],[])
        with patch.object(self.server,'_signed',return_value={'response':{'status':'ACCEPTED'},'mac':'0'*64}):
            self.check(append_observed(self.a,self.e),'UNKNOWN',False)
        self.assertEqual(self.b.events()['events'],[self.e])
    def test_legacy_unchanged(self):
        with patch.object(self.server,'_signed',side_effect=ConnectionError('drop response')):
            self.assertEqual(self.a.append(self.e),{'status':'REJECTED'})
        self.check(append_observed(self.a,self.e),'DUPLICATE',True)

if __name__=='__main__':unittest.main(verbosity=2)
