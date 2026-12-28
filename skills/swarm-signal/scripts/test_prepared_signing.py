import copy,hashlib,json,unittest
import auth_gate as candidate
from test_fixtures import baseline_auth_gate as base
def fixture(n):
 ws=[f'w{i:03}' for i in range(n)];m=dict(run_id='prepared-synthetic',workers=ws,verifiers=['v000'],criteria=['q'],candidate_worker=ws[0])
 keys={a:hashlib.sha256(('dummy-'+a).encode()).digest() for a in ws+['v000']}
 return m,keys
def events(m):
 for actor in m['workers']:
  for i in range(1,6):
   yield actor,dict(actor=actor,run_id=m['run_id'],id=f'{actor}-{i}',kind='hypothesis' if i==1 else 'offer',text='fixed '+str(i),nested={'unicode':'日本語','value':[True,None,1,1.0,-0.0]})
def chain(m,keys,prepared=False):
 prep=candidate.prepare_manifest(m) if prepared else None
 state={};out=[]
 for actor,e in events(m):
  seq,prev=state.get(actor,(0,'0'*64))
  env=candidate.sign_prepared(prep,e,seq+1,prev,keys[actor]) if prepared else base.sign_envelope(m,e,seq+1,prev,keys[actor])
  state[actor]=seq+1,base.envelope_digest(env);out.append(env)
 return out
class Tests(unittest.TestCase):
 def test_exact_all_scales(self):
  for n in (4,20,50,100):
   m,keys=fixture(n);a=chain(m,keys);b=chain(m,keys,True)
   self.assertEqual(base._canonical(a),candidate._canonical(b))
   mh=hashlib.sha256(base._canonical(m)).hexdigest()
   self.assertEqual(base._authenticate(mh,a,keys),candidate._authenticate(mh,b,keys))
 def test_immutable_scope_and_detached_event(self):
  m,k=fixture(4);old=copy.deepcopy(m);p=candidate.prepare_manifest(m);e=next(events(m))[1]
  old_e=copy.deepcopy(e);expected=base.sign_envelope(old,old_e,1,'0'*64,k[e['actor']])
  m['workers'][0]='foreign';m['run_id']='changed';m['criteria'].append('new')
  a=candidate.sign_prepared(p,e,1,'0'*64,k[e['actor']]);e['nested']['value'].append('mutated')
  self.assertEqual(a,expected)
  self.assertEqual(p.manifest_sha256,hashlib.sha256(base._canonical(old)).hexdigest())
  self.assertEqual(p.manifest_copy(),old);pc=p.manifest_copy();pc['workers'].append('x');self.assertEqual(p.manifest_copy(),old)
  with self.assertRaises((AttributeError,TypeError)):p.manifest_sha256='f'*64
  with self.assertRaises((AttributeError,TypeError)):p.actors.add('x')
  self.assertFalse(hasattr(p,'__dict__'));self.assertNotIn(k[e['actor']].hex(),repr(p))
 def test_invalid_manifest_matches_original_rejection(self):
  for mutate in (lambda m:m.update(extra=1),lambda m:m['workers'].append(m['workers'][0]),lambda m:m['verifiers'].append(m['workers'][0]),lambda m:m.update(candidate_worker='foreign'),lambda m:m.update(run_id=''),lambda m:m.update(criteria=[]),lambda m:m.update(run_id='\ud800')):
   m,k=fixture(4);e=next(events(m))[1];mutate(m)
   with self.assertRaises(ValueError):base.sign_envelope(m,e,1,'0'*64,k[e['actor']])
   with self.assertRaises(ValueError):candidate.prepare_manifest(m)
 def test_exact_invalid_parameters_and_event_errors(self):
  m,k=fixture(4);p=candidate.prepare_manifest(m);e=next(events(m))[1];key=k[e['actor']]
  cases=[(e,True,'0'*64,key),(e,0,'0'*64,key),(e,2,'0'*64,key),(e,1,'f'*64,key),(e,1,'G'*64,key),(e,1,'0'*64,b'bad'),(e,1,'0'*64,bytearray(key)),([],1,'0'*64,key),(dict(e,bad=float('nan')),1,'0'*64,key),(dict(e,bad={1:'x'}),1,'0'*64,key)]
  for args in cases:
   results=[]
   for fn in (lambda:base.sign_envelope(m,*args),lambda:candidate.sign_prepared(p,*args)):
    try:fn();results.append('accepted')
    except ValueError as exc:results.append(str(exc))
   self.assertNotEqual(results[0],'accepted');self.assertEqual(*results)
 def test_unknown_actor_rejected_at_prepared_boundary(self):
  m,k=fixture(4);p=candidate.prepare_manifest(m);e=next(events(m))[1];key=k[e['actor']]
  for actor in ('foreign',None,True):
   bad=dict(e,actor=actor)
   signed=base.sign_envelope(m,bad,1,'0'*64,key) # baseline sign is structural only
   with self.assertRaises(ValueError):base._authenticate(hashlib.sha256(base._canonical(m)).hexdigest(),[signed],k)
   with self.assertRaises(ValueError):candidate.sign_prepared(p,bad,1,'0'*64,key)
 def test_original_api_unchanged(self):
  m,k=fixture(4);e=next(events(m))[1];key=k[e['actor']]
  self.assertEqual(base.sign_envelope(m,e,1,'0'*64,key),candidate.sign_envelope(m,e,1,'0'*64,key))
  with self.assertRaises(ValueError):candidate.sign_prepared(m,e,1,'0'*64,key)
 def test_prepared_roles_derived_from_same_snapshot_bytes(self):
  # Controlled mutation at the snapshot boundary: roles and digest must
  # always correspond to the same detached canonical manifest bytes.
  from unittest.mock import patch
  m,k=fixture(4);original=candidate._canonical
  def mutate(value,*args,**kwargs):
   if value is m:
    m['workers'][0]='changed';m['candidate_worker']='changed'
   return original(value,*args,**kwargs)
  with patch.object(candidate,'_canonical',mutate):p=candidate.prepare_manifest(m)
  self.assertEqual(p.actors,frozenset(p.manifest_copy()['workers']+p.manifest_copy()['verifiers']))
if __name__=='__main__':unittest.main()
