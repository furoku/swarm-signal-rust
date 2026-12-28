"""Synthetic fixed workload. Bytes are actual serialized payload, not TLS/IP.
Both architectures produce identical global observation. No real agents/network.
"""
import json, random, hashlib, statistics, time, tracemalloc
from pathlib import Path
from pod_coordinator import Coordinator, Event, wire, digest

def fixture(n):
    rng=random.Random(230127+n)
    def payload(lane,seq):
        # deterministic, non-identical evidence, generated outside timing
        return f"lane {lane} observation {seq} " + rng.randbytes(512).hex()
    events=[]
    for lane in range(n):
        for seq,kind in enumerate(("progress","failure","candidate")):
            events.append(Event(lane,seq,kind,f"{kind} observation {lane}",payload(lane,seq),
                                score=-100 if lane==n-1 else 99,
                                reusable=kind=="failure" and lane==0))
    events.append(Event(n-1,3,"dissent","rare counterexample independent of score",payload(n-1,3)))
    return events

def decode(raw):
    r=json.loads(raw)
    ident=r.pop("id"); ehash=r.pop("evidence_sha")
    r["targets"]=tuple(r["targets"])
    e=Event(**r)
    if e.event_id!=ident or e.evidence_sha!=ehash:
        raise ValueError("bad event record")
    return e

def raw_messages(events):
    return [wire(e.record()) for e in events]

def root_flat(messages,n):
    c=Coordinator(n)
    for msg in messages:c.ingest(decode(msg))
    return c.public_digest(),c

def pod_phase(messages,n):
    # Models per-pod managers with all raw evidence kept locally.
    c=Coordinator(n)
    for msg in messages:c.ingest(decode(msg))
    packets=[wire({"type":"summary","data":s}) for s in c.snapshots()]
    packets += [wire({"type":"mandatory_fact","data":f}) for f in c.global_facts.values()]
    return packets,c

def root_hier(packets,n):
    pods={}
    facts={}
    for pkt in packets:
        r=json.loads(pkt); data=r["data"]
        if r["type"]=="summary":
            key=data["pod"]
            if key in pods:raise ValueError("duplicate pod summary")
            pods[key]=data
        elif r["type"]=="mandatory_fact":
            key=data["id"]
            if key in facts:raise ValueError("duplicate fact")
            facts[key]=data
        else:raise ValueError("unknown packet")
    if set(pods)!=set(range((n+7)//8)) or sum(p["lanes"] for p in pods.values())!=n:
        raise ValueError("missing pod")
    return digest({"pods":[pods[i] for i in sorted(pods)],"facts":facts}),(pods,facts)

def full_hier(events,n):
    # Keep distributed archives alive until observation complete; total peak
    # counts them, rather than dropping them before the root phase.
    packets,c=pod_phase(raw_messages(events),n)
    report=root_hier(packets,n)
    return report,c

def global_fanout(c):
    # Same final cross-fact delivery to every expected lane, no ack proof.
    # Hierarchical extra pod-to-root and root-to-pod links counted separately.
    both=[]
    root_to_pod=[]
    for f in c.global_facts.values():
        e=c.lookup(f["id"])
        pods=e.targets or tuple(range(len(c.pods)))
        for pi in pods:
            if pi!=e.lane//8:
                root_to_pod.append(wire({"recipient_pod":pi,"fact":f}))
            for lane in sorted(c.pods[pi].lanes):
                if lane!=e.lane:
                    both.append(wire({"recipient_lane":lane,"fact":f}))
    return sum(map(len,both)),sum(map(len,root_to_pod))

def size(messages):return sum(map(len,messages))

def medtime(fn,repeats=9):
    times=[]
    for i in range(repeats):
        t=time.perf_counter_ns()
        fn()
        times.append((time.perf_counter_ns()-t)/1e6)
    return round(statistics.median(times),4)

def peak(fn):
    tracemalloc.start()
    o=fn()
    _,p=tracemalloc.get_traced_memory()
    del o
    tracemalloc.stop()
    return p

def verify_archive(c,events):
    return all(c.lookup(e.event_id)==e for e in events)

def round_bench(n):
    ev=fixture(n)
    msgs=raw_messages(ev)
    flat_d,flatc=root_flat(msgs,n)
    hp,hc=pod_phase(msgs,n)
    hier_d,root_data=root_hier(hp,n)
    assert flat_d==hier_d==hc.public_digest()
    assert verify_archive(flatc,ev) and verify_archive(hc,ev)
    assert flatc.verify_archives() and hc.verify_archives()
    assert set(hc.global_facts)=={e.event_id for e in ev if e.must_share}
    mandatory_lane_bytes, extra_pod_bytes=global_fanout(hc)
    root_flat_bytes=size(msgs)
    root_hier_bytes=size(hp)
    # Wire includes all worker raw upload even in pods (retained evidence) and
    # identical targeted fact delivery to lanes. Hierarchy adds interpod overhead.
    flat_star_total=root_flat_bytes+mandatory_lane_bytes
    hier_total=root_flat_bytes+root_hier_bytes+extra_pod_bytes+mandatory_lane_bytes
    # Deliberately naive comparison, not existing SS's recipient-delta protocol.
    naive_full_broadcast=root_flat_bytes+n*root_flat_bytes
    return {
      "workers":n,"pods":len(hc.pods),"events":len(ev),"all_evidence_retrievable":True,
      "identical_global_digest":flat_d,"cross_facts":len(hc.global_facts),
      "same_required_fact_delivery_bytes":mandatory_lane_bytes,
      "root_ingress_bytes_flat":root_flat_bytes,"root_ingress_bytes_hier":root_hier_bytes,
      "total_wire_flat_star":flat_star_total,"total_wire_hier":hier_total,
      "total_wire_naive_full_broadcast":naive_full_broadcast,
      "root_flat_median_ms":medtime(lambda:root_flat(msgs,n)),
      "root_hier_median_ms":medtime(lambda:root_hier(hp,n)),
      "full_flat_median_ms":medtime(lambda:root_flat(raw_messages(ev),n)),
      "full_hier_median_ms":medtime(lambda:full_hier(ev,n)),
      "root_flat_peak_bytes":peak(lambda:root_flat(msgs,n)),
      "root_hier_peak_bytes":peak(lambda:root_hier(hp,n)),
      "full_flat_peak_bytes":peak(lambda:root_flat(raw_messages(ev),n)),
      "full_hier_peak_bytes":peak(lambda:full_hier(ev,n)),
      "candidate_hint_scope":"display only; low-score candidate still retrievable/eligible"
    }

if __name__=="__main__":
    out={"scope":"synthetic fixed outcomes; single process serialized bytes; no real agent/cancel/auth/cert claim",
         "topology":"pod size 8; all rare dissent and reusable failure forwarded; retained raw archives",
         "normalization":"same root projection and every lane's required fact delivery; flat star vs hierarchy; all-to-all naive shown separately",
         "data":[round_bench(n) for n in (4,20,50,100)]}
    print(json.dumps(out,indent=2,sort_keys=True))
