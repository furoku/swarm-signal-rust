import copy,json,unittest,tempfile,pathlib,subprocess,sys
from usage_receipts import aggregate,load_json,MAX_VALUE

def h(n):return f'{n:064x}'
def count(v):return {"value":v,"reason":None if v is not None else "not observed"}
def expected(n,phase="exploration",retry=0,parent=None):
 return {"attempt_id":f"a{n}","scope":"job","model":"m1","provider":"p1","lane":"L1","phase":phase,"retry":retry,"retry_of":parent,"request_id":None}
def receipt(n,inp=100,cached=45,out=20,total=120,cost=5,currency="JPY",start=10,end=30,active=15,waiting=5,clock="host-e1"):
 return {"attempt_id":f"a{n}","plan_sha256":h(1),"run_sha256":h(2),"state":"terminal","measurement_kind":"synthetic","evidence_sha256":h(100+n),"receipt_id":f"r{n}","request_id":None,
 "tokens":dict(input_total=count(inp),cached_input=count(cached),output_total=count(out),total_tokens=count(total)),
 "cost":{"minor_units":cost,"currency":currency,"reason":None if cost is not None else "not reported"},
 "timing":{"clock_id":clock,"start_ns":count(start),"end_ns":count(end),"active_ns":count(active),"waiting_ns":count(waiting),"evidence_sha256":h(200+n)}}
def demo():
 return {"version":1,"kind":"synthetic","plan_sha256":h(1),"run_sha256":h(2),
 "expected":[expected(1),expected(2,"verification"),expected(3,"exploration",1,"a1")],
 "observations":[receipt(1),receipt(2,cost=3,currency="USD",start=20,end=40),receipt(3,start=40,end=60)],
 "run_timing":{"clock_id":"host-e1","start_ns":count(0),"end_ns":count(70),"evidence_sha256":h(8)}}
class Tests(unittest.TestCase):
 def test_known(self):
  p=demo();orig=copy.deepcopy(p);r=aggregate(p);self.assertEqual(orig,p)
  self.assertEqual(r["coverage"]["status"],"COMPLETE_UNVERIFIED")
  self.assertEqual(r["overall"]["tokens"]["total_tokens"]["actual_total"],360)
  self.assertEqual(r["overall"]["tokens"]["cached_input"]["actual_total"],135)
  self.assertEqual(r["overall"]["cost"]["known_subtotals"],{"JPY":10,"USD":3})
  self.assertEqual(r["overall"]["timing"]["active_ns"]["actual_total"],45)
  self.assertEqual(r["run_wall_elapsed_ns"],70)
  self.assertEqual(r["by_phase"]["exploration"]["attempts"],2)
  self.assertEqual(r["overall"]["retries"],1)
 def test_unknown_partial(self):
  p=demo();p["observations"]=[receipt(1,inp=None,cached=20,out=10,total=None,cost=None,currency=None)]
  r=aggregate(p);self.assertEqual(r["coverage"]["missing"],2)
  m=r["overall"]["tokens"]["total_tokens"];self.assertEqual(m["known_subtotal_lower_bound"],30);self.assertIsNone(m["actual_total"])
  self.assertEqual(r["overall"]["cost"]["unknown_attempts"],3)
 def test_cache_consistency(self):
  for kwargs in (dict(inp=2,cached=3),dict(total=119),dict(inp=None,cached=50,out=30,total=70),dict(inp=True),dict(inp=-1)):
   p=demo();p["observations"][0]=receipt(1,**kwargs)
   with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):aggregate(p)
 def test_independent_total_and_currency(self):
  p=demo();p["observations"][0]=receipt(1,inp=None,cached=10,out=20,total=80)
  r=aggregate(p);self.assertEqual(r["overall"]["tokens"]["total_tokens"]["actual_total"],320);self.assertIsNone(r["overall"]["tokens"]["input_total"]["actual_total"])
  self.assertEqual(r["overall"]["cost"]["known_subtotals"],{"JPY":10,"USD":3})
 def test_duplicate_and_replay(self):
  p=demo();base=aggregate(p)
  p["observations"].append(copy.deepcopy(p["observations"][0]));self.assertEqual(aggregate(p),base)
  p["observations"][-1]["cost"]["minor_units"]=9
  with self.assertRaises(ValueError):aggregate(p)
  p=demo();p["observations"][0]["plan_sha256"]=h(9)
  with self.assertRaises(ValueError):aggregate(p)
  p=demo();p["observations"][1]["receipt_id"]="r1"
  with self.assertRaises(ValueError):aggregate(p)
 def test_pending_and_order(self):
  p=demo();p["observations"][1]={"attempt_id":"a2","plan_sha256":h(1),"run_sha256":h(2),"state":"pending"}
  r=aggregate(p);self.assertEqual(r["coverage"]["pending"],1);self.assertEqual(r["coverage"]["missing"],0);self.assertEqual(r["coverage"]["status"],"INCOMPLETE")
  p["expected"].reverse();p["observations"].reverse();self.assertEqual(aggregate(p),r)
 def test_timing_bounds(self):
  for kwargs in (dict(start=30,end=20),dict(active=25),dict(end=100),dict(clock=None)):
   p=demo();p["observations"][0]=receipt(1,**kwargs)
   with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):aggregate(p)
  p=demo();p["run_timing"]={"clock_id":None,"start_ns":count(None),"end_ns":count(None),"evidence_sha256":None}
  self.assertIsNone(aggregate(p)["run_wall_elapsed_ns"])
 def test_overflow_schema_and_unknown_reason(self):
  p=demo();p["observations"]=[receipt(1,inp=MAX_VALUE,cached=0,out=1,total=None)]
  with self.assertRaises(ValueError):aggregate(p)
  for k,v in [("state","oops"),("extra",0),("run_sha256",h(4))]:
   p=demo();p["observations"][0][k]=v
   with self.assertRaises(ValueError):aggregate(p)
  p=demo();p["observations"][0]["tokens"]["input_total"]=dict(value=None,reason=None)
  with self.assertRaises(ValueError):aggregate(p)
 def test_measurement_kind_and_retry(self):
  p=demo();p["kind"]="real"
  with self.assertRaises(ValueError):aggregate(p)
  p=demo();p["expected"][2]["retry_of"]="a2"
  with self.assertRaises(ValueError):aggregate(p)
 def test_actual_measurement_and_zero(self):
  p=demo();p["kind"]="real"
  for r in p["observations"]:r["measurement_kind"]="provider_receipt"
  p["observations"][0]["cost"]["minor_units"]=0
  self.assertEqual(aggregate(p)["overall"]["cost"]["known_subtotals"],{"JPY":5,"USD":3})
  p["observations"][0]["measurement_kind"]="local_timing"
  with self.assertRaises(ValueError):aggregate(p)
  p["observations"][0]["tokens"]={k:count(None) for k in p["observations"][0]["tokens"]}
  p["observations"][0]["cost"]={"minor_units":None,"currency":"JPY","reason":"not observed"}
  r=aggregate(p);self.assertEqual(r["overall"]["cost"]["unknown_reasons"],{"not observed":1})
  self.assertIsNone(r["overall"]["cost"]["actual_totals_by_currency"])
 def test_identity_and_aggregate_overflow(self):
  p=demo();p["expected"][0]["request_id"]="req-1";p["observations"][0]["request_id"]="req-2"
  with self.assertRaises(ValueError):aggregate(p)
  p=demo();p["observations"][0]=receipt(1,inp=MAX_VALUE,cached=0,out=0,total=MAX_VALUE)
  with self.assertRaises(ValueError):aggregate(p)
  p=demo();p["observations"][0]["timing"]["evidence_sha256"]=None
  with self.assertRaises(ValueError):aggregate(p)
 def test_provider_request_identity(self):
  for expected0,expected1,obs0,obs1 in (
      ("req1","req1","req1","req1"),
      ("req1",None,"req1","req1"),
      (None,None,"req1","req1"),
      ("req1",None,"req1",None)):
   p=demo()
   p["expected"][0]["request_id"]=expected0;p["expected"][1]["request_id"]=expected1
   p["observations"][0]["request_id"]=obs0;p["observations"][1]["request_id"]=obs1
   if obs1 is None: p["expected"][1]["request_id"]="req1";p["observations"].pop(1)
   with self.subTest(expected0=expected0,expected1=expected1,obs0=obs0,obs1=obs1),self.assertRaises(ValueError):aggregate(p)
  p=demo();p["expected"][1]["provider"]="p2"
  p["expected"][0]["request_id"]=p["expected"][1]["request_id"]="req1"
  p["observations"][0]["request_id"]=p["observations"][1]["request_id"]="req1"
  r=aggregate(p);self.assertEqual(r["coverage"]["unknown_request_ids"],1);self.assertFalse(r["coverage"]["request_identity_verified"])
  p=demo();p["expected"][0]["request_id"]="req-root";p["observations"][0]["request_id"]="req-root"
  p["expected"][2]["request_id"]="req-retry";p["observations"][2]["request_id"]="req-retry"
  self.assertEqual(aggregate(p)["overall"]["terminal_retries"],1)
 def test_timing_no_interval_overflow_and_epochs(self):
  p=demo();p["observations"]=[receipt(1,start=None,end=None,active=MAX_VALUE,waiting=1,clock=None)]
  with self.assertRaises(ValueError):aggregate(p)
  p=demo();p["observations"][0]=receipt(1,start=100,end=120,clock="unrelated-epoch")
  self.assertEqual(aggregate(p)["run_wall_elapsed_ns"],70)
  p=demo();p["run_timing"]={"clock_id":None,"start_ns":count(None),"end_ns":count(None),"evidence_sha256":None}
  r=aggregate(p);self.assertIsNone(r["run_wall_elapsed_ns"])
 def test_raw_cli(self):
  good=json.dumps(demo());bad=good.replace('"value": 100','"value": 1, "value": 100',1)
  with self.assertRaises(ValueError):load_json(bad)
  with self.assertRaises(ValueError):load_json('{"x":NaN}')
  with tempfile.TemporaryDirectory() as d:
   f=pathlib.Path(d)/"input.json";f.write_text(good)
   r=subprocess.run([sys.executable,"-B",str(pathlib.Path(__file__).with_name("usage_receipts.py")),str(f)],capture_output=True,text=True)
   self.assertEqual(r.returncode,0);self.assertEqual(json.loads(r.stdout)["kind"],"synthetic")
   f.write_text(bad);r=subprocess.run([sys.executable,"-B",str(pathlib.Path(__file__).with_name("usage_receipts.py")),str(f)],capture_output=True,text=True)
   self.assertEqual(r.returncode,2);self.assertEqual(r.stdout,"")
if __name__=="__main__":unittest.main()
