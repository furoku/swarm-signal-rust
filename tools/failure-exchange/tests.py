import unittest,tempfile,pathlib
from hashlib import sha256
from failure import *
def setup(n=8,*,lane=None,run='fixture',synthetic=True,criteria=None):
    lanes=[f'L{i}' for i in range(n)];keys={a:sha256(('synthetic-'+a).encode()).digest() for a in lanes}
    vs={'V':sha256(b'independent verifier').digest()}
    profiles={a:dict(methods=['m'+str(i%4)],versions=['v1'],conditions={'shape':'hard'}) for i,a in enumerate(lanes)}
    manifest=dict(run_id=run,workers=lanes,verifiers=['V'],criteria=criteria or ['q'],candidate_worker='L0')
    return Advisor(run,profiles,keys,vs,manifest=manifest,local_lane=lane,synthetic=synthetic)
def report(method='m0',obs='FAIL: singular',*,warning=False,rev=1,sup=None,version='v1',confidence='reproduced'):
    data=canonical(dict(method=method,version=version,result=obs,conditions={'shape':'hard'}))
    return dict(method=method,conditions={'shape':'hard'},observation=obs,repro_sha256=sha(data),artifact_version=version,confidence=confidence,warning=warning,revision=rev,supersedes=sup),data
class Tests(unittest.TestCase):
    def publish(self,a,r,d,*,producer='L0',verified=True):
        m=a.report(producer,r,d);w=a.witness('V',m,d) if verified else None
        return m,dict(a.accept(m,d,w,d if verified else None))
    def test_unverified_never_suppresses(self):
        a=setup();b=setup(lane='L4');r,d=report();m,x=self.publish(a,r,d,verified=False)
        self.assertEqual(list(x),['L4']);b.ingest_delivery(x['L4'])
        self.assertEqual(b.advise('L4','m0',r['conditions'],'v1'),'EXPLORE')
    def test_verified_exact_and_version(self):
        a=setup();b=setup(lane='L4');r,d=report();_,x=self.publish(a,r,d);b.ingest_delivery(x['L4'])
        self.assertEqual(b.advise('L4','m0',r['conditions'],'v1'),'AVOID_EXACT_REPEAT')
        self.assertEqual(b.advise('L4','m0',r['conditions'],'v2'),'EXPLORE')
        self.assertEqual(b.advise('L4','m0',{'shape':'other'},'v1'),'EXPLORE')
    def test_duplicate_and_rare_warning(self):
        a=setup();r,d=report();m,_=self.publish(a,r,d)
        self.assertEqual(a.accept(m,d,a.witness('V',m,d),d),[])
        r['warning']=True;_,x=self.publish(a,r,d,verified=False);self.assertEqual(len(x),7)
    def test_conflict_no_majority(self):
        a=setup();b=setup(lane='L4');r,d=report();_,x=self.publish(a,r,d);b.ingest_delivery(x['L4'])
        r2,d2=report(obs='PASS: converged');_,x2=self.publish(a,r2,d2,producer='L1');b.ingest_delivery(x2['L4'])
        self.assertEqual(b.advise('L4','m0',r['conditions'],'v1'),'CONFLICT_RETEST')
    def test_correction_revokes(self):
        a=setup();b=setup(lane='L4');r,d=report();_,x=self.publish(a,r,d);b.ingest_delivery(x['L4'])
        r2,d2=report(obs='PASS: corrected',rev=2,sup=identity(r));m2=a.report('L0',r2,d2)
        with self.assertRaises(Invalid):a.accept(m2,d2)
        self.assertEqual(b.advise('L4','m0',r['conditions'],'v1'),'AVOID_EXACT_REPEAT')
        _,x2=self.publish(a,r2,d2);b.ingest_delivery(x2['L4'])
        self.assertEqual(b.advise('L4','m0',r['conditions'],'v1'),'EXPLORE')
        b.ingest_delivery(x['L4']);self.assertEqual(b.advise('L4','m0',r['conditions'],'v1'),'EXPLORE')
    def test_correction_warning_new_and_reordered(self):
        a=setup();r,d=report();_,old=self.publish(a,r,d)
        r2,d2=report(obs='PASS: corrected',rev=2,sup=identity(r),warning=True);_,x=self.publish(a,r2,d2)
        self.assertEqual(len(x),7)
        for lane in ('L1','L4'):
            b=setup(lane=lane);self.assertEqual(b.ingest_delivery(x[lane]),{'status':'PENDING_PRIOR','warning':True})
            self.assertEqual(b.advise(lane,'m0',r['conditions'],'v1'),'CONFLICT_RETEST')
            if lane=='L4':
                b.ingest_delivery(old[lane]);self.assertEqual(b.advise(lane,'m0',r['conditions'],'v1'),'CONFLICT_RETEST')
                b.ingest_delivery(x[lane]);self.assertEqual(b.advise(lane,'m0',r['conditions'],'v1'),'EXPLORE')
    def test_tamper_and_unrelated_reproduction(self):
        a=setup();r,d=report();m=a.report('L0',r,d);w=a.witness('V',m,b'other')
        with self.assertRaises(Invalid):a.accept(m,d,w,b'other')
        m['report']['warning']=True
        with self.assertRaises(Invalid):a.accept(m,d)
    def test_wrong_recipient_unreceived_and_cross_run_manifest(self):
        a=setup();r,d=report();_,x=self.publish(a,r,d)
        b=setup(lane='L4');self.assertEqual(b.advise('L4','m0',r['conditions'],'v1'),'EXPLORE')
        b.ingest_delivery(x['L4'])
        with self.assertRaises(Invalid):b.advise('L1','m0',r['conditions'],'v1')
        with self.assertRaises(Invalid):setup(lane='L1').ingest_delivery(x['L4'])
        with self.assertRaises(Invalid):setup(lane='L4',run='other').ingest_delivery(x['L4'])
        with self.assertRaises(Invalid):setup(lane='L4',criteria=['other']).ingest_delivery(x['L4'])
        tamper=json.loads(x['L4']);tamper['route']['recipient']='L1'
        with self.assertRaises(Invalid):setup(lane='L1').ingest_delivery(canonical(tamper))
    def test_existing_offer_binding_exact_scope_and_run(self):
        from journal_gate import Journal
        from auth_gate import sign_envelope,envelope_digest
        a=setup(synthetic=False);b=setup(lane='L4',synthetic=False);r,d=report();m=a.report('L0',r,d);w=a.witness('V',m,d)
        with tempfile.TemporaryDirectory() as t:
            def make(path,manifest,recipients):
                j=Journal(path,manifest,dict(a.workers,**a.verifiers))
                h=sign_envelope(manifest,dict(id='h',actor='L0',run_id=manifest['run_id'],kind='hypothesis',text='independent'),1,'0'*64,a.workers['L0'])
                e=sign_envelope(manifest,dict(id='offer',actor='L0',run_id=manifest['run_id'],kind='offer',fact='failure evidence',recipients=recipients,evidence_sha256=sha(canonical(m))),2,envelope_digest(h),a.workers['L0'])
                j.append(h);j.append(e);return j
            j=make(pathlib.Path(t)/'j',a.manifest,['L4'])
            wrong=make(pathlib.Path(t)/'wrong',dict(a.manifest,run_id='wrong'),['L4'])
            scope=make(pathlib.Path(t)/'scope',a.manifest,['L1','L4'])
            self.assertIsNone(a.bind_existing_offer(wrong,m,['L4']));self.assertIsNone(a.bind_existing_offer(scope,m,['L4']))
            self.assertEqual(a.bind_existing_offer(j,m,['L4']),'offer')
            with self.assertRaises(Invalid):a.accept(m,d,w,d,journal=wrong)
            with self.assertRaises(Invalid):a.accept(m,d,w,d,journal=scope)
            x=dict(a.accept(m,d,w,d,journal=j));self.assertEqual(list(x),['L4'])
            with self.assertRaises(Invalid):b.ingest_delivery(x['L4'],journal=wrong)
            with self.assertRaises(Invalid):b.ingest_delivery(x['L4'],journal=scope)
            b.ingest_delivery(x['L4'],journal=j);self.assertEqual(b.advise('L4','m0',r['conditions'],'v1'),'AVOID_EXACT_REPEAT')
            self.assertEqual(j.audit(b'art')['status'],'BLOCKED')
            for obj in (j,wrong,scope):obj.close()
if __name__=='__main__':unittest.main()
