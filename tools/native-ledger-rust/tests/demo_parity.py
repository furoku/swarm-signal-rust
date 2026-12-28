"""Offline native demo parity, not agent performance."""
import json,subprocess,sys,pathlib,os
here=pathlib.Path(__file__).resolve();roots=[pathlib.Path(os.environ["SWARM_REFERENCE_ROOT"])] if "SWARM_REFERENCE_ROOT" in os.environ else [a/s for a in here.parents for s in ("candidate/skills/swarm-signal/scripts","skills/swarm-signal/scripts")]
root=next(p for p in roots if (p/"signal_demo.py").is_file());sys.path.insert(0,str(root));from signal_demo import simulate
bin=str(here.parents[1]/'target/release/swarm-native-ledger-research');rows=[]
for n in (1,4,20,100,1000,10000):
 a=simulate(n);b=json.loads(subprocess.check_output([bin,'demo','--lanes',str(n)]))
 x=a.pop('elapsed_ms');y=b.pop('elapsed_ms');assert a==b,(n,a,b);rows.append({"lanes":n,"python_ms":x,"rust_ms":y,"parity":True})
for n in ('0','10001','-1','bad'):assert subprocess.run([bin,'demo','--lanes',n],capture_output=True).returncode!=0
print(rows);(here.parents[1]/"demo-parity-results.json").write_text(json.dumps({"scope":"deterministic offline demo fixture only; native reducer subset, not full toy Ledger API","results":rows,"invalid_lane_rejected":4},indent=2))
