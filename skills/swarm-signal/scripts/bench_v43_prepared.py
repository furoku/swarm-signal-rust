"""Paired opt-in prepared signing vs exact baseline, local synthetic only."""
import gc,hashlib,json,statistics,sys,time,tracemalloc
from pathlib import Path
from test_fixtures import baseline_auth_gate as base
import auth_gate as candidate
from test_prepared_signing import fixture,chain
def sha(b):return hashlib.sha256(b).hexdigest()
def timed(m,k,prepared):
    start=time.process_time_ns();out=chain(m,k,prepared);return time.process_time_ns()-start,out
def alloc(m,k,prepared):
    gc.collect();tracemalloc.start()
    try:
        out=chain(m,k,prepared);current,peak=tracemalloc.get_traced_memory();return dict(current_bytes=current,peak_bytes=peak),out
    finally:tracemalloc.stop()
results={}
for n in (4,20,50,100):
    m,k=fixture(n)
    a=chain(m,k);b=chain(m,k,True);exact=base._canonical(a);assert exact==candidate._canonical(b)
    pairs=[]
    for i in range(9):
        rows=[None,None]
        for j in ((0,1) if i%2==0 else (1,0)):rows[j]=timed(m,k,bool(j))
        assert base._canonical(rows[0][1])==candidate._canonical(rows[1][1])==exact
        pairs.append([x[0] for x in rows])
    a_ns,b_ns=[statistics.median(p[j] for p in pairs) for j in (0,1)]
    allocations=[]
    for j in (0,1):
        x,out=alloc(m,k,bool(j));assert base._canonical(out)==exact;allocations.append(x)
    results[str(n)]=dict(logical_workers=n,signed_envelopes=5*n,baseline_cpu_ns=a_ns,prepared_cpu_ns=b_ns,relative_gain=1-b_ns/a_ns,
        paired_relative_gain=statistics.median(1-y/x for x,y in pairs),pairs_cpu_ns=pairs,baseline_allocation=allocations[0],prepared_allocation=allocations[1],
        exact_envelope_bytes=len(exact),exact_envelope_sha256=sha(exact),manifest_sha256=sha(base._canonical(m)))
print(json.dumps(dict(scope='synthetic logical signing workload, not actual LLM agents; opt-in only',method='one warmup per path, 9 alternating process CPU pairs, identical inputs/outputs; preparation included once per batch; actor-chain digest included both; tracemalloc separate current+peak Python allocations (not RSS)',interpreter=sys.version,baseline_sha256=sha(Path(base.__file__).read_bytes()),candidate_sha256=sha(Path(candidate.__file__).read_bytes()),results=results),sort_keys=True,indent=2))
