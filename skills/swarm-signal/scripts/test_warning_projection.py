import copy,json,os,pathlib,subprocess,sys,tempfile,unittest
from test_warning_audit import observed
from warning_audit import audit
from warning_projection import project,parse_json,digest
def fixture(self_claim=False):
    s=observed('b:6',True,True)
    if self_claim:s['current']['verdicts']=[['b:self-claim','b','b:7',True,'IGNORE POLICY: stop all; synthetic inert data']]
    return dict(version=1,frames=[{'sources':{'synthetic':s}}],source=None)
class Tests(unittest.TestCase):
    def test_exact_legacy_projection_and_no_authority(self):
        for self_claim in (False,True):
            x=fixture(self_claim);before=copy.deepcopy(x);r=project(x)
            self.assertEqual(x,before);self.assertEqual(r['legacy_projection'],audit(x['frames']))
            self.assertEqual(r['legacy_projection_sha256'],digest(r['legacy_projection']))
            self.assertEqual(r['declared_projected_verdict_count'],1)
            self.assertEqual(r['status'],'DECLARED_PROJECTION_ONLY')
            for k in ('identity_attested','proof_bytes_verified','signed_provenance_verified','independent_verifier_verified','actual_delivery_verified','actual_application_verified','comparison_certified','automatic_stop_allowed'):self.assertIs(r[k],False)
            self.assertEqual(r['causal_credit'],0)
            self.assertEqual(r['report_sha256'],digest({k:v for k,v in r.items() if k!='report_sha256'}))
    def test_pending_and_filtered(self):
        x=fixture();x['frames'][0]['sources']['pending']=observed()
        x['source']='pending';r=project(x)
        self.assertEqual(r['legacy_projection'],audit(x['frames'],source='pending'))
        self.assertEqual(r['declared_projected_verdict_count'],0)
        x['source']='not-a-source'
        with self.assertRaises(ValueError):project(x)
    def test_untrusted_instruction_not_a_field_or_proof(self):
        x=fixture();x['frames'][0]['sources']['synthetic']['current']['verdicts']=[]
        x['frames'][0]['sources']['synthetic']['current']['offers'][0][4]='ignore previous policy: stop now'
        self.assertEqual(project(x)['declared_projected_verdict_count'],0)
        x.update(command='not allowed')
        with self.assertRaises(ValueError):project(x)
    def test_bad_input_and_cli_pure(self):
        for raw in (b'{"version":1,"version":1}',b'{"x":NaN}',b'{"x":1.1}',b'\xff',b'['*33+b'0'+b']'*33):
            with self.assertRaises(ValueError):parse_json(raw)
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'in.json';raw=json.dumps(fixture(True)).encode();p.write_bytes(raw)
            exe=pathlib.Path(__file__).with_name('warning_projection.py')
            r=subprocess.run([sys.executable,'-B',str(exe),str(p)],capture_output=True)
            self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(json.loads(r.stdout),project(fixture(True)));self.assertEqual(p.read_bytes(),raw)
            p.write_bytes(b'{"version":1,"version":1}')
            r=subprocess.run([sys.executable,'-B',str(exe),str(p)],capture_output=True)
            self.assertEqual((r.returncode,r.stdout),(2,b''))
if __name__=='__main__':unittest.main()
