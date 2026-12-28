import copy,hashlib,json,pathlib,subprocess,sys,tempfile,unittest
import warning_reconciliation as w
def fixture(n=4):
    evidence=b'public synthetic warning';h=w.sha(evidence)
    p=dict(version=1,run_sha256=w.sha(b'run'),expected=[dict(warning_id='warning',recipient=f'w{i}',scope_sha256=w.sha(b'scope'),evidence_sha256=h,clock_id='mono',deadline_ns=100) for i in range(n)])
    return dict(version=1,plan=p,plan_sha256=w.digest(p),observations=[],blobs={h:evidence.hex()}),{f'w{i}':hashlib.sha256(f'dummy-{i}'.encode()).digest() for i in range(n)}
def add(q,keys,i,kind='RECEIPT',t=90,clock='mono',tp='TRUSTED_MONOTONIC_DECLARED',provenance='SIGNED_RECIPIENT',blob=True):
    p=q['plan']['expected'][i]
    o=dict(version=1,plan_sha256=q['plan_sha256'],warning_id=p['warning_id'],recipient=p['recipient'],scope_sha256=p['scope_sha256'],evidence_sha256=p['evidence_sha256'],kind=kind,observed_ns=t,clock_id=clock,time_provenance=tp,provenance=provenance,observation_blob_sha256=None,reason=None if tp=='TRUSTED_MONOTONIC_DECLARED' and provenance!='UNKNOWN' else 'unknown or untrusted',mac=None)
    if blob:
        b=w.proof_bytes(o);o['observation_blob_sha256']=w.sha(b);q['blobs'][w.sha(b)]=b.hex()
    if provenance=='SIGNED_RECIPIENT':o['mac']=w.sign(o,keys[o['recipient']])
    q['observations'].append(o);return o
class Tests(unittest.TestCase):
    def audit(self,q,k):return w.audit(q,k,expected_plan_sha256=q['plan_sha256'])
    def test_exact_expected_scale_missing_and_late(self):
        for n in (4,20,50,100):
            q,k=fixture(n);add(q,k,0,t=100);add(q,k,1,t=101);add(q,k,2,t=None,clock=None,tp='UNKNOWN');add(q,k,0,kind='DELIVERY',provenance='TRUSTED_LOCAL_DECLARED')
            before=copy.deepcopy(q);r=self.audit(q,k);self.assertEqual(q,before);self.assertEqual(r['expected_pairs'],n)
            self.assertEqual(r['counts']['RECEIPT'],dict(MISSING=n-3,UNKNOWN=1,TIMELY_DECLARED=1,LATE_DECLARED=1,CONFLICT=0))
            self.assertEqual(r['counts']['DELIVERY']['MISSING'],n-1);self.assertEqual(r['counts']['DELIVERY']['TIMELY_DECLARED'],1)
            self.assertFalse(r['actual_delivery_verified']);self.assertFalse(r['automatic_stop_allowed'])
    def test_untrusted_wrong_clock_and_local_missing_bytes(self):
        q,k=fixture();add(q,k,0,t=12,tp='UNTRUSTED');add(q,k,1,t=12,clock='foreign')
        add(q,k,2,kind='DELIVERY',provenance='TRUSTED_LOCAL_DECLARED',blob=False)
        add(q,k,3,t=12,provenance='UNKNOWN')
        r=self.audit(q,k);self.assertEqual(r['counts']['RECEIPT']['UNKNOWN'],3);self.assertEqual(r['counts']['DELIVERY']['UNKNOWN'],1)
    def test_duplicate_and_conflict_preserve_denominator(self):
        q,k=fixture();o=add(q,k,0);q['observations'].append(copy.deepcopy(o));add(q,k,0,t=110)
        r=self.audit(q,k);self.assertEqual(r['duplicate_observations'],1);self.assertEqual(r['unique_observations'],2);self.assertEqual(r['counts']['RECEIPT']['CONFLICT'],1);self.assertEqual(r['counts']['RECEIPT']['TIMELY_DECLARED'],0)
    def test_scope_plan_signature_and_blob_fail_closed(self):
        q,k=fixture();add(q,k,0)
        for change in (lambda x:x['observations'][0].update(scope_sha256=w.sha(b'foreign')),lambda x:x['observations'][0].update(recipient='unknown'),lambda x:x['observations'][0].update(mac='1'*64),lambda x:x['blobs'].update({w.sha(b'unused'):'aa'}),lambda x:x['plan']['expected'].pop()):
            z=copy.deepcopy(q);change(z)
            with self.assertRaises(ValueError):self.audit(z,k)
        with self.assertRaises(ValueError):w.audit(q,k,expected_plan_sha256=w.sha(b'other plan'))
    def test_no_implicit_delivery_or_authority(self):
        q,k=fixture();add(q,k,0);r=self.audit(q,k)
        self.assertEqual(r['counts']['DELIVERY']['MISSING'],4)
        for x in ('caller_plan_authority_verified','actual_time_attested','actual_delivery_verified','actual_receipt_verified','identity_attested','comparison_certified','automatic_broadcast_allowed','automatic_stop_allowed'):self.assertFalse(r[x])
    def test_cli_pure(self):
        q,k=fixture();add(q,k,0)
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'in';keys=pathlib.Path(d)/'keys';raw=w.canonical(q);p.write_bytes(raw);keys.write_bytes(w.canonical({a:b.hex() for a,b in k.items()}))
            cmd=[sys.executable,'-B',str(pathlib.Path(__file__).with_name('warning_reconciliation.py')),str(p),'--keys',str(keys),'--plan-pin',q['plan_sha256']]
            r=subprocess.run(cmd,capture_output=True);self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(json.loads(r.stdout),self.audit(q,k));self.assertEqual(p.read_bytes(),raw)
            p.write_bytes(b'{"version":1,"version":1}');r=subprocess.run(cmd,capture_output=True);self.assertEqual((r.returncode,r.stdout),(2,b''))
if __name__=='__main__':unittest.main()
