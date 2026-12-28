import copy,json,pathlib,subprocess,sys,tempfile,unittest
from test_failure_card_lifetime import fixture,h
from failure_card_lifetime import audit as base
from lifetime_highwater import audit,digest
def input(now=150,pin=None):
    f=fixture();f['clock']['now_ms']=now
    return dict(version=1,run_sha256=h(101),prior_pin=pin,lifetime=f)
class Tests(unittest.TestCase):
    def test_initial_pin_and_same_scope_replay(self):
        x=input();r=audit(x);self.assertEqual(r['status'],'INITIAL_DECLARED_PIN_REQUIRED');self.assertEqual(r['advice'],'RETEST')
        self.assertEqual(r['base_lifetime_report'],base(x['lifetime']))
        pin=r['proposed_next_pin'];self.assertEqual(pin['high_water_ms'],150)
        x['prior_pin']=pin;r=audit(x);self.assertEqual(r['status'],'DECLARED_NONDECREASING');self.assertEqual(r['advice'],'AVOID_EXACT_REPEAT_ADVISORY')
        self.assertTrue(r['exact_repeat_advisory_allowed'])
    def test_forward_expiry_then_rollback_no_revive(self):
        p=audit(input(150))['proposed_next_pin'];r=audit(input(250,p));self.assertEqual(r['advice'],'RETEST');self.assertEqual(r['proposed_next_pin']['high_water_ms'],250)
        p=r['proposed_next_pin'];x=input(150,p);before=copy.deepcopy(x);r=audit(x)
        self.assertEqual(x,before);self.assertEqual(r['status'],'DECLARED_CLOCK_ROLLBACK')
        self.assertEqual(r['base_lifetime_report']['advice'],'AVOID_EXACT_REPEAT_ADVISORY')
        self.assertEqual(r['advice'],'RETEST');self.assertFalse(r['exact_repeat_advisory_allowed']);self.assertEqual(r['proposed_next_pin'],p)
        self.assertEqual(r['proposed_next_pin_sha256'],digest(p))
    def test_foreign_scope_and_unknown_clock(self):
        p=audit(input())['proposed_next_pin'];x=input(160,p);x['run_sha256']=h(102)
        r=audit(x);self.assertEqual((r['status'],r['advice'],r['proposed_next_pin']),('PIN_RUN_MISMATCH','RETEST',None))
        x=input(160,p);x['lifetime']['clock']['clock_id']='another-clock'
        r=audit(x);self.assertEqual((r['status'],r['advice'],r['proposed_next_pin']),('PIN_CLOCK_MISMATCH','RETEST',None))
        x=input(160,p);x['lifetime']['clock']={'clock_id':None,'now_ms':None,'evidence_sha256':None,'reason':'unknown'}
        r=audit(x);self.assertEqual((r['status'],r['advice'],r['proposed_next_pin']),('CLOCK_UNKNOWN','RETEST',p))
    def test_conflict_preserved_and_no_authority(self):
        p=audit(input(250))['proposed_next_pin'];x=input(150,p);f=x['lifetime'];c=copy.deepcopy(f['cards'][0]);c.update(classification='PASS',reproduction=dict(kind='DECLARED',method=None,fixture=None,criterion=None,evidence_hex=None,steps_sha256=h(99)));f['cards'].append(c)
        r=audit(x);self.assertEqual(r['advice'],'CONFLICT_RETEST')
        for k in ('trusted_pin_storage_verified','wall_time_authenticity_verified','clock_provenance_verified','comparison_certified','automatic_stop_allowed','deletion_allowed','identity_attested','exact_repeat_advisory_allowed'):self.assertIs(r[k],False)
    def test_malformed_and_cli(self):
        x=input();p=audit(x)['proposed_next_pin'];x['prior_pin']=dict(p,high_water_ms=True)
        with self.assertRaises(ValueError):audit(x)
        with tempfile.TemporaryDirectory() as td:
            path=pathlib.Path(td)/'in.json';x=input(150,p);raw=json.dumps(x).encode();path.write_bytes(raw)
            script=pathlib.Path(__file__).with_name('lifetime_highwater.py')
            z=subprocess.run([sys.executable,'-B',str(script),str(path)],capture_output=True)
            self.assertEqual(z.returncode,0,z.stderr);self.assertEqual(json.loads(z.stdout),audit(x));self.assertEqual(path.read_bytes(),raw)
            path.write_text('{"version":1,"version":1}')
            z=subprocess.run([sys.executable,'-B',str(script),str(path)],capture_output=True)
            self.assertEqual((z.returncode,z.stdout),(2,b''))
if __name__=='__main__':unittest.main()
