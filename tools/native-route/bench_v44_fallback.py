"""Recovered minimal matched fallback probe after workspace rollback."""
import argparse,hashlib,json,os,pathlib,platform,resource,shutil,statistics,subprocess,sys,tempfile,time
HERE=pathlib.Path(__file__).resolve().parent
BASE=HERE.parents[1]
SCRIPTS=BASE/"skills/swarm-signal/scripts"
NATIVE=BASE/"tools/native-route"
SIZES=(4,20,50,100)
def wire(x):return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
def digest(x):return hashlib.sha256(wire(x)).hexdigest()
def file_sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(ok,msg):
 if not ok:raise AssertionError(msg)
def fixture(n):
 workers=[f"w{i:03d}" for i in range(n)]
 profiles={w:{"topics":[f"t{i%4}",f"t{(i+1)%4}"],"tags":["common",f"tag{i%3}"]} for i,w in enumerate(workers)}
 offers=[]
 for i,w in enumerate(workers):
  for j in range(3):
   offers.append({"worker":w,"seq":j+2,"fact_id":f"f{i:03d}-{j}","topic":f"t{(i+j)%4}","claim":f"synthetic claim {i:03d}-{j}",
     "evidence_ref":f"synthetic ref {i:03d}-{j}","evidence_sha256":hashlib.sha256(f"{i}:{j}".encode()).hexdigest(),
     "tags":["common",f"tag{(i+j)%3}"],"priority":"warning" if j==0 else "normal"})
 return {"spec":{"workers":workers,"verifiers":["v"],"profiles":profiles},"offers":offers,"pull_rounds":2,"limit":5,"replay":True}
def expected(f,w,received,limit):
 p=f["spec"]["profiles"][w];warnings=[];regular=[]
 for i,o in enumerate(f["offers"]):
  if o["worker"]==w or o["fact_id"] in received or o["topic"] not in p["topics"]:continue
  if o["priority"]=="warning":warnings.append((i,o["fact_id"]))
  else:
   score=len(set(p["tags"])&set(o["tags"]))
   if score:regular.append((-score,i,o["fact_id"]))
 ordered=[x[1] for x in warnings]+[x[2] for x in sorted(regular)];selected=ordered[:limit]
 return selected,max(0,len(warnings)-len(selected)),len(ordered)-len(selected)
def rss():
 val=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
 return val*1024 if platform.system()=="Linux" else val if platform.system()=="Darwin" else None
def case(n,opt):
 os.environ["SWARM_NATIVE_ROUTE"]="1" if opt else "0"
 sys.path.insert(0,str(SCRIPTS));from route_ledger import RoutedReceiptLedger
 f=fixture(n);transcript=[];received={w:set() for w in f["spec"]["workers"]}
 req_bytes=res_bytes=malformed=0
 def call(name,fn,*a,**kw):
  nonlocal req_bytes,res_bytes
  req_bytes+=len(wire({"op":name,"args":list(a),"kwargs":kw}));r=fn(*a,**kw)
  res_bytes+=len(wire(r));transcript.append({"op":name,"response":r});return r
 c=time.process_time_ns();t=time.monotonic_ns()
 with tempfile.TemporaryDirectory(prefix="ss44-recovered-") as directory:
  path=pathlib.Path(directory)/"route.db"
  with RoutedReceiptLedger(str(path),f["spec"]) as r:
   for w in f["spec"]["workers"]:call("hypothesis",r.hypothesis,w,1,"synthetic independent")
   for o in f["offers"]:call("offer",r.offer,**o)
   first={}
   for rnd in range(2):
    for w in f["spec"]["workers"]:
     ids,pw,pr=expected(f,w,received[w],f["limit"])
     reply=call("pull",r.pull,w,100+10*rnd,f["limit"],request_id=f"round-{rnd}")
     got=[x["fact"]["fact_id"] for x in reply["receipts"]]
     check(got==ids and reply["pending_warnings"]==pw and reply["pending_relevant"]==pr,"independent oracle mismatch")
     received[w].update(got)
     if rnd==0:first[w]=reply
   for w in f["spec"]["workers"]:
    check(call("pull",r.pull,w,100,f["limit"],request_id="round-0")==first[w],"replay mismatch")
   before=r.report()
   for bad in (lambda:r.pull(f["spec"]["workers"][0],200,True),lambda:r.pull(f["spec"]["workers"][0],200,51),
               lambda:r.offer(**dict(f["offers"][0],priority="unapproved"))):
    try:bad()
    except ValueError:malformed+=1
    else:raise AssertionError("malformed input accepted")
    check(r.report()==before,"malformed input changed report")
   native=r.native_status();final=r.report()
   norm_events=[];actual_bytes=norm_bytes=0;cursor=0
   while True:
    page=r.observe(cursor,limit=1000)
    if not page["events"]:break
    for row in page["events"]:
     actual_bytes+=len(row["wire"].encode());ev=json.loads(row["wire"]);check(ev==row["event"],"receipt wire mismatch")
     ev["e"][3]=0;norm_bytes+=len(wire(ev));norm_events.append(ev)
    cursor=page["next_cursor"]
   route_events=[];cursor=0
   while True:
    page=r.observe_routes(cursor,limit=1000)
    if not page["events"]:break
    route_events.extend(page["events"]);cursor=page["next_cursor"]
   check(actual_bytes==final["ledger_wire_bytes"],"ledger actual byte accounting mismatch")
  with RoutedReceiptLedger(str(path)) as r:
   check(r.report()==final,"reopened report differs");reopened=r.native_status()
  db_bytes=path.stat().st_size
 check(not pathlib.Path(directory).exists(),"temporary cleanup failed")
 return {"n":n,"opt_in_requested":opt,"actual_backend":"Rust projection" if native["active"] else "Python","native_status":native,
  "reopened_native_status":reopened,"fixture_sha256":digest(f),"cpu_ns":time.process_time_ns()-c,"wall_ns":time.monotonic_ns()-t,
  "peak_process_rss_bytes":rss(),"malformed_public_inputs_rejected":malformed,"serialized_wrapper_request_bytes":req_bytes,
  "serialized_wrapper_response_bytes":res_bytes,"stored_db_file_bytes_after_close":db_bytes,"report":final,"transcript":transcript,
  "normalized_events":norm_events,"route_events":route_events,"actual_event_bytes":actual_bytes,"normalized_event_bytes":norm_bytes,
  "timestamp_encoding_overhead_bytes":actual_bytes-norm_bytes,"temporary_cleanup_verified":True}
def semantic(z):
 r=dict(z["report"]);r["latency"]={k:v for k,v in r["latency"].items() if k!="p50_seconds"}
 for k in ("wire_bytes","ledger_wire_bytes","total_communication_bytes"):r[k]-=z["timestamp_encoding_overhead_bytes"]
 return r
def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--case",type=int,choices=SIZES);p.add_argument("--opt",type=int,choices=(0,1),default=0);p.add_argument("--repeats",type=int,choices=(1,3),default=3);a=p.parse_args(argv)
 if a.case is not None:
  print(wire(case(a.case,bool(a.opt))).decode());return 0
 result=[]
 for n in SIZES:
  rows=[]
  for rep in range(a.repeats):
   v={}
   for flag in ((0,1) if rep%2==0 else (1,0)):
    raw=subprocess.check_output([sys.executable,"-B",str(HERE/"route_compare.py"),"--case",str(n),"--opt",str(flag)])
    v[flag]=json.loads(raw)
   x,y=v[0],v[1]
   check(x["fixture_sha256"]==y["fixture_sha256"],"fixture differs")
   check(wire(x["transcript"])==wire(y["transcript"]),"API response bytes differ")
   check(wire(x["normalized_events"])==wire(y["normalized_events"]),"non-time receipt wire differs")
   check(wire(x["route_events"])==wire(y["route_events"]),"route journal wire differs")
   check(wire(semantic(x))==wire(semantic(y)),"non-time report differs")
   check(x["serialized_wrapper_request_bytes"]==y["serialized_wrapper_request_bytes"] and x["serialized_wrapper_response_bytes"]==y["serialized_wrapper_response_bytes"],"wrapper bytes differ")
   equal=wire(x["report"])==wire(y["report"])
   for z in (x,y):
    for field in ("transcript","normalized_events","route_events"):z[field+"_sha256"]=digest(z.pop(field))
    z["report_sha256"]=digest(z["report"]);z["child_reaped"]=True
   rows.append({"repeat":rep+1,"opt_out":x,"opt_in":y,"exact_response_bytes":True,"exact_non_timing_report_bytes":True,"full_report_bytes_equal":equal})
  result.append({"n":n,"samples":rows,"cpu_ms_p50":{k:statistics.median(x[k]["cpu_ns"] for x in rows)/1e6 for k in ("opt_out","opt_in")},
   "wall_ms_p50":{k:statistics.median(x[k]["wall_ns"] for x in rows)/1e6 for k in ("opt_out","opt_in")},
   "rss_bytes_p50":{k:statistics.median(x[k]["peak_process_rss_bytes"] for x in rows) for k in ("opt_out","opt_in")}})
 actual_native=all(row["opt_in"]["native_status"]["active"] for x in result for row in x["samples"])
 build=NATIVE/"build"
 print(json.dumps({"version":1,"scope":"actual rerun after rollback, synthetic local route ledger, no real LLM or measured network",
   "availability":{"rustc_path":shutil.which("rustc"),"library_exists":(build/"libroute.so").is_file(),"manifest_exists":(build/"manifest.json").is_file(),
      "host":platform.system()+" "+platform.machine(),"source_sha256":{str(p.relative_to(BASE)):file_sha(p) for p in (SCRIPTS/"route_ledger.py",SCRIPTS/"receipt_ledger.py",SCRIPTS/"native_adapter.py",NATIVE/"src/route_ffi.rs",NATIVE/"src/route.rs")}},
   "native_comparison_available":actual_native,"native_comparison_unknown_reason":None if actual_native else "optional adapter did not activate; opt-in actual Python fallback, not Rust",
   "transport_bytes":None,"transport_bytes_unknown_reason":"direct local API no transport instrumented","samples":result},sort_keys=True,indent=2))
 return 0
if __name__=="__main__":raise SystemExit(main())
