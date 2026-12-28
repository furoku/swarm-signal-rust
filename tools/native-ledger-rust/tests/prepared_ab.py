"""Compare two native binaries on alternating order and verify journal parity."""
import sys,pathlib,tempfile,json,statistics
import parity
if len(sys.argv)!=3:raise SystemExit('usage: prepared_ab.py BASELINE PREPARED')
result=[]
for n in (4,20,100):
 ops=parity.fixture(n);samples=[]
 for i in range(7):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d);x={}
   for k in ('index','prepared') if i%2==0 else ('prepared','index'):
    binary=sys.argv[1 if k=='index' else 2]
    x[k]=parity.run_one([binary],p/(k+'.db'),ops)
   parity.compare(x['index'],x['prepared'],ops)
   samples.append({k:{'wall_ns':v['wall_ns'],'rss':v['rss']} for k,v in x.items()})
 med=lambda k:statistics.median(x[k]['wall_ns'] for x in samples)/1e6
 row={'n':n,'index_ms':med('index'),'prepared_ms':med('prepared'),'ratio':med('index')/med('prepared'),'samples':samples,'parity':True};result.append(row);print({k:v for k,v in row.items() if k!='samples'},flush=True)
pathlib.Path('prepared-ab-results.json').write_text(json.dumps(result,indent=2))
