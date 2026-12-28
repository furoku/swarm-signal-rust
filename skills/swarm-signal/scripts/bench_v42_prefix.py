"""Matched actual cached Journal feed benchmark with exact output equality."""
import hashlib,importlib.util,json,pathlib,statistics,tempfile,time
from contextlib import ExitStack,closing
from unittest.mock import patch
import journal_gate as candidate
from test_cached_page import large_fixture,M,KEYS,ART
from transport_gate import _advance_feed_anchor
HERE=pathlib.Path(__file__).resolve().parent
BASE=HERE/"test_fixtures"/"baseline_journal_gate.py"
spec=importlib.util.spec_from_file_location("baseline_journal",BASE);baseline=importlib.util.module_from_spec(spec);spec.loader.exec_module(baseline)
ZERO="0"*64
def measure(module,j,expected,limit):
    j.feed("A",0,1,ZERO)
    orig=module._feed_prefix_bytes;count=0;calls=0
    def instrument(bodies,*a,**kw):
        nonlocal count,calls
        calls+=1
        def rows():
            nonlocal count
            for body in bodies:count+=1;yield body
        return orig(rows(),*a,**kw)
    got=[];cursor=0;anchor=ZERO
    started=time.process_time_ns();wall=time.monotonic_ns()
    with patch.object(module,"_feed_prefix_bytes",instrument):
        while True:
            n,page=j.feed("A",cursor,limit,anchor);assert n==len(expected)
            got.extend(page)
            if not page:break
            cursor+=len(page);anchor=_advance_feed_anchor(anchor,page)
    cpu=time.process_time_ns()-started;elapsed=time.monotonic_ns()-wall
    assert got==expected and anchor==_advance_feed_anchor(ZERO,expected)
    return {"cpu_ns":cpu,"wall_ns":elapsed,"prefix_frames_hashed":count,"prefix_calls":calls,"final_anchor":anchor,
            "exact_output_sha256":hashlib.sha256(json.dumps(got,sort_keys=True,separators=(",",":")).encode()).hexdigest()}
def main():
    fixtures=large_fixture(1000);expected=[e for e in fixtures if e["event"]["id"]!="hB"];runs=[]
    with tempfile.TemporaryDirectory() as d,ExitStack() as ctx:
        mods=(baseline,candidate);js=[ctx.enter_context(closing(m.Journal(pathlib.Path(d)/str(i),M,KEYS))) for i,m in enumerate(mods)]
        for j in js:
            for e in fixtures:assert j.append(e)["status"]=="ACCEPTED"
            assert j.audit(ART)["status"]=="PASS"
        for limit in (1,20,100):
            for rep in range(3):
                pair={}
                for index in (rep%2,1-rep%2):
                    pair["baseline" if index==0 else "candidate"]=measure(mods[index],js[index],expected,limit)
                assert pair["baseline"]["exact_output_sha256"]==pair["candidate"]["exact_output_sha256"]
                assert pair["baseline"]["final_anchor"]==pair["candidate"]["final_anchor"]
                assert pair["candidate"]["prefix_frames_hashed"]==len(expected)
                runs.append(dict(limit=limit,repeat=rep,**pair))
        for j in js:
            try:j.feed("A",len(expected),1,"1"*64)
            except ValueError:pass
            else:raise AssertionError("bad anchor accepted")
    agg={}
    for limit in (1,20,100):
        rows=[r for r in runs if r["limit"]==limit]
        b=statistics.median(r["baseline"]["cpu_ns"] for r in rows);c=statistics.median(r["candidate"]["cpu_ns"] for r in rows)
        agg[str(limit)]={"baseline_median_cpu_ns":b,"candidate_median_cpu_ns":c,"reduction_pct":100*(1-c/b),
                         "baseline_frames":rows[0]["baseline"]["prefix_frames_hashed"],"candidate_frames":rows[0]["candidate"]["prefix_frames_hashed"]}
    print(json.dumps({"baseline_sha256":hashlib.sha256(BASE.read_bytes()).hexdigest(),"candidate_sha256":hashlib.sha256((HERE/"journal_gate.py").read_bytes()).hexdigest(),
      "fixture_sha256":hashlib.sha256(json.dumps(fixtures,sort_keys=True,separators=(",",":")).encode()).hexdigest(),"events":len(fixtures),"recipient_events":len(expected),
      "repeats":3,"actual_certificates":"PASS both","bad_anchor_rejected":True,"samples":runs,"aggregate":agg,
      "scope":"actual local anchored feed, paired process CPU, instrumented prefix frames. No TCP or LLM performance claim."},indent=2,sort_keys=True))
if __name__=="__main__":main()
