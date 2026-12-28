"""Synthetic fixtures only: no actual delivery or release certification."""
import copy
import unittest
from hashlib import sha256
from unittest.mock import patch
from auth_gate import _canonical, sign_envelope, envelope_digest
from journal_gate import Journal
from certificate_gate import issue_certificate, verify_certificate
from warning_requirement_summary import label_digest
import warning_reconciliation as w
import expected_completion_guard as guard

ART = b'synthetic candidate'
H = sha256(ART).hexdigest()
EVIDENCE = b'synthetic warning evidence'
X = sha256(EVIDENCE).hexdigest()
OTHER = b'separate evidence'
Y = sha256(OTHER).hexdigest()
M = dict(run_id='trial', workers=['A', 'B', 'C', 'D', 'E'], verifiers=['V'],
         criteria=['q'], candidate_worker='A')
KEYS = {a: sha256(('dummy ledger '+a).encode()).digest() for a in 'ABCDEV'}
VK = sha256(b'dummy verifier').digest()
OBS_KEYS = {a: sha256(('dummy observation '+a).encode()).digest() for a in 'ABCD'}


def create(offers):
    journal = Journal(':memory:', M, KEYS)
    seq = {}
    evidence = {}
    def emit(eid, actor, kind, **fields):
        i, prev = seq.get(actor, (0, '0'*64))
        env = sign_envelope(M, dict(id=eid, actor=actor, kind=kind, run_id=M['run_id'], **fields),
                            i+1, prev, KEYS[actor])
        assert journal.append(env)['status'] == 'ACCEPTED'
        seq[actor] = i+1, envelope_digest(env)
    for actor in M['workers']:
        emit('h'+actor, actor, 'hypothesis', text='synthetic '+actor)
    for oid, recipients, digest in offers:
        emit(oid, 'E', 'offer', fact='fact-'+oid, recipients=recipients, evidence_sha256=digest)
        evidence[digest] = EVIDENCE if digest == X else OTHER
        for a in recipients:
            rid = 'r-'+oid+'-'+a
            emit(rid, a, 'receipt', offer=oid)
            emit('d-'+rid, a, 'disposition', receipt=rid, artifact_sha256=H,
                 outcome='adopted', reason='synthetic')
            emit('v-'+rid, 'V', 'verdict', disposition='d-'+rid,
                 artifact_sha256=H, evidence_sha256=digest, passed=True)
    emit('candidate', 'A', 'candidate', artifact_sha256=H)
    emit('final', 'V', 'final_verify', candidate='candidate', artifact_sha256=H,
         evidence_sha256=X, checks={'q': True})
    evidence[X] = EVIDENCE
    return journal, evidence, issue_certificate(journal, ART, evidence, VK)


def observe(q, index, kind='RECEIPT', t=9):
    pair = q['plan']['expected'][index]
    o = dict(version=1, plan_sha256=q['plan_sha256'], warning_id=pair['warning_id'],
             recipient=pair['recipient'], scope_sha256=pair['scope_sha256'],
             evidence_sha256=pair['evidence_sha256'], kind=kind, observed_ns=t,
             clock_id='clock', time_provenance='TRUSTED_MONOTONIC_DECLARED',
             provenance='SIGNED_RECIPIENT' if kind == 'RECEIPT' else 'TRUSTED_LOCAL_DECLARED',
             observation_blob_sha256=None, reason=None, mac=None)
    b = w.proof_bytes(o)
    o['observation_blob_sha256'] = w.sha(b)
    q['blobs'][w.sha(b)] = b.hex()
    if kind == 'RECEIPT':
        o['mac'] = w.sign(o, OBS_KEYS[o['recipient']])
    q['observations'].append(o)


def plan(stage='RECEIPT', ordinary=()):
    p = dict(version=1, run_sha256=w.sha(_canonical(M)), expected=[
        dict(warning_id=oid, recipient=a, scope_sha256=w.sha(b'scope'),
             evidence_sha256=X, clock_id='clock', deadline_ns=10)
        for oid, a in [('w1','A'), ('w1','B'), ('w2','C'), ('w2','D')]])
    q = dict(version=1, plan=p, plan_sha256=w.digest(p), observations=[], blobs={X:EVIDENCE.hex()})
    labels = dict(version=1, plan_sha256=q['plan_sha256'], required_stage=stage,
                  labels=[dict(warning_id=x['warning_id'], recipient=x['recipient'],
                               mandatory=x['recipient'] not in ordinary) for x in p['expected']])
    for i, x in enumerate(p['expected']):
        if x['recipient'] not in ordinary:
            if stage in ('RECEIPT', 'BOTH'): observe(q, i)
            if stage in ('DELIVERY', 'BOTH'): observe(q, i, 'DELIVERY')
    return q, labels


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.j, self.ev, self.c = create([('w1',['A','B'],X),('w2',['C','D'],X)])
        self.q,self.labels = plan()

    def tearDown(self):
        self.j.close()

    def audit(self, **kwargs):
        args = dict(certificate=self.c,journal=self.j,artifact=ART,evidence=self.ev,
                    verifier_key=VK, expected_run_id='trial', data=self.q,
                    observation_keys=OBS_KEYS, expected_plan_sha256=self.q['plan_sha256'],
                    labels=self.labels, expected_label_sha256=label_digest(self.labels))
        args.update(kwargs)
        result = guard.review(**args)
        for key in ('automatic_stop_allowed', 'release_certified', 'actual_delivery_verified',
                    'actual_time_attested', 'actual_receipt_verified'):
            self.assertIs(result[key], False)
        return result

    def replace_ledger(self, offers):
        self.j.close()
        self.j,self.ev,self.c=create(offers)

    def test_all_good_and_read_only(self):
        changes = self.j.db.total_changes
        q0=copy.deepcopy(self.q);l0=copy.deepcopy(self.labels);c0=copy.deepcopy(self.c)
        r=self.audit()
        self.assertEqual(r['status'],'LOCAL_SCOPE_PASS',r)
        self.assertEqual(r['verified_layout']['mandatory_matched'],4)
        self.assertEqual(r['verified_layout']['event_count'],self.c['event_count'])
        self.assertEqual(r['verified_layout']['journal_sha256'],self.c['journal_sha256'])
        self.assertEqual((q0,l0,c0),(self.q,self.labels,self.c))
        self.assertEqual(self.j.db.total_changes,changes)
        self.assertEqual(r,self.audit())

    def test_known_false_certificate_two_of_four_missing(self):
        self.replace_ledger([('w1',['A','B'],X)])
        self.assertEqual(verify_certificate(self.c,self.j,ART,self.ev,VK,'trial')['status'],'PASS')
        r=self.audit()
        self.assertEqual(r['status'],'HOLD')
        self.assertFalse(r['declared_summary']['mandatory_hold'])
        self.assertEqual(r['verified_layout']['mandatory_matched'],2)
        self.assertEqual(len(r['blockers']),2)

    def test_wrong_recipient_evidence_and_id(self):
        for offers in ([('w1',['A','B','C'],X),('w2',['C','D'],X)],
                       [('w1',['A','B'],Y),('w2',['C','D'],X)],
                       [('another',['A','B'],X),('w2',['C','D'],X)],
                       [('w1',['A'],X),('w2',['C','D'],X)]):
            with self.subTest(offers=offers):
                self.replace_ledger(offers)
                self.assertEqual(verify_certificate(self.c,self.j,ART,self.ev,VK,'trial')['status'],'PASS')
                self.assertEqual(self.audit()['status'],'HOLD')

    def test_ordinary_missing_visible(self):
        self.replace_ledger([('w1',['A','B'],X)])
        self.q,self.labels=plan(ordinary=('C','D'))
        r=self.audit()
        self.assertEqual(r['status'],'LOCAL_SCOPE_PASS',r)
        self.assertEqual(r['verified_layout']['ordinary_matched'],0)
        self.assertEqual(r['declared_summary']['strata']['ordinary']['RECEIPT']['MISSING'],2)

    def test_pinned_stage_and_conflict(self):
        for stage in ('DELIVERY','BOTH'):
            self.q,self.labels=plan(stage)
            self.assertEqual(self.audit()['status'],'LOCAL_SCOPE_PASS')
            self.q['observations'].pop(0)
            self.assertEqual(self.audit()['status'],'HOLD')
        self.q,self.labels=plan()
        observe(self.q,0,t=11)
        self.assertEqual(self.audit()['status'],'HOLD')
        self.assertTrue(self.audit()['declared_summary']['mandatory_hold'])

    def test_bad_keys_pins_blobs_and_types(self):
        for kw in [dict(expected_run_id='other'),dict(verifier_key=b'a'*32),
                   dict(artifact=b'bad'),dict(evidence={X:b'wrong'}),
                   dict(certificate=dict(self.c,event_count=True)),dict(expected_plan_sha256='f'*64),
                   dict(expected_label_sha256='e'*64),dict(observation_keys=dict(OBS_KEYS,A=b'w'*32)),
                   dict(labels=[]),dict(data=None),dict(evidence=None),dict(journal=None)]:
            with self.subTest(kw=kw):
                self.assertEqual(self.audit(**kw)['status'],'HOLD')
        q=copy.deepcopy(self.q);q['blobs'][X]='abab'
        self.assertEqual(self.audit(data=q)['status'],'HOLD')

    def test_cross_run_digest_not_just_text_id(self):
        self.q['plan']['run_sha256']='9'*64
        self.q['plan_sha256']=w.digest(self.q['plan'])
        self.labels['plan_sha256']=self.q['plan_sha256']
        self.q['observations']=[]
        for i in range(4): observe(self.q,i)
        self.assertEqual(self.audit()['status'],'HOLD')

    def test_pending_gap_and_mutation_after_verify(self):
        def gap():
            e=sign_envelope(M,dict(id='gap',actor='A',kind='hypothesis',run_id='trial',text='gap'),100,'a'*64,KEYS['A'])
            self.assertEqual(self.j.append(e)['status'],'GAP')
        def race(*args,**kwargs):
            r=verify_certificate(*args,**kwargs)
            self.assertEqual(r['status'],'PASS')
            gap()
            return r
        with patch.object(guard,'verify_certificate',side_effect=race):
            self.assertEqual(self.audit()['status'],'HOLD')
        self.assertEqual(self.audit()['status'],'HOLD')

    def test_malformed_cycle(self):
        v=[];v.append(v)
        self.assertEqual(self.audit(data=v)['status'],'HOLD')


if __name__=='__main__':unittest.main()
