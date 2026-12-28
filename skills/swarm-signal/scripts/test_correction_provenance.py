import copy,hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
import failure_card_v2 as v2
import importlib.util
_spec=importlib.util.spec_from_file_location("legacy_failure",Path(__file__).resolve().parents[3]/"tools/failure-exchange/failure.py")
old=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(old)
from correction_provenance import audit,sign_record,sign_receipt,record_digest,parse_json
M=dict(run_id='synthetic-v27',workers=['A','B','C'],verifiers=['V'],criteria=['q'],candidate_worker='A')
K={a:hashlib.sha256(('dummy-'+a).encode()).digest() for a in M['workers']+M['verifiers']}
def h(b):return hashlib.sha256(b).hexdigest()
class Builder:
 def __init__(self):
  self.data=dict(version=1,manifest=copy.deepcopy(M),cards=[],records=[],receipts=[],blobs={})
  self.card=v2.public_card('python-structural-equality','nested-bool-number');self.data['cards']=[self.card]
 def blob(self,body):
  d=h(body);self.data['blobs'][d]=body.hex();return d
 def record(self,kind='PUBLISH',parent=None,revision=1,recipients=('B','C'),producer='A',scope=None,routes=None):
  prior=None if parent is None else record_digest(parent)
  before={} if parent is None else parent['record']['routes']
  routes=routes or {a:self.blob(f'route-{revision}-{a}'.encode()) for a in recipients}
  r=dict(version=1,producer=producer,scope=scope or self.card['scope'],revision=revision,kind=kind,prior_record_sha256=prior,prior_routes=before,routes=routes,card_id=None if kind=='RETRACT' else v2.digest(self.card),evidence_sha256=self.blob(f'evidence-{revision}'.encode()))
  e=sign_record(M,r,K[producer]);self.data['records'].append(e);return e
 def receipt(self,r,a,state='APPLIED',evidence=True):
  x=dict(version=1,recipient=a,record_sha256=record_digest(r),route_sha256=r['record']['routes'][a],state=state,evidence_sha256=self.blob(f'application-{a}-{r["record"]["revision"]}'.encode()) if evidence else None)
  e=sign_receipt(M,x,K[a]);self.data['receipts'].append(e);return e
def recipient(r,a):return next(x for x in r['recipients'] if x['recipient']==a)
class Tests(unittest.TestCase):
 def test_prior_routes_include_unacked(self):
  b=Builder();a=b.record();b.receipt(a,'B');c=b.record('RETRACT',a,2)
  x=audit(b.data,K);self.assertEqual(x['correction_obligations'],2);self.assertEqual(recipient(x,'C')['state'],'QUARANTINED');self.assertEqual(recipient(x,'B')['state'],'QUARANTINED')
  b.receipt(c,'B');x=audit(b.data,K);self.assertEqual(recipient(x,'B')['state'],'RETRACTED');self.assertEqual(recipient(x,'C')['state'],'QUARANTINED');self.assertFalse(recipient(x,'C')['application_claim_present'])
 def test_shrunk_route_and_wrong_scope_or_producer(self):
  for mode in ('shrink','scope','producer'):
   b=Builder();a=b.record()
   if mode=='shrink':b.record('RETRACT',a,2,recipients=('B',))
   elif mode=='scope':
    s=copy.deepcopy(b.card['scope']);s['conditions']['new']='x';b.record('RETRACT',a,2,scope=s)
   else:b.record('RETRACT',a,2,producer='B',recipients=('A','C'))
   with self.assertRaises(ValueError):audit(b.data,K)
 def test_out_of_order_pending_and_no_fabricated_ack(self):
  b=Builder();a=b.record();c=b.record('RETRACT',a,2);b.data['records']=[c];b.receipt(c,'B')
  r=audit(b.data,K);self.assertEqual(recipient(r,'B')['state'],'QUARANTINED');self.assertEqual(r['pending_prior_count'],1)
  b.data['records'].append(a);r=audit(b.data,K);self.assertEqual(r['pending_prior_count'],0);self.assertEqual(recipient(r,'B')['state'],'RETRACTED');self.assertEqual(recipient(r,'C')['state'],'QUARANTINED')
  self.assertEqual(r['out_of_order_count'],1);self.assertFalse(recipient(r,'B')['original_acknowledgement_claim_present'])
 def test_unresolved_evidence_and_ack_not_apply(self):
  b=Builder();a=b.record();b.receipt(a,'B');self.assertEqual(recipient(audit(b.data,K),'B')['state'],'CURRENT')
  c=b.record('RETRACT',a,2);b.receipt(c,'B','ACKNOWLEDGED',False)
  self.assertEqual(recipient(audit(b.data,K),'B')['state'],'QUARANTINED')
  b.receipt(c,'B');del b.data['blobs'][c['record']['evidence_sha256']]
  self.assertEqual(recipient(audit(b.data,K),'B')['state'],'QUARANTINED')
 def test_competing_signed_corrections_conflict(self):
  b=Builder();a=b.record();c=b.record('RETRACT',a,2);d=b.record('SUPERSEDE',a,2,routes={x:b.blob(f'branch-{x}'.encode()) for x in ('B','C')})
  x=audit(b.data,K);self.assertEqual(recipient(x,'B')['state'],'QUARANTINED');self.assertTrue(recipient(x,'B')['conflict']);self.assertFalse(x['automatic_stop_allowed'])
 def test_tamper_and_wrong_receipt_route(self):
  b=Builder();a=b.record();b.receipt(a,'B');b.data['records'][0]['record']['revision']=2
  with self.assertRaises(ValueError):audit(b.data,K)
  b=Builder();a=b.record();x=dict(version=1,recipient='B',record_sha256=record_digest(a),route_sha256=a['record']['routes']['C'],state='APPLIED',evidence_sha256=b.blob(b'proof'))
  b.data['receipts']=[sign_receipt(M,x,K['B'])]
  with self.assertRaises(ValueError):audit(b.data,K)
 def test_multiple_correction_order_required(self):
  b=Builder();a=b.record();c=b.record('SUPERSEDE',a,2);d=b.record('RETRACT',c,3);b.receipt(d,'B')
  self.assertEqual(recipient(audit(b.data,K),'B')['state'],'QUARANTINED')
  b.receipt(c,'B');self.assertEqual(recipient(audit(b.data,K),'B')['state'],'RETRACTED')
 def test_actual_legacy_synthetic_routes_all_preserved(self):
  profiles={a:dict(methods=['m'],versions=['v1'],conditions={'shape':'hard'}) for a in M['workers']}
  sender=old.Advisor(M['run_id'],profiles,{a:K[a] for a in M['workers']},{'V':K['V']},manifest=M,synthetic=True)
  report=dict(method='m',conditions={'shape':'hard'},observation='FAIL: old',repro_sha256=h(b'old synthetic'),artifact_version='v1',confidence='reproduced',warning=True,revision=1,supersedes=None)
  msg=sender.report('A',report,b'old synthetic');w=sender.witness('V',msg,b'old synthetic');wires=dict(sender.accept(msg,b'old synthetic',w,b'old synthetic'))
  self.assertEqual(set(wires),{'B','C'})
  for a,wire in wires.items():
   receiver=old.Advisor(M['run_id'],profiles,{k:K[k] for k in M['workers']},{'V':K['V']},manifest=M,local_lane=a,synthetic=True)
   old.decode_delivery(receiver,wire)
  b=Builder();routes={a:b.blob(wire) for a,wire in wires.items()};a=b.record(routes=routes);b.receipt(a,'B');c=b.record('RETRACT',a,2)
  r=audit(b.data,K);self.assertEqual(r['correction_obligations'],2);self.assertEqual(recipient(r,'C')['state'],'QUARANTINED');self.assertFalse(recipient(r,'C')['original_acknowledgement_claim_present'])
 def test_duplicate_and_cli(self):
  b=Builder();a=b.record();b.receipt(a,'B');b.data['records'].append(copy.deepcopy(a));b.data['receipts'].append(copy.deepcopy(b.data['receipts'][0]))
  r=audit(b.data,K);self.assertEqual((r['duplicate_records'],r['duplicate_receipts']),(1,1))
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'data.json';k=Path(d)/'keys.json';p.write_text(json.dumps(b.data));k.write_text(json.dumps({a:x.hex() for a,x in K.items()}));before=p.read_bytes()
   cmd=[sys.executable,'-B',str(Path(__file__).with_name('correction_provenance.py')),str(p),'--keys',str(k)]
   z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,0,z.stderr);self.assertEqual(json.loads(z.stdout),r);self.assertEqual(before,p.read_bytes())
   p.write_text('{"version":1,"version":1}');self.assertEqual(subprocess.run(cmd,capture_output=True).returncode,2)
 def test_cross_recipient_prior_route_swap_rejected(self):
  b=Builder();a=b.record();prior=a['record']['routes'];b.record('SUPERSEDE',a,2,routes={'B':prior['C'],'C':prior['B']})
  with self.assertRaises(ValueError):audit(b.data,K)
  # Even if predecessor is not supplied, signed prior route map cannot be
  # reused under another recipient. Normal missing-parent remains quarantine.
  b.data['records']=b.data['records'][1:]
  with self.assertRaises(ValueError):audit(b.data,K)
 def test_older_revision_route_reuse_rejected(self):
  b=Builder();a=b.record();c=b.record('SUPERSEDE',a,2);b.record('RETRACT',c,3,routes=dict(a['record']['routes']))
  with self.assertRaises(ValueError):audit(b.data,K)
if __name__=='__main__':unittest.main()
