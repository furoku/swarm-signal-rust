import json,sys,pathlib,os
here=pathlib.Path(__file__).resolve()
candidates=[pathlib.Path(os.environ['SWARM_REFERENCE_ROOT'])] if 'SWARM_REFERENCE_ROOT' in os.environ else [a / suffix for a in here.parents for suffix in ('candidate/skills/swarm-signal/scripts','skills/swarm-signal/scripts')]
root=next((p for p in candidates if (p/'route_ledger.py').is_file() and (p/'receipt_ledger.py').is_file()),None)
if root is None: raise RuntimeError('Set SWARM_REFERENCE_ROOT to the reference scripts directory')
sys.path.insert(0,str(root));os.environ['SWARM_NATIVE_ROUTE']='0' 
from route_ledger import RoutedReceiptLedger
from receipt_ledger import ReceiptLedger
ledger=None;routed=False
for line in sys.stdin:
 try:
  q=json.loads(line);op=q.pop('op')
  if op=='open':
   spec=q.get('spec');routed=q.get('routed',spec is not None and 'profiles' in spec);cls=RoutedReceiptLedger if routed else ReceiptLedger
   ledger=cls(sys.argv[1],spec);r={'opened':True}
  elif op=='close':ledger.close();ledger=None;r={'closed':True}
  else:r=getattr(ledger,op)(**q)
  res={'ok':True,'result':r}
 except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as e:res={'ok':False,'error':str(e)}
 print(json.dumps(res,ensure_ascii=False,sort_keys=True,separators=(',',':')),flush=True)
