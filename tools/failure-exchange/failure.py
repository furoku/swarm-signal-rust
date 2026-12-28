"""Conservative advisory failure sharing. Separate signed domain; never certifies completion."""
import hashlib,hmac,json,base64
from auth_gate import _canonical,_key,_effective_key,_manifest_roles
MAX=10000
class Invalid(ValueError):pass
def need(ok):
    if not ok:raise Invalid('invalid failure evidence or route')
def sha(data):return hashlib.sha256(data).hexdigest()
def text(x):return type(x) is str and 0<len(x)<=200 and bool(x.strip())
def hex64(x):return type(x) is str and len(x)==64 and all(c in '0123456789abcdef' for c in x)
def canonical(x):return _canonical(x)
def sign(key,domain,value):
    return hmac.new(key,canonical(dict(domain=domain,value=value)),hashlib.sha256).hexdigest()
def equal(x,y):return type(x) is str and type(y) is str and hmac.compare_digest(x,y)
def exact(x,keys):return type(x) is dict and set(x)==set(keys)
def identity(report):
    return sha(canonical({k:report[k] for k in ('method','conditions','observation','repro_sha256','artifact_version')}))
def target(report):return sha(canonical({k:report[k] for k in ('method','conditions','artifact_version')}))
def validates(report):
    need(exact(report,'method conditions observation repro_sha256 artifact_version confidence warning revision supersedes'.split()))
    need(all(text(report[k]) for k in ('method','observation','artifact_version')))
    need(type(report['conditions']) is dict and 1<=len(report['conditions'])<=16 and all(text(k) and text(v) for k,v in report['conditions'].items()))
    need(hex64(report['repro_sha256']) and report['confidence'] in ('observed','reproduced') and type(report['warning']) is bool)
    need(type(report['revision']) is int and 1<=report['revision']<=MAX)
    need((report['revision']==1 and report['supersedes'] is None) or (report['revision']>1 and hex64(report['supersedes'])))
class Advisor:
    def __init__(self,run,profiles,worker_keys,verifier_keys,*,manifest=None,local_lane=None,synthetic=False):
        need(text(run) and type(profiles) is dict and 1<=len(profiles)<=1000 and set(profiles)==set(worker_keys) and verifier_keys and not set(worker_keys)&set(verifier_keys))
        keys=[*worker_keys.values(),*verifier_keys.values()]
        need(all(_key(k) for k in keys) and len({_effective_key(k) for k in keys})==len(keys))
        for lane,p in profiles.items():
            need(text(lane) and exact(p,['methods','versions','conditions']) and type(p['methods']) is list and type(p['versions']) is list and type(p['conditions']) is dict)
            need(all(text(x) for x in p['methods']+p['versions']) and all(text(k) and text(v) for k,v in p['conditions'].items()))
        if manifest is None:
            manifest=dict(run_id=run,workers=list(worker_keys),verifiers=list(verifier_keys),criteria=['q'],candidate_worker=next(iter(worker_keys)))
        _manifest_roles(manifest);need(manifest['run_id']==run and set(manifest['workers'])==set(worker_keys) and set(manifest['verifiers'])==set(verifier_keys))
        need(local_lane is None or local_lane in worker_keys);need(type(synthetic) is bool)
        self.manifest=json.loads(canonical(manifest));self.mh=sha(canonical(manifest));self.local_lane=local_lane;self.synthetic=synthetic;self.pending_prior={}
        self.run=run;self.profiles=json.loads(canonical(profiles));self.workers=dict(worker_keys);self.verifiers=dict(verifier_keys)
        self.records={};self.active={};self.seen={};self.delivery={};self.retracted=set()
    def report(self,producer,report,evidence):
        validates(report);need(producer in self.workers and type(evidence) is bytes and sha(evidence)==report['repro_sha256'])
        value=dict(run=self.run,manifest=self.mh,producer=producer,report=report)
        return dict(value,mac=sign(self.workers[producer],'ss/failure-report/v1',value))
    def witness(self,verifier,message,reproduction):
        need(verifier in self.verifiers and type(reproduction) is bytes)
        report=message['report'];rid=identity(report)
        # Witness explicitly commits to same reproduced result. Caller must
        # independently execute measurement; signing alone does not prove truth.
        value=dict(run=self.run,manifest=self.mh,verifier=verifier,report_sha256=sha(canonical(message)),identity=rid,reproduction_sha256=sha(reproduction),result='reproduced')
        return dict(value,mac=sign(self.verifiers[verifier],'ss/failure-witness/v1',value))
    def verify(self,message,evidence,witness=None,reproduction=None):
        need(exact(message,['run','manifest','producer','report','mac']) and message['run']==self.run and message['manifest']==self.mh and message['producer'] in self.workers)
        producer=message['producer'];report=message['report'];validates(report)
        value={k:message[k] for k in ('run','manifest','producer','report')};need(equal(message['mac'],sign(self.workers[producer],'ss/failure-report/v1',value)))
        need(type(evidence) is bytes and sha(evidence)==report['repro_sha256'])
        verified=False
        if witness is not None:
            need(exact(witness,['run','manifest','verifier','report_sha256','identity','reproduction_sha256','result','mac']) and witness['run']==self.run and witness['manifest']==self.mh and witness['verifier'] in self.verifiers)
            need(witness['result']=='reproduced' and witness['report_sha256']==sha(canonical(message)) and witness['identity']==identity(report))
            need(type(reproduction) is bytes and sha(reproduction)==witness['reproduction_sha256'] and reproduction==evidence)
            val={k:v for k,v in witness.items() if k!='mac'}
            need(equal(witness['mac'],sign(self.verifiers[witness['verifier']],'ss/failure-witness/v1',val)))
            verified=True
        return verified
    def matching(self,report):
        # Unknown profile never suppresses exact trials; warnings all recipients.
        if report['warning']:return set(self.profiles)
        return {lane for lane,p in self.profiles.items() if report['method'] in p['methods'] and report['artifact_version'] in p['versions'] and all(p['conditions'].get(k)==v for k,v in report['conditions'].items())}
    def accept(self,message,evidence,witness=None,reproduction=None,*,broadcast=False,journal=None):
        need(self.local_lane is None)
        return self._accept(message,evidence,witness,reproduction,broadcast=broadcast,journal=journal)
    def _accept(self,message,evidence,witness=None,reproduction=None,*,broadcast=False,journal=None,local=False):
        verified=self.verify(message,evidence,witness,reproduction)
        report=message['report'];rid=identity(report);tid=target(report);mid=sha(canonical(message));producer=message['producer']
        # Duplicate identity only suppresses exact same semantic witness, never
        # distinct observation or version. New verified evidence may upgrade it.
        if rid in self.retracted:return []
        old=self.records.get(rid)
        if mid in self.seen and (not verified or self.seen[mid]):return []
        prior=report['supersedes']
        previous_recipients=set()
        if prior is not None:
            need(prior in self.records and prior not in self.retracted and verified and old is None)
            previous=self.records[prior]
            need(previous['producer']==producer and report['revision']==previous['report']['revision']+1)
            # A correction must not alter scope/prior plan under the same ID.
            need(target(previous['report'])==tid and rid!=prior)
            previous_recipients=set(self.delivery.get(prior,()))
        elif old is not None:
            # Another identical observation cannot downgrade or hide a warning.
            if not verified or old['verified']:
                if not report['warning'] or old['report']['warning']:return []
        need(len(self.records)<MAX or old is not None)
        if old is not None and old['report']['warning'] and not report['warning']:return []
        recipients={self.local_lane} if local else ((set(self.profiles) if broadcast else self.matching(report))|previous_recipients)-{producer}
        already=set(self.delivery.get(rid,()))
        if old is not None and old['verified']==verified and old['report']['warning']==report['warning']:recipients-=already
        oid=None
        if not local and recipients and not self.synthetic:
            oid=self.bind_existing_offer(journal,message,recipients)
            need(oid is not None)
        if prior is not None:self.retracted.add(prior)
        self.seen[mid]=verified
        original_owner=old['producer'] if old else producer
        avoided=verified and report['confidence']=='reproduced' and report['observation'].startswith('FAIL:')
        avoided=avoided or bool(old and old['avoided'])
        self.records[rid]=dict(report=json.loads(canonical(report)),producer=original_owner,verified=verified or bool(old and old['verified']),avoided=avoided,message=json.loads(canonical(message)),witness=json.loads(canonical(witness)))
        self.active.setdefault(tid,set()).add(rid)
        self.delivery.setdefault(rid,set()).update(recipients)
        if local:return []
        payload=dict(report=message,witness=witness,evidence_b64=base64.b64encode(evidence).decode(),reproduction_b64=base64.b64encode(reproduction).decode() if reproduction is not None else None)
        scope=sha(canonical(sorted(recipients)))
        wires=[]
        for lane in sorted(recipients):
            route=dict(run=self.run,manifest=self.mh,recipient=lane,scope_sha256=scope,offer_id=oid,payload_sha256=sha(canonical(payload)))
            wires.append((lane,canonical(dict(route=route,payload=payload,mac=sign(self.workers[producer],'ss/failure-route/v2',route)))))
        return wires
    def ingest_delivery(self,wire,*,journal=None):
        need(self.local_lane is not None)
        message,evidence,witness,reproduction=decode_delivery(self,wire,journal=journal)
        r=message['report'];tid=target(r)
        if r['supersedes'] is not None and r['supersedes'] not in self.records:
            need(witness is not None)
            # Block stale advice while a newer validly signed correction lacks
            # its prior; never use the partial history to skip an exploration.
            self.pending_prior[sha(canonical(message))]=tid
            return {'status':'PENDING_PRIOR','warning':r['warning']}
        self._accept(message,evidence,witness,reproduction,local=True)
        self.pending_prior.pop(sha(canonical(message)),None)
        return {'status':'RECEIVED','warning':r['warning']}
    def advise(self,lane,method,conditions,artifact_version):
        need(self.local_lane is not None and lane==self.local_lane)
        tid=target(dict(method=method,conditions=conditions,artifact_version=artifact_version))
        if tid in self.pending_prior.values():return 'CONFLICT_RETEST'
        candidates=[self.records[r] for r in self.active.get(tid,()) if r not in self.retracted and lane in self.delivery.get(r,())]
        # Multiple inconsistent observations remain unresolved, no vote winner.
        if len({x['report']['observation'] for x in candidates})>1:return 'CONFLICT_RETEST'
        if any(x['avoided'] for x in candidates):return 'AVOID_EXACT_REPEAT'
        return 'EXPLORE'
    def bind_existing_offer(self,journal,message,recipients):
        if journal is None or message.get('run')!=self.run or message.get('manifest')!=self.mh:return None
        scope=sha(canonical(sorted(recipients)))
        return self._bound_offer(journal,message,scope)
    def _bound_offer(self,journal,message,scope,offer_id=None,recipient=None):
        try:
            if sha(canonical(journal._manifest))!=self.mh or journal._mh!=self.mh:return None
            d=sha(canonical(message));matches=[]
            for env in journal.events():
                e=env['event']
                if (e['kind']=='offer' and e['run_id']==self.run and e['actor']==message['producer'] and e['evidence_sha256']==d
                    and sha(canonical(sorted(e['recipients'])))==scope and (offer_id is None or e['id']==offer_id)
                    and (recipient is None or recipient in e['recipients'])):matches.append(e['id'])
            return matches[0] if len(matches)==1 else None
        except Exception:return None
def decode_delivery(advisor,wire,*,journal=None):
    parsed=json.loads(wire);need(canonical(parsed)==wire and exact(parsed,['route','payload','mac']))
    route=parsed['route'];payload=parsed['payload']
    need(exact(route,['run','manifest','recipient','scope_sha256','offer_id','payload_sha256']) and route['run']==advisor.run and route['manifest']==advisor.mh and route['recipient']==advisor.local_lane and advisor.local_lane is not None and hex64(route['scope_sha256']))
    need(exact(payload,['report','witness','evidence_b64','reproduction_b64']) and route['payload_sha256']==sha(canonical(payload)))
    message=payload['report'];need(message.get('producer') in advisor.workers and equal(parsed['mac'],sign(advisor.workers[message['producer']],'ss/failure-route/v2',route)))
    evidence=base64.b64decode(payload['evidence_b64'],validate=True)
    reproduction=base64.b64decode(payload['reproduction_b64'],validate=True) if payload['reproduction_b64'] is not None else None
    advisor.verify(message,evidence,payload['witness'],reproduction)
    if not advisor.synthetic:
        need(text(route['offer_id']) and advisor._bound_offer(journal,message,route['scope_sha256'],route['offer_id'],advisor.local_lane)==route['offer_id'])
    else:need(route['offer_id'] is None)
    return message,evidence,payload['witness'],reproduction
def wire_cost(deliveries,run,lane_keys):
    """Canonical application model, report+witness plus signed receipt; no TCP claim."""
    total=0
    for lane,wire in deliveries:
        ack=dict(run=run,recipient=lane,wire_sha256=sha(wire),status='received')
        total+=len(wire)+len(canonical(dict(ack,mac=sign(lane_keys[lane],'ss/failure-delivery/v1',ack))))
    return total
