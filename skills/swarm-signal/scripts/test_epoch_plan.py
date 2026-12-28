import unittest,tempfile,contextlib,json
from pathlib import Path
from hashlib import sha256
from auth_gate import sign_envelope
from journal_gate import Journal
from test_journal_gate import M,KEYS,fixture,ART
from epoch_plan import validate_epoch_transition
N=dict(M,run_id='new-epoch')
NEW={a:sha256(('new-dummy-'+a).encode()).digest() for a in KEYS}
class Tests(unittest.TestCase):
 def test_plan_and_no_secret_output(self):
  p=validate_epoch_transition(M,KEYS,N,NEW)
  self.assertEqual(p['status'],'ISOLATED_EPOCH_PLAN_VALIDATED')
  self.assertFalse(p['old_acceptance_changed']);self.assertFalse(p['new_epoch_activated'])
  self.assertFalse(p['revocation_proven'])
  b=json.dumps(p).encode()
  for k in [*KEYS.values(),*NEW.values()]:
   self.assertNotIn(k,b);self.assertNotIn(k.hex().encode(),b);self.assertNotIn(sha256(k).hexdigest().encode(),b)
  self.assertEqual(p,validate_epoch_transition(M,dict(reversed(list(KEYS.items()))),N,NEW))
 def test_same_run_and_bad_keys(self):
  for m,keys in [(dict(N,run_id=M['run_id']),NEW),(N,dict(NEW,A=KEYS['A'])),(N,dict(NEW,B=KEYS['A']+b'\0')),(N,dict(NEW,B=NEW['A']+b'\0')),(N,{k:v for k,v in NEW.items() if k!='B'}),(N,dict(NEW,A=b'x'))]:
   with self.subTest(m=m,case=len(keys)):
    with self.assertRaises(ValueError):validate_epoch_transition(M,KEYS,m,keys)
 def test_long_effective_collision(self):
  long=b'x'*80
  with self.assertRaises(ValueError):validate_epoch_transition(M,dict(KEYS,A=long),N,dict(NEW,V=sha256(long).digest()))
 def test_actual_separate_epochs_and_no_revocation(self):
  validate_epoch_transition(M,KEYS,N,NEW)
  old=fixture()
  with tempfile.TemporaryDirectory() as td:
   with contextlib.closing(Journal(Path(td)/'old.db',M,KEYS)) as a,contextlib.closing(Journal(Path(td)/'new.db',N,NEW)) as b:
    for e in old:self.assertEqual(a.append(e)['status'],'ACCEPTED')
    self.assertEqual(a.audit(ART)['status'],'PASS')
    self.assertEqual(b.append(old[0])['status'],'REJECTED')
    event=dict(old[0]['event'],run_id=N['run_id'])
    stale=sign_envelope(N,event,1,'0'*64,KEYS['A'])
    self.assertEqual(b.append(stale)['status'],'REJECTED')
    fresh=sign_envelope(N,event,1,'0'*64,NEW['A'])
    self.assertEqual(b.append(fresh)['status'],'ACCEPTED')
    self.assertEqual(a.append(old[0])['status'],'DUPLICATE')
    self.assertEqual(a.events(),old);self.assertEqual(b.events(),[fresh])
   with self.assertRaises(ValueError):Journal(Path(td)/'old.db',N,NEW)
   with contextlib.closing(Journal(Path(td)/'old.db',M,KEYS)) as j:self.assertEqual(j.audit(ART)['status'],'PASS')
if __name__=='__main__':unittest.main(verbosity=2)
