import copy,json,subprocess,sys,tempfile,unittest
from pathlib import Path
import failure_link_audit as v24
from test_failure_link_audit import Builder,KEYS,public_card,generic
from contribution_attribution import attribute,parse_json
def fixture():
 b=Builder();c=public_card();art=b.blob(b'declared candidate artifact')
 # Global first occurrence elsewhere must not hide the same content linked to winner.
 b.chain(c,'o0',recipient='C')
 b.chain(c,'o1',recipient='B',artifact=art)
 variant=copy.deepcopy(c);variant['reason']='second explanation of same content'
 b.chain(variant,'o2',actor='C',recipient='B',artifact=art)
 b.chain(c,'o3',recipient='B',artifact=art,passed=False,action='RETEST_EXACT')
 b.chain(c,'o4',recipient='B',artifact=art,outcome='rejected',action='CONTINUE_EXPLORATION')
 b.chain(c,'o5',recipient='B') # foreign artifact
 b.offer(c,'o6',recipient='B') # missing receipt, artifact cannot be bound
 g=generic();b.chain(g,'o7',recipient='B',artifact=art,action='CONTINUE_EXPLORATION');b.blob(b'generic asserted text')
 r=v24.audit(b.data,KEYS)
 return dict(version=1,audit_report=r,candidate=dict(manifest_sha256=r['manifest_sha256'],worker='B',artifact_sha256=art))
def rehash(r):r['report_sha256']=v24.digest({k:v for k,v in r.items() if k!='report_sha256'})
class Tests(unittest.TestCase):
 def test_actual_signed_duplicate_false_foreign(self):
  f=fixture();before=copy.deepcopy(f);r=attribute(f);self.assertEqual(f,before)
  self.assertEqual(r['candidate']['status'],'DECLARED_ONLY')
  self.assertEqual(r['linked_unique_semantic_content_count'],1)
  self.assertEqual(r['eligible_recipient_link_count'],2)
  self.assertEqual(r['duplicate_eligible_recipient_link_count'],1)
  self.assertEqual(r['foreign_artifact_link_count'],1);self.assertEqual(r['unbound_artifact_link_count'],1)
  self.assertEqual(r['candidate_link_counts']['VERDICT_FALSE'],1);self.assertEqual(r['candidate_link_counts']['REJECTED'],1)
  self.assertEqual(r['causal_credit'],0);self.assertIsNone(r['winning_score']);self.assertFalse(r['comparison_certified'])
  self.assertFalse(r['report_authenticity_reverified'])
 def test_foreign_candidate_zero_and_manifest_mismatch(self):
  f=fixture();f['candidate']['artifact_sha256']='f'*64
  r=attribute(f);self.assertEqual(r['linked_unique_semantic_content_count'],0);self.assertEqual(r['eligible_recipient_link_count'],0)
  f['candidate']['manifest_sha256']='e'*64
  with self.assertRaises(ValueError):attribute(f)
 def test_exact_hash_and_schema_reject(self):
  f=fixture();f['audit_report']['links'][0]['semantic_credit']=0
  with self.assertRaises(ValueError):attribute(f)
  f=fixture();f['audit_report']['extra']=1;rehash(f['audit_report'])
  with self.assertRaises(ValueError):attribute(f)
  f=fixture();f['audit_report']['links'][0]['extra']=1;rehash(f['audit_report'])
  with self.assertRaises(ValueError):attribute(f)
 def test_rehashed_structural_invariants(self):
  for mutate in (lambda r:r.update(unique_semantic_credit_count=999),lambda r:r['links'][0].update(causal_credit=1),lambda r:r['links'][0].update(semantic_credit=True),lambda r:r['links'][0].update(verdict_passed=False),lambda r:r['links'].append(copy.deepcopy(r['links'][0])),lambda r:r.update(comparison_certified=True)):
   f=fixture();mutate(f['audit_report']);rehash(f['audit_report'])
   with self.assertRaises(ValueError):attribute(f)
 def test_real_report_missing_disposition_not_artifact_claim(self):
  b=Builder();b.offer(public_card());b.emit('B','receipt','r1',offer='o1');r=v24.audit(b.data,KEYS)
  f=dict(version=1,audit_report=r,candidate=dict(manifest_sha256=r['manifest_sha256'],worker='B',artifact_sha256='f'*64))
  x=attribute(f);self.assertEqual(x['unbound_artifact_link_count'],1);self.assertEqual(x['eligible_recipient_link_count'],0)
 def test_cli_pure_raw(self):
  f=fixture()
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'x.json';p.write_text(json.dumps(f));before=p.read_bytes()
   cmd=[sys.executable,'-B',str(Path(__file__).with_name('contribution_attribution.py')),str(p)]
   z=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(z.returncode,0,z.stderr);self.assertEqual(json.loads(z.stdout),attribute(f));self.assertEqual(p.read_bytes(),before)
   p.write_text('{"version":1,"version":1}');z=subprocess.run(cmd,capture_output=True);self.assertEqual(z.returncode,2);self.assertEqual(z.stdout,b'')
  for raw in ('{"x":{"a":1,"a":2}}','{"x":NaN}','{"x":1e999}'):
   with self.assertRaises(ValueError):parse_json(raw)
if __name__=='__main__':unittest.main()
