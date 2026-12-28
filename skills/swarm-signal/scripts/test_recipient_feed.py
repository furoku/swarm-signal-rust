"""Selective feed semantic, authenticated scope and resume counterexamples."""
import hashlib,hmac,json,sqlite3,tempfile,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from auth_gate import sign_envelope,envelope_digest
from journal_gate import Journal
from transport_gate import Server,Client
import journal_gate
ART=b'public synthetic candidate'
H=hashlib.sha256(ART).hexdigest();X='f'*64;ZERO='0'*64

def fixture(n):
    ws=[f'w{i}' for i in range(n)]
    m=dict(run_id='public-synthetic',workers=ws,verifiers=['v'],criteria=['q'],candidate_worker=ws[0])
    keys={a:hashlib.sha256(('synthetic-only-'+a).encode()).digest() for a in ws+['v']}
    state={};events=[];stages=[];visible={a:[] for a in ws+['v']}
    def add(a,k,eid,targets,**payload):
        seq,prev=state.get(a,(0,ZERO))
        e=sign_envelope(m,dict(run_id=m['run_id'],id=eid,kind=k,actor=a,**payload),seq+1,prev,keys[a])
        state[a]=seq+1,envelope_digest(e);events.append(e)
        for who in set(targets)|{'v'}:visible[who].append(e)
    for w in ws:add(w,'hypothesis','h'+w,[w],text='independent '+w)
    stages.append(len(events))
    # one failure signal to only its intended peer, before higher-volume offers
    for i,w in enumerate(ws):
        target=ws[(i+1)%n]
        add(w,'offer','o'+w,[w,target],fact=('failure:boundary-late' if i==0 else 'evidence-'+w),recipients=[target],evidence_sha256=X)
    stages.append(len(events))
    for i,w in enumerate(ws):
        recipient=ws[(i+1)%n];add(recipient,'receipt','r'+w,[w,recipient],offer='o'+w)
    stages.append(len(events))
    for i,w in enumerate(ws):
        recipient=ws[(i+1)%n];add(recipient,'disposition','d'+w,[w,recipient],receipt='r'+w,artifact_sha256=H,outcome='adopted',reason='synthetic evidence independently considered')
    stages.append(len(events))
    for i,w in enumerate(ws):
        recipient=ws[(i+1)%n];add('v','verdict','v'+w,[w,recipient],disposition='d'+w,artifact_sha256=H,evidence_sha256=X,passed=True)
    add(ws[0],'candidate','c',ws,artifact_sha256=H);add('v','final_verify','f',ws,candidate='c',artifact_sha256=H,checks={'q':True},evidence_sha256=X)
    stages.append(len(events))
    return m,keys,events,visible,stages

class FeedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name)/'j.db'
        self.m,self.keys,self.events,self.visible,self.stages=fixture(4)
    def seed(self,events=None,path=None):
        with closing(Journal(path or self.p,self.m,self.keys)) as j:
            for e in self.events if events is None else events:self.assertEqual(j.append(e)['status'],'ACCEPTED')
    def client(self,server,actor):return Client(server.start(),self.m,actor,self.keys[actor])
    def test_all_pages_scope_and_fallback(self):
        self.seed()
        with closing(Journal(self.p,self.m,self.keys)) as j:
            self.assertEqual(j.audit(ART)['status'],'PASS')
            for who,wanted in self.visible.items():
                got=[];cursor=0
                while True:
                    n,p=j.feed(who,cursor,2)
                    self.assertEqual(n,len(wanted));got+=p;cursor+=len(p)
                    if not p:break
                self.assertEqual(got,wanted)
            self.assertEqual(j.events(),self.events)
            with self.assertRaises(ValueError):j.feed('unknown',0,1)
            with self.assertRaises(ValueError):j.feed('w0',100,1)
        # tiny index capacity forces exact one-recipient fallback
        with patch.object(journal_gate,'_FEED_REF_LIMIT',1),closing(Journal(self.p,self.m,self.keys)) as j:
            for who,wanted in self.visible.items():self.assertEqual(j.feed(who,0,100),(len(wanted),wanted))
    def test_anchor_append_replay_restart_scope(self):
        self.seed(self.events[:self.stages[0]])
        s=Server(self.p,self.m,self.keys)
        try:
            a,b,v=[self.client(s,w) for w in ['w0','w1','v']]
            first=a.feed(None,1);self.assertEqual(first['events'],self.visible['w0'][:1])
            self.assertEqual(a.feed(None,1),first)
            self.assertEqual(a.feed(first['cursor'])['events'],[])
            self.assertEqual(b.feed(first['cursor'])['status'],'REJECTED')
            self.assertEqual(v.feed(first['cursor'])['status'],'REJECTED')
            bad=first['cursor'][:-1]+('0' if first['cursor'][-1]!='0' else '1')
            self.assertEqual(a.feed(bad)['status'],'REJECTED')
            self.assertEqual(Client(s.start(),self.m,'w0',b'x'*32).feed()['status'],'REJECTED')
            # Append same verified prefix, then reconnect from durable anchor.
            with closing(Journal(self.p,self.m,self.keys)) as j:
                for e in self.events[self.stages[0]:]:self.assertEqual(j.append(e)['status'],'ACCEPTED')
            delta=a.feed(first['cursor'],100);self.assertEqual(delta['events'],self.visible['w0'][1:])
            self.assertEqual(a.feed(delta['cursor'])['events'],[])
            self.assertEqual(a.events()['events'],self.events)
        finally:s.stop()
        s=Server(self.p,self.m,self.keys)
        try:
            a=self.client(s,'w0');self.assertEqual(a.feed(first['cursor'])['events'],self.visible['w0'][1:])
        finally:s.stop()
        # Different valid journal with same manifest+keys and a changed scoped prefix.
        other=Path(self.tmp.name)/'divergent.db';e=self.events[0]
        e=sign_envelope(self.m,dict(e['event'],text='independent alternate'),1,ZERO,self.keys['w0'])
        self.seed([e],other)
        d=Server(other,self.m,self.keys)
        try:self.assertEqual(self.client(d,'w0').feed(first['cursor'])['status'],'REJECTED')
        finally:d.stop()
    def test_peer_counterexample_same_tail_changed_earlier_prefix(self):
        self.seed(self.events[:self.stages[2]])
        s=Server(self.p,self.m,self.keys)
        try:
            a=self.client(s,'w0');first=a.feed(None,3);self.assertEqual(first['events'],self.visible['w0'][:3])
        finally:s.stop()
        # Alter own hypothesis and re-sign only that actor's later prefix. A
        # third event signed by peer still has exactly the same envelope digest.
        original=self.events[:self.stages[2]]
        changed=[];prior=ZERO
        for env in original:
            e=env['event']
            if e['actor']=='w0':
                if e['kind']=='hypothesis':e=dict(e,text='different independent hypothesis')
                env=sign_envelope(self.m,e,env['sequence'],prior,self.keys['w0']);prior=envelope_digest(env)
            changed.append(env)
        other=Path(self.tmp.name)/'same-tail.db';self.seed(changed,other)
        d=Server(other,self.m,self.keys)
        try:
            a=self.client(d,'w0');alternate=a.feed(None,3)
            self.assertNotEqual(alternate['events'][0],first['events'][0])
            self.assertEqual(alternate['events'][2],first['events'][2])
            self.assertEqual(a.feed(first['cursor'])['status'],'REJECTED')
        finally:d.stop()

    def test_public_failure_card_targeted_and_reproduced(self):
        from public_failure_card import observe,verify
        digest,body=observe('python-structural-equality','nested-bool-number')
        self.seed(self.events[:self.stages[0]])
        source=self.events[0];env=sign_envelope(self.m,dict(id='real-synthetic-failure',actor='w0',
                kind='offer',run_id=self.m['run_id'],fact='public-failure-card-v1',recipients=['w1'],
                evidence_sha256=digest),2,envelope_digest(source),self.keys['w0'])
        s=Server(self.p,self.m,self.keys)
        try:
            producer,target,unrelated=[self.client(s,w) for w in ['w0','w1','w2']]
            self.assertEqual(producer.append(env)['status'],'ACCEPTED')
            got=target.feed()['events'];self.assertIn(env,got)
            self.assertNotIn(env,unrelated.feed()['events'])
            # Fixture-local authorized evidence bytes; no artifact bytes were
            # hidden in or fetched by the transport.
            result=verify(got[-1]['event']['evidence_sha256'],body)
            self.assertEqual(result['status'],'independently-reproduced-failure')
            # Receiver independently evaluates another method; failure card
            # does not suppress alternate independent hypothesis.
            d,b=observe('canonical-json-equality','nested-bool-number')
            self.assertEqual(verify(d,b)['status'],'independently-reproduced-pass')
            own=next(e for e in got if e['event']['kind']=='hypothesis')
            rec=sign_envelope(self.m,dict(id='real-synthetic-receipt',actor='w1',kind='receipt',
                run_id=self.m['run_id'],offer='real-synthetic-failure'),2,envelope_digest(own),self.keys['w1'])
            self.assertEqual(target.append(rec)['status'],'ACCEPTED')
            self.assertIn(rec,producer.feed()['events'])
        finally:s.stop()

    def test_external_cache_tamper_rejected(self):
        self.seed()
        with closing(Journal(self.p,self.m,self.keys)) as j:
            self.assertTrue(j.feed('w0',0,100)[1])
            self.assertTrue(j.feed('w0',0,100)[1])
            with sqlite3.connect(self.p) as db:db.execute("UPDATE records SET body=replace(body,'failure:boundary-late','tampered') WHERE eid='ow0'")
            with self.assertRaises(ValueError):j.feed('w0',0,100)
    def test_forward_or_unaddressed_receipt_fails_closed(self):
        self.seed(self.events[:self.stages[1]])
        last=next(e for e in reversed(self.events[:self.stages[1]]) if e['event']['actor']=='w2')
        bad=sign_envelope(self.m,dict(id='bad-ref',actor='w2',kind='receipt',run_id=self.m['run_id'],offer='ow0'),last['sequence']+1,envelope_digest(last),self.keys['w2'])
        with closing(Journal(self.p,self.m,self.keys)) as j:
            self.assertEqual(j.append(bad)['status'],'ACCEPTED') # journal shape/auth vs semantic gate separate
            with self.assertRaises(ValueError):j.feed('w0',0,100)
            self.assertEqual(j.events()[-1],bad)
            self.assertEqual(j.feed('v',0,100)[1][-1],bad)
            self.assertEqual(j.audit(ART)['status'],'BLOCKED')
if __name__=='__main__':unittest.main()

