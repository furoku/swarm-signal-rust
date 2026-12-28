"""Pure deadline-aware work-conserving scheduling."""
from bisect import bisect_left,bisect_right
from heapq import heappop,heappush
from functools import lru_cache

def _slots(rows,capacity,horizon):
    ts=[]
    tick=0
    used=0
    for row in sorted(rows,key=lambda x:x[0]):
        a=row[0]
        if a>tick:
            tick,used=a,0
        if horizon is not None and tick>horizon: break
        ts.append(tick)
        used+=1
        if used==capacity:
            tick+=1
            used=0
    return ts

def _delta(row,t,horizon):
    a,d,w,ident=row
    late=max(0,t-d)
    if horizon is not None:
        # Remove the pending penalty as soon as a row is dispatched.
        late-=max(1,horizon-d+1)
    return (int(w and t<=d),int(not w and t<=d),-late if w else 0,-late if not w else 0)

def _small(rows,ts,horizon):
    n=len(rows)
    @lru_cache(None)
    def rec(mask):
        k=mask.bit_count()
        if k==len(ts): return (0,0,0,0),()
        t=ts[k]
        best=None
        for i,row in enumerate(rows):
            if mask>>i&1 or row[0]>t:continue
            s,path=rec(mask|1<<i)
            c=_delta(row,t,horizon)
            score=tuple(a+b for a,b in zip(s,c))
            if best is None or score>best[0]:
                best=score,(i,)+path
        return best
    path=rec(0)[1]
    return [(rows[i][3],t) for i,t in zip(path,ts)]

class _Range:
    def __init__(self,n):
        s=1
        while s<n:s*=2
        self.s=s
        self.lo=[(n,-1)]*(2*s)
        self.hi=[(-1,-1)]*(2*s)
    def set(self,p,l,r):
        p+=self.s
        self.lo[p]=(l,p-self.s)
        self.hi[p]=(r,p-self.s)
        while p>1:
            p//=2
            self.lo[p]=min(self.lo[2*p],self.lo[2*p+1])
            self.hi[p]=max(self.hi[2*p],self.hi[2*p+1])
    def query(self,l,r):
        l+=self.s;r+=self.s+1
        mn=(self.s,-1);mx=(-1,-1)
        while l<r:
            if l&1:
                mn=min(mn,self.lo[l]);mx=max(mx,self.hi[l]);l+=1
            if r&1:
                r-=1;mn=min(mn,self.lo[r]);mx=max(mx,self.hi[r])
            l//=2;r//=2
        return mn,mx

def _large(rows,ts,horizon):
    m=len(ts); n=len(rows)
    bounds=[(bisect_left(ts,a),bisect_right(ts,d)-1) for a,d,w,i in rows]
    owner=[-1]*m
    slot=[-1]*n
    # DSU predecessor of free slots, offset by 1.
    parent=list(range(m+1))
    def find(k):
        while parent[k]!=k:
            parent[k]=parent[parent[k]]
            k=parent[k]
        return k
    def occupy(p):
        parent[p+1]=find(p)
    tree=_Range(m)
    blocked=[]
    def is_blocked(l,r):
        k=bisect_right(blocked,(l,m))-1
        return k>=0 and blocked[k][1]>=r
    def block(l,r):
        k=bisect_left(blocked,(l,-1))
        if k and blocked[k-1][1]+1>=l:k-=1
        end=k
        while end<len(blocked) and blocked[end][0]<=r+1:
            x,y=blocked[end]
            l=min(l,x);r=max(r,y);end+=1
        blocked[k:end]=[(l,r)]
    def install(i,p):
        owner[p]=i;slot[i]=p;tree.set(p,*bounds[i])
    # Weighted matroid greedy: warnings first, then ordinary. Each
    # augmenting insertion preserves already accepted rows.
    for new in sorted(range(n),key=lambda i:(not rows[i][2],rows[i][1],-rows[i][0],rows[i][3])):
        L,R=bounds[new]
        if R<L or is_blocked(L,R):continue
        free=find(R+1)-1
        if free>=L:
            install(new,free);occupy(free);continue
        # No free slot directly. Explore the alternating interval closure.
        # A closed interval is a cheap impossibility certificate.
        lo,hi=tree.query(L,R)
        if lo[0]>=L and hi[0]<=R:
            block(L,R);continue
        l,r=L,R
        left_ends=[];left_jobs=[];right_ends=[];right_jobs=[]
        pred={new:None}
        def source(p):
            if p<L:return left_jobs[bisect_left(left_ends,L-p)]
            if p>R:return right_jobs[bisect_left(right_ends,p-R)]
            return new
        found=None
        while True:
            f=find(r+1)-1
            if f>=l:
                found=(source(f),f);break
            if is_blocked(l,r):break
            (lo,lp),(hi,hp)=tree.query(l,r)
            if lo>=l and hi<=r:
                block(l,r);break
            # Expand either frontier. The previous source owns all newly
            # exposed positions; predecessor edges recover a simple path.
            if lo<l:
                j=owner[lp];pred[j]=(source(lp),lp)
                left_ends.append(L-lo);left_jobs.append(j);l=lo
            if hi>r:
                j=owner[hp]
                if j in pred:
                    # This may be the same occupant as the left expansion.
                    pass
                else:pred[j]=(source(hp),hp)
                right_ends.append(hi-R);right_jobs.append(j);r=hi
        if found is not None:
            i,p=found;occupy(p)
            while True:
                install(i,p)
                edge=pred[i]
                if edge is None:break
                i,p=edge
    # Reservations may pull forward whenever no unreserved jobs are ready.
    # An unused slot cannot be left idle, even if only future reservations
    # are available. EDF within priority for unscheduled rows.
    byarrival=sorted(range(n),key=lambda i:(rows[i][0],rows[i][3]))
    hres=[];hun=[];at=0;done=set();out=[]
    for p,t in enumerate(ts):
        while at<n and rows[byarrival[at]][0]<=t:
            i=byarrival[at];at+=1
            a,d,w,ident=rows[i]
            if slot[i]>=0:heappush(hres,(slot[i],i))
            else:heappush(hun,(not w,d,ident,i))
        while hun and hun[0][-1] in done:heappop(hun)
        while hres and hres[0][-1] in done:heappop(hres)
        i=owner[p]
        if i<0 or i in done:
            if hun:i=heappop(hun)[-1]
            else:i=heappop(hres)[-1]
        done.add(i);out.append(i)
    # Quality-only exchanges: preserve dispatch slots, release constraints,
    # and the lexicographic counts while reducing lateness. Look ahead
    # several positions to avoid local barriers at same-time dispatches.
    # For large capacity also compare the first positions of the next tick.
    for reverse in (False, True, False):
        changed=False
        scan=range(m-1,-1,-1) if reverse else range(m)
        for p in scan:
            i=out[p];t=ts[p]
            end=min(m,p+13)
            jnext=bisect_right(ts,t,p,m)
            candidates=list(range(p+1,end))
            if jnext>=end and jnext<m:
                candidates.extend(range(jnext,min(m,jnext+4)))
            for q in candidates:
                u=ts[q]
                if u==t:continue
                j=out[q]
                if rows[j][0]>t:continue
                ai,di,wi,_=rows[i];aj,dj,wj,_=rows[j]
                # Compare contribution changes; pending baseline cancels.
                ci=int(u<=di)-int(t<=di)
                cj=int(t<=dj)-int(u<=dj)
                warn=ci*wi+cj*wj
                ordinary=ci*(not wi)+cj*(not wj)
                if warn or ordinary:good=(warn,ordinary)>(0,0)
                else:
                    li=max(0,t-di)-max(0,u-di)
                    lj=max(0,u-dj)-max(0,t-dj)
                    good=(li*wi+lj*wj,li*(not wi)+lj*(not wj))>(0,0)
                if good:
                    out[p],out[q]=j,i;i=j;changed=True
        if not changed:break
    return [(rows[i][3],t) for i,t in zip(out,ts)]

def schedule(rows, capacity, horizon=None):
    rr=sorted((r['arrival'],r['deadline'],r['warning'],r['wire_sha256']) for r in rows if horizon is None or r['arrival']<=horizon)
    ts=_slots(rr,capacity,horizon)
    if not ts:return []
    out=[]
    start=0
    # If the next release is later than the current last dispatch, all
    # previously released rows have been dispatched; components independent.
    for k,t in enumerate(ts):
        if k+1<len(rr) and rr[k+1][0]>t:
            rpart=rr[start:k+1];tpart=ts[start:k+1]
            out.extend(_small(rpart,tpart,horizon) if len(rpart)<=12 else _large(rpart,tpart,horizon))
            start=k+1
    if start<len(ts):
        rpart=rr[start:];tpart=ts[start:]
        out.extend(_small(rpart,tpart,horizon) if len(rpart)<=12 else _large(rpart,tpart,horizon))
    return sorted(out,key=lambda x:(x[1],x[0]))
