import unittest, tempfile, subprocess, sys, json, os
from pathlib import Path
from hashlib import sha256
from copy import deepcopy
from auth_gate import sign_envelope,envelope_digest,_canonical
from journal_gate import Journal
from transport_gate import Server,Client
from certificate_gate import issue_certificate,verify_certificate

ART=b'candidate';H=sha256(ART).hexdigest()
EVID=b'actual evidence bytes';X=sha256(EVID).hexdigest();EV={X:EVID}
KEYS={a:sha256(('dummy-'+a).encode()).digest() for a in 'ABV'};VK=sha256(b'certificate dummy').digest()
M=dict(run_id='r',workers=['A','B'],verifiers=['V'],criteria=['q'],candidate_worker='A')
def fixture():
    data=[
        ('hA','A','hypothesis',dict(text='A')),('hB','B','hypothesis',dict(text='B')),
        ('o','B','offer',dict(fact='fact',recipients=['A'],evidence_sha256=X)),
        ('r','A','receipt',dict(offer='o')),
        ('d','A','disposition',dict(receipt='r',artifact_sha256=H,outcome='adopted',reason='checked')),
        ('v','V','verdict',dict(disposition='d',artifact_sha256=H,evidence_sha256=X,passed=True)),
        ('c','A','candidate',dict(artifact_sha256=H)),
        ('f','V','final_verify',dict(candidate='c',artifact_sha256=H,evidence_sha256=X,checks={'q':True}))]
    out=[];state={}
    for i,a,k,p in data:
        seq,prev=state.get(a,(0,'0'*64));e=sign_envelope(M,dict(id=i,actor=a,kind=k,run_id='r',**p),seq+1,prev,KEYS[a]);out.append(e);state[a]=(seq+1,envelope_digest(e))
    return out

class Tests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.dir=Path(self.t.name);self.path=self.dir/'j.db';self.j=Journal(self.path,M,KEYS);self.e=fixture()
        for e in self.e:self.assertEqual(self.j.append(e)['status'],'ACCEPTED')
    def tearDown(self):self.j.close();self.t.cleanup()
    def issue(self):return issue_certificate(self.j,ART,EV,VK)
    def test_pass(self):
        c=self.issue()
        self.assertEqual(verify_certificate(c,self.j,ART,EV,VK,'r'),dict(status='PASS',blockers=[],candidate_sha256=H))
        self.assertEqual(c,self.issue());self.assertEqual(c['event_count'],8)
        self.assertEqual(c['journal_sha256'],sha256(_canonical(self.e)).hexdigest())
    def test_wrong_evidence(self):
        for e in [{},{X:b'wrong'},{X:b''},{X:EVID,'f'*64:b'junk'},{X:bytearray(EVID)}]:
            with self.assertRaises(ValueError):issue_certificate(self.j,ART,e,VK)
        c=self.issue()
        self.assertEqual(verify_certificate(c,self.j,ART,{X:b'not'},VK,'r')['status'],'BLOCKED')
    def test_wrong_keys_runs_artifact(self):
        c=self.issue()
        for key in [KEYS['A'],KEYS['A']+b'\0',b'x'*32,b'']:
            self.assertEqual(verify_certificate(c,self.j,ART,EV,key,'r')['status'],'BLOCKED')
        for key in [KEYS['A'],KEYS['A']+b'\0']:
            with self.assertRaises(ValueError):issue_certificate(self.j,ART,EV,key)
        self.assertEqual(verify_certificate(c,self.j,b'other',EV,VK,'r')['status'],'BLOCKED')
        self.assertEqual(verify_certificate(c,self.j,ART,EV,VK,'wrong')['status'],'BLOCKED')
    def test_cert_type_fields(self):
        c=self.issue()
        for k,v in [('event_count',True),('event_count',8.0),('mac','0'*64),('version','1.4.0'),('run_id',[]),('artifact_sha256','f'*64),('extra','')]:
            self.assertEqual(verify_certificate(dict(c,**{k:v}),self.j,ART,EV,VK,'r')['status'],'BLOCKED')
    def test_pending_replay(self):
        c=self.issue()
        e=sign_envelope(M,dict(id='x',actor='A',run_id='r',kind='hypothesis',text='late'),6,'a'*64,KEYS['A'])
        self.assertEqual(self.j.append(e)['status'],'GAP')
        self.assertEqual(verify_certificate(c,self.j,ART,EV,VK,'r')['status'],'BLOCKED')
    def test_journal_tamper(self):
        c=self.issue()
        import sqlite3
        with sqlite3.connect(self.path) as db:db.execute("UPDATE records SET body=replace(body,'checked','tampered') WHERE eid='d'")
        self.assertEqual(verify_certificate(c,self.j,ART,EV,VK,'r')['status'],'BLOCKED')
    def cli_paths(self):
        d=self.dir
        (d/'manifest.json').write_bytes(_canonical(M));(d/'keys.json').write_bytes(_canonical({a:k.hex() for a,k in KEYS.items()}))
        (d/'verifier.txt').write_text(VK.hex());(d/'artifact').write_bytes(ART);(d/'ev').mkdir();(d/'ev'/X).write_bytes(EVID)
        return [ '--journal',str(self.path),'--manifest',str(d/'manifest.json'),'--keys',str(d/'keys.json'),'--verifier-key',str(d/'verifier.txt'),'--artifact',str(d/'artifact'),'--evidence-dir',str(d/'ev')]
    def cli(self,op,args,out=None):
        if out is None:out=self.dir/'cert.json'
        return subprocess.run([sys.executable,'certificate_gate.py',op,*args,'--certificate',str(out),*(['--expected-run','r'] if op=='verify' else [])],capture_output=True,timeout=10)
    def test_cli(self):
        args=self.cli_paths();r=self.cli('issue',args);self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout),{'status':'PASS'})
        c=self.dir/'cert.json';saved=c.read_bytes()
        self.assertEqual(self.cli('verify',args).returncode,0)
        r=self.cli('issue',args);self.assertNotEqual(r.returncode,0);self.assertEqual(c.read_bytes(),saved)
        self.assertEqual(json.loads(r.stdout),{'status':'BLOCKED'})
        (self.dir/'artifact').write_bytes(b'bad')
        self.assertNotEqual(self.cli('verify',args).returncode,0)
    def test_cli_alias_and_symlink(self):
        args=self.cli_paths();d=self.dir
        self.assertNotEqual(self.cli('issue',args,d/'artifact').returncode,0)
        self.assertEqual((d/'artifact').read_bytes(),ART)
        os.link(d/'keys.json',d/'alias')
        self.assertNotEqual(self.cli('issue',args,d/'alias').returncode,0)
        (d/'ev'/X).unlink();(d/'fake').write_bytes(EVID);(d/'ev'/X).symlink_to(d/'fake')
        self.assertNotEqual(self.cli('issue',args).returncode,0);self.assertFalse((d/'cert.json').exists())
    def test_cli_sidecar_and_evidence_dir(self):
        args=self.cli_paths()
        wal=Path(str(self.path)+'-wal')
        self.assertNotEqual(self.cli('issue',args,wal).returncode,0)
        self.assertFalse(wal.exists())
        self.assertNotEqual(self.cli('issue',args,self.dir/'ev'/'cert').returncode,0)
    def test_transport_cli(self):
        # Recreate journal through authenticated local transport with independent actor keys.
        p=self.dir/'transport.db';s=Server(p,M,KEYS);addr=s.start()
        try:
            for e in self.e:
                a=e['event']['actor'];self.assertEqual(Client(addr,M,a,KEYS[a]).append(e)['status'],'ACCEPTED')
            self.assertEqual(Client(addr,M,'B',KEYS['B']).events()['events'],self.e)
        finally:s.stop()
        self.path=p;args=self.cli_paths()
        self.assertEqual(self.cli('issue',args).returncode,0)
        self.assertEqual(self.cli('verify',args).returncode,0)
if __name__=='__main__':unittest.main()
