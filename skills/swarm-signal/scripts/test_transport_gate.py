from unittest.mock import patch
import unittest, tempfile, socket, json, multiprocessing as mp, time, hmac, threading
from pathlib import Path
from hashlib import sha256
from auth_gate import sign_envelope,envelope_digest,_canonical
from transport_gate import Server,Client
from journal_gate import Journal
ART=b'candidate';H=sha256(ART).hexdigest();X='f'*64
M=dict(run_id='r',workers=['A','B'],verifiers=['V'],criteria=['q'],candidate_worker='A')
KEYS={a:sha256(('dummy-'+a).encode()).digest() for a in 'ABV'}
def event(actor,kind,id,**fields):
    return dict(actor=actor,kind=kind,id=id,run_id='r',**fields)
def proc(address,actor,key,out):
    c=Client(address,M,actor,key);seq=0;prev='0'*64
    def emit(kind,id,**fields):
        nonlocal seq,prev
        seq+=1;s=sign_envelope(M,event(actor,kind,id,**fields),seq,prev,key)
        sent_time=time.monotonic_ns();assert c.append(s)['status']=='ACCEPTED', (actor,id)
        prev=envelope_digest(s);out.put((actor,'send',id,sent_time,prev))
    def wait(id):
        cutoff=time.monotonic()+8
        while time.monotonic()<cutoff:
            result=c.events()
            assert result['status']=='OK'
            for e in result['events']:
                if e['event']['id']==id:
                    out.put((actor,'receive',id,time.monotonic_ns(),envelope_digest(e)));return
            time.sleep(.03)
        raise RuntimeError('timeout '+id)
    try:
        if actor in 'AB':
            other='B' if actor=='A' else 'A'
            emit('hypothesis','h'+actor,text='independent '+actor);wait('h'+other)
            emit('offer','o'+actor,fact='f'+actor,recipients=[other],evidence_sha256=X)
            wait('o'+other);emit('receipt','r'+actor,offer='o'+other)
            emit('disposition','d'+actor,receipt='r'+actor,artifact_sha256=H if actor=='A' else X,outcome='adopted',reason='observed')
            wait('v'+actor)
            if actor=='A':
                wait('vB');emit('candidate','c',artifact_sha256=H);wait('f')
        else:
            for a in 'AB':
                wait('d'+a);emit('verdict','v'+a,disposition='d'+a,artifact_sha256=H if a=='A' else X,passed=True,evidence_sha256=X)
            wait('c');emit('final_verify','f',candidate='c',artifact_sha256=H,checks={'q':True},evidence_sha256=X)
        out.put((actor,'done'))
    except Exception as exc:
        out.put((actor,'error',str(exc)))
        raise

class Tests(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory();self.path=Path(self.dir.name)/'j.db'
        self.s=Server(self.path,M,KEYS);self.addr=self.s.start()
        self.a=Client(self.addr,M,'A',KEYS['A']);self.b=Client(self.addr,M,'B',KEYS['B'])
        self.e=sign_envelope(M,event('A','hypothesis','hA',text='hello'),1,'0'*64,KEYS['A'])
    def tearDown(self):self.s.stop();self.dir.cleanup()
    def test_live_roundtrip(self):
        self.assertEqual(self.addr[0],'127.0.0.1')
        self.assertEqual(self.a.append(self.e)['status'],'ACCEPTED')
        self.assertEqual(self.a.append(self.e)['status'],'DUPLICATE')
        self.assertEqual(self.b.events(),{'status':'OK','events':[self.e],'cursor':1})
        self.assertEqual(self.b.events(1),{'status':'OK','events':[],'cursor':1})
    def test_three_real_processes(self):
        ctx=mp.get_context('spawn');out=ctx.Queue()
        ps=[ctx.Process(target=proc,args=(self.addr,a,KEYS[a],out)) for a in 'ABV']
        for p in ps:p.start()
        for p in ps:p.join(12)
        for p in ps:
            if p.is_alive():p.terminate();p.join(2)
            self.assertEqual(p.exitcode,0)
        records=[]
        while not out.empty():records.append(out.get(timeout=1))
        self.assertEqual(sum(r[1]=='done' for r in records),3)
        for a,other in [('A','B'),('B','A')]:
            rec=next(r for r in records if r[:3]==(a,'receive','o'+other))
            sent=next(r for r in records if r[:3]==(other,'send','o'+other))
            disp=next(r for r in records if r[:3]==(a,'send','d'+a))
            self.assertLessEqual(sent[3],rec[3]);self.assertLess(rec[3],disp[3]);self.assertEqual(rec[4],sent[4])
        j=Journal(self.path,M,KEYS);self.assertEqual(j.audit(ART)['status'],'PASS');j.close()
        print('Live process evidence:', json.dumps(records))
    def test_wrong_and_impersonation(self):
        wrong=Client(self.addr,M,'A',b'x'*32)
        self.assertEqual(wrong.events()['status'],'REJECTED')
        self.assertEqual(self.b.append(self.e)['status'],'REJECTED')
        self.assertEqual(self.a.events()['events'],[])
    def test_paging_and_types(self):
        self.a.append(self.e)
        for cursor,limit in [(-1,100),(2,1),(False,1),(0,True),(0,101),(0,0)]:
            self.assertEqual(self.a.events(cursor,limit)['status'],'REJECTED')
        self.assertEqual(self.a.events(0,1)['cursor'],1)
    def test_gap_reconnect(self):
        e2=sign_envelope(M,event('A','offer','oA',fact='fact',recipients=['B'],evidence_sha256=X),2,envelope_digest(self.e),KEYS['A'])
        self.assertEqual(self.a.append(e2)['status'],'GAP')
        self.assertEqual(self.a.events()['events'],[])
        self.assertEqual(self.a.append(self.e)['status'],'ACCEPTED')
        self.assertEqual(self.a.append(e2)['status'],'ACCEPTED')
    def raw(self, payload=None):
        s=socket.create_connection(self.addr,timeout=2);f=s.makefile('rb')
        challenge=json.loads(f.readline());return s,f,challenge['challenge']
    def test_raw_replay_and_invalid(self):
        s,f,ch=self.raw();req={'op':'events','cursor':0,'limit':1}
        msg=dict(domain='swarm-signal/transport/request/v1',manifest_sha256=sha256(_canonical(M)).hexdigest(),actor='A',challenge=ch,request=req)
        body=dict(actor='A',challenge=ch,request=req,mac=hmac.new(KEYS['A'],_canonical(msg),sha256).hexdigest())
        data=_canonical(body)+b'\n';s.sendall(data);self.assertTrue(f.readline());f.close();s.close()
        for payload in [data,b'{"x":1,"x":2}\n',b'{"x":NaN}\n',b'x'*(1024*1024+1)+b'\n']:
            s,f,_=self.raw()
            try:
                s.sendall(payload);self.assertEqual(f.readline(),b'')
            except (ConnectionError,OSError):pass
            finally:f.close();s.close()
    def test_mutable_address(self):
        addr=list(self.addr);c=Client(addr,M,'A',KEYS['A'])
        addr[0]='example.invalid'
        self.assertEqual(c.events()['status'],'OK')
        c.address=('example.invalid',1234)
        with patch('socket.create_connection') as connect:
            self.assertEqual(c.events()['status'],'REJECTED');connect.assert_not_called()
    def test_total_client_deadline(self):
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(1)
        addr=listener.getsockname();challenge='1'*64
        def delayed():
            try:
                with listener.accept()[0] as conn:
                    time.sleep(.20)
                    conn.sendall(_canonical({'challenge':challenge})+b'\n')
                    with conn.makefile('rb') as f: f.readline()
                    time.sleep(.20)
                    response={'status':'OK','events':[],'cursor':0}
                    msg=dict(domain='swarm-signal/transport/response/v1',manifest_sha256=sha256(_canonical(M)).hexdigest(),actor='A',challenge=challenge,response=response)
                    conn.sendall(_canonical({'response':response,'mac':hmac.new(KEYS['A'],_canonical(msg),sha256).hexdigest()})+b'\n')
            except OSError:pass
            finally:listener.close()
        t=threading.Thread(target=delayed);t.start()
        try:
            start=time.monotonic()
            self.assertEqual(Client(addr,M,'A',KEYS['A'],timeout=.30).events()['status'],'REJECTED')
            self.assertLess(time.monotonic()-start,.39)
        finally:t.join(2)
    def test_slow_trickle_deadline(self):
        s,f,_=self.raw();start=time.monotonic()
        try:
            for _ in range(6):
                try:s.sendall(b' ');time.sleep(.4)
                except OSError:break
            try:self.assertEqual(f.readline(),b'')
            except ConnectionResetError:pass  # closure can reset unread input
            self.assertLess(time.monotonic()-start,3.3)
        finally:f.close();s.close()
    def test_stop(self):
        s,f,_=self.raw();start=time.monotonic();self.s.stop()
        self.assertLess(time.monotonic()-start,6)
        f.close();s.close()
if __name__=='__main__':unittest.main()
