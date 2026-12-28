import json,time
from hashlib import sha256
from failure import Advisor,canonical,sha,wire_cost,decode_delivery
def oracle(method,version,condition):
    # Deliberately deterministic hard fixture, not a real AI task. Distinct
    # alternate methods always produce a valid observation in this toy oracle.
    observation='FAIL: singular branch' if method in ('m0','m1') else 'PASS: alternate branch'
    return canonical(dict(method=method,version=version,condition=condition,result=observation)),observation
def reproduce(method,version,condition):
    # Independent method: direct fixed mathematical singularity calculation
    # encoded as the same canonical result, rather than calling oracle().
    matrix=[[1,2],[2,4]] if method in ('m0','m1') else [[1,2],[2,5]]
    determinant=matrix[0][0]*matrix[1][1]-matrix[0][1]*matrix[1][0]
    observation='FAIL: singular branch' if determinant==0 else 'PASS: alternate branch'
    return canonical(dict(method=method,version=version,condition=condition,result=observation))
def experiment(n,policy):
    workers=[f'L{i}' for i in range(n)];keys={a:sha256(('worker-'+a).encode()).digest() for a in workers};v={'V':sha256(b'verifier').digest()}
    versions=['v1','v2','v3'];profiles={a:dict(methods=['m'+str(i%2)],versions=versions,conditions={'shape':'hard'}) for i,a in enumerate(workers)}
    a=Advisor('benchmark',profiles,keys,v,synthetic=True); inbox={lane:Advisor('benchmark',profiles,keys,v,local_lane=lane,synthetic=True) for lane in workers}
    trials=0;repeat=0;communications=0;deliveries=0;solved=0;verification_trials=0;warnings=0
    def publish(producer,method,version,warning=False):
        nonlocal communications,deliveries,verification_trials,warnings
        data,obs=oracle(method,version,{'shape':'hard'})
        r=dict(method=method,conditions={'shape':'hard'},observation=obs,repro_sha256=sha(data),artifact_version=version,confidence='reproduced',warning=warning,revision=1,supersedes=None)
        m=a.report(producer,r,data);repro=reproduce(method,version,r['conditions']);verification_trials+=1
        w=a.witness('V',m,repro)
        if policy!='none':
            ds=a.accept(m,data,w,repro,broadcast=policy=='broadcast')
            for lane,wire in ds:
                assert inbox[lane].ingest_delivery(wire)['status']=='RECEIVED'
            deliveries+=len(ds);communications+=wire_cost(ds,'benchmark',keys)
            if warning:warnings+=len(ds)
    for version in versions:
        # Early discovery by independent producers, then all other lanes still
        # consume exactly one exploration trial on either original or alternative.
        for g in range(2):
            publish(workers[g],f'm{g}',version);trials+=1
        for i,lane in enumerate(workers[2:],2):
            method='m'+str(i%2)
            if policy!='none' and inbox[lane].advise(lane,method,{'shape':'hard'},version)=='AVOID_EXACT_REPEAT':
                _,obs=oracle('alternate-'+lane,version,{'shape':'hard'});solved+=obs.startswith('PASS:')
            else:
                _,obs=oracle(method,version,{'shape':'hard'});repeat+=obs.startswith('FAIL:')
            trials+=1
    # One genuinely rare warning, not relevant to any declared method:
    # every other lane still receives it in both communicating policies.
    publish(workers[0],'rare-warning','v1',True);trials+=1
    return dict(workers=n,policy=policy,actual_exploration_trials=trials,independent_reproduction_trials=verification_trials,repeated_known_failures=repeat,alternate_successes=solved,application_bytes=communications,deliveries=deliveries,warning_recipients=warnings)
if __name__=='__main__':
    rows=[experiment(n,p) for n in (4,20,50,100) for p in ('none','broadcast','selective')]
    for n in (4,20,50,100):
        a,b,c=[r for r in rows if r['workers']==n]
        assert a['actual_exploration_trials']==b['actual_exploration_trials']==c['actual_exploration_trials']
        assert b['repeated_known_failures']==c['repeated_known_failures']==0
        assert b['warning_recipients']==c['warning_recipients']==n-1
        assert c['application_bytes']<b['application_bytes']
    print(json.dumps(rows,indent=2))
