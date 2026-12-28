"""Bounded local observer using accepted isolated snapshots and source-local ledger APIs.
No new transport, host control, cross-source winner, or global atomic snapshot.
"""
import argparse,base64,datetime,json,time,sqlite3
from pathlib import Path
from route_ledger import RoutedReceiptLedger
from swarm_cli import isolated_snapshot
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def digest(x):return base64.urlsafe_b64decode(x+'=').hex()
def read_route(path):
    path=Path(path)
    if not path.is_file():raise FileNotFoundError('source absent')
    with isolated_snapshot(path) as copy:
        with RoutedReceiptLedger(copy) as r:
            report=r.report(); rows=[]; cur=0
            while True:
                q=r.observe(cur,1000);rows.extend(q['events'])
                if q['next_cursor']==cur:break
                cur=q['next_cursor']
                if len(rows)>20000:raise ValueError('bounded event count')
            route_rows=[];rc=0
            while True:
                q=r.observe_routes(rc,1000);route_rows.extend(q['events'])
                if q['next_cursor']==rc:break
                rc=q['next_cursor']
                if len(route_rows)>20000:raise ValueError('bounded route count')
            profiles=q['profiles'];ids={};facts={};receipts=[];ado=[];ver=[];warnings=[]
            for row in rows:
                k,w,s,t,*a=row['event']['e'];i=f'{w}:{s}';n=row['cursor'];ids[n]=i
                if k=='o':facts[n]=[a[0],i,w,a[1],a[2],a[3],digest(a[4])]
                elif k=='r':receipts.append([i,w,facts[a[0]][0]])
                elif k=='a':ado.append([i,w,ids[a[0]],digest(a[1]),a[2],'adopted' if a[3] else 'rejected'])
                elif k=='v':ver.append([i,w,ids[a[0]],a[1],a[2]])
            for row in route_rows:
                e=row['event']
                if e[0]=='o' and e[-1]:
                    f=facts[e[1]];eligible=[w for w,p in profiles.items() if w!=f[2] and f[3] in p['topics']]
                    hits={x[1]:x[0] for x in receipts if x[2]==f[0]}
                    warnings.append({'fact':f[0],'eligible_receipts':[[w,hits.get(w)] for w in eligible]})
            return {'offers':list(facts.values()),'receipts':receipts,'adoptions':ado,'verdicts':ver,'warnings':warnings,
                    'counts':{k:report[k] for k in ('offers','receipts','verified_adoptions','rejected_adoptions','unverified_adoptions','failed_verifications')},'cursor':[cur,rc]}
def refresh(sources,last):
    current={}
    for name,path in sources.items():
        seen=utc()
        try:
            data=read_route(path);t=utc();last[name]={'observed_at':t,'data':data}
            current[name]={'status':'observed','observed_at':t,'current':data}
        except FileNotFoundError:
            current[name]={'status':'unavailable','observed_at':seen,'current':None,'reason':'source absent','last_known':last.get(name)}
        except (OSError,ValueError,TypeError,KeyError,IndexError,RuntimeError,sqlite3.Error):
            current[name]={'status':'unavailable','observed_at':seen,'current':None,'reason':'source unstable or invalid','last_known':last.get(name)}
    return {'scope':'source-local snapshot; received != applied != independently verified; not live worker health','sources':current}
def main():
    p=argparse.ArgumentParser();p.add_argument('--source',action='append',required=True);p.add_argument('--iterations',type=int,default=1);p.add_argument('--interval',type=float,default=.5);a=p.parse_args()
    if not 1<=a.iterations<=600 or not .1<=a.interval<=10:p.error('bounded iterations/interval')
    src={}
    for x in a.source:
        name,sep,path=x.partition('=')
        if not sep or not name or name in src or len(name)>100 or not path:p.error('unique alias=path')
        src[name]=path
    if not 1<=len(src)<=16:p.error('bounded sources')
    history={}
    for i in range(a.iterations):
        print(json.dumps(refresh(src,history),separators=(',',':'),ensure_ascii=False),flush=True)
        if i+1<a.iterations:time.sleep(a.interval)
if __name__=='__main__':main()
