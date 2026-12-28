"""Evidence-backed uncapped evaluation and effort policy.

Freeze policy before starting: impact per stage, focus rationale, distinct
improvement IDs/mechanisms/positive points, named regression requirements.
Scoring is additive without an arbitrary ceiling (100 is not a maximum).
A new rubric can extend the predeclared criteria for a new run. One tested
result per improvement ID, mechanism, and evidence digest is credited.
Regressions are a separate hard gate and cannot be bought off by points.

Effort is either five completed, distinct, documented focus-stage loops or
3600 seconds of active focus-stage time (union of half-open integer-second
intervals, not summed overlap; no other-stage waiting). Accepted and rejected
completed experiments count; incomplete/untested experiments don't.
Timestamps, impact ratings and evidence content are supplied by a trusted
measurement harness; this checks shape, hash binding and accounting only,
not truth of underlying measurements or model independence. Freeze policy and
capture active intervals independently of worker self-report in production.
"""
import hashlib
import re

HEX=re.compile('[0-9a-f]{64}')
MAX_ITEMS=10000
MAX_EVIDENCE=1024*1024

def text(x):return type(x) is str and 0<len(x)<=1000 and bool(x.strip())
def exact(x,keys):return type(x) is dict and all(type(k) is str for k in x) and x.keys()==keys
def need(c):
    if not c:raise ValueError('Invalid evaluation policy input.')
def number(x):return type(x) is int and 0<=x<=2**63-1

def _tree_match(vertices,adj):
    # Maximum-weight matching in a tree by iterative postorder DP. Each node
    # is either already matched to its parent (blocked) or free to match one child.
    root=min(vertices);parents={root:None};order=[root]
    for v in order:
        for child,_ in adj[v]:
            if child not in parents:parents[child]=v;order.append(child)
    free={};blocked={};choice={}
    for v in reversed(order):
        children=[(n,e) for n,e in adj[v] if parents.get(n)==v]
        base=sum(free[n] for n,_ in children)
        blocked[v]=base;best=0;chosen=None
        for n,e in children:
            delta=e[0]+blocked[n]-free[n]
            if delta>best or (delta==best and delta>0 and e[1]<chosen[1][1]):
                best=delta;chosen=(n,e)
        free[v]=base+best;choice[v]=chosen
    selected=[];stack=[(root,False)]
    while stack:
        v,parent_matched=stack.pop()
        chosen=choice[v] if not parent_matched else None
        if chosen:selected.append(chosen[1])
        for n,_ in adj[v]:
            if parents.get(n)==v:stack.append((n,bool(chosen and chosen[0]==n)))
    return selected


def _cyclic_match(vertices,edges):
    # Sparse primal-dual successive shortest augmenting paths in residual
    # network. Integral potentials keep Dijkstra reduced costs nonnegative.
    from heapq import heappush,heappop
    left=sorted(v for v in vertices if v[0]==0);right=sorted(v for v in vertices if v[0]==1)
    nodes=left+right;index={v:i+1 for i,v in enumerate(nodes)}
    source=0;sink=len(nodes)+1;graph=[[] for _ in range(sink+1)]
    def arc(u,v,cost):
        f=[v,len(graph[v]),1,cost];r=[u,len(graph[u]),0,-cost]
        graph[u].append(f);graph[v].append(r);return f
    for v in left:arc(source,index[v],0)
    for v in right:arc(index[v],sink,0)
    refs=[];potential=[0]*len(graph)
    for e in sorted(edges,key=lambda x:(x[2],x[3],x[1])):
        w,i,m,d=e;u=index[(0,m)];v=index[(1,d)]
        refs.append((e,arc(u,v,-w)));potential[v]=min(potential[v],-w)
    potential[sink]=min(potential[index[v]] for v in right)
    while True:
        dist=[None]*len(graph);dist[source]=0;previous=[None]*len(graph);heap=[(0,source)]
        while heap:
            du,u=heappop(heap)
            if du!=dist[u]:continue
            for j,a in enumerate(graph[u]):
                v,rev,cap,cost=a
                if not cap:continue
                nd=du+cost+potential[u]-potential[v]
                if dist[v] is None or nd<dist[v]:
                    dist[v]=nd;previous[v]=(u,j);heappush(heap,(nd,v))
        if dist[sink] is None or dist[sink]+potential[sink]-potential[source]>=0:break
        for v,d in enumerate(dist):
            if d is not None:potential[v]+=d
        v=sink
        while v!=source:
            u,j=previous[v];a=graph[u][j];a[2]=0;graph[v][a[1]][2]=1;v=u
    return [e for e,a in refs if a[2]==0]


def _maximum_credits(eligible):
    # Collapse parallel edges; equal weights choose lexical improvement ID.
    best={};left_degree={};right_degree={}
    for e in eligible:
        w,i,m,d=e;key=(m,d)
        previous=best.get(key)
        if previous is None:
            best[key]=e
            left_degree[m]=left_degree.get(m,0)+1
            right_degree[d]=right_degree.get(d,0)+1
        elif (-w,i)<(-previous[0],previous[1]):best[key]=e
    # Entirely independent graph: no adjacency map, vertex sort or component DP.
    if len(left_degree)==len(best)==len(right_degree):
        return sorted(best.values(),key=lambda e:(-e[0],e[1]))
    # Mixed graph: remove positive isolated edges only after exact pair collapse;
    # both endpoint degrees must be one. Remaining components are unchanged.
    selected=[];conflicted=[]
    for e in best.values():
        _,_,m,d=e
        if left_degree[m]==right_degree[d]==1:selected.append(e)
        else:conflicted.append(e)
    adj={}
    for e in sorted(conflicted,key=lambda x:(x[2],x[3],x[1])):
        _,_,m,d=e;u=(0,m);v=(1,d)
        adj.setdefault(u,[]).append((v,e));adj.setdefault(v,[]).append((u,e))
    unseen=set(adj)
    for root in sorted(adj):
        if root not in unseen:continue
        unseen.remove(root);vertices=[root]
        for u in vertices:
            for v,_ in adj[u]:
                if v in unseen:unseen.remove(v);vertices.append(v)
        edge_count=sum(len(adj[v]) for v in vertices)//2
        if edge_count==len(vertices)-1:
            selected.extend(_tree_match(vertices,adj))
        else:
            component_edges=[e for v in vertices if v[0]==0 for _,e in adj[v]]
            selected.extend(_cyclic_match(vertices,component_edges))
    return sorted(selected,key=lambda e:(-e[0],e[1]))


def evaluate_policy(policy,improvements,regressions,loops,active_intervals,evidence):
    result=dict(status='BLOCKED',score=0,credited=[],focus_stage=None,focus_loops=0,focus_seconds=0,regressions_pass=False,blockers=[])
    try:
        need(exact(policy,{'stages','focus','focus_reason','focus_evidence_sha256','stop_reason','improvements','regressions'}))
        stages=policy['stages'];focus=policy['focus'];rubric=policy['improvements'];required=policy['regressions']
        need(type(stages) is dict and 1<=len(stages)<=MAX_ITEMS and all(text(k) and number(v) for k,v in stages.items()))
        need(text(focus) and focus in stages and text(policy['focus_reason']) and stages[focus]==max(stages.values()))
        result['focus_stage']=focus
        need(type(rubric) is dict and len(rubric)<=MAX_ITEMS and all(text(k) and exact(v,{'mechanism','points'}) and text(v['mechanism']) and number(v['points']) and v['points']>0 for k,v in rubric.items()))
        need(type(required) is list and len(required)<=MAX_ITEMS and all(text(x) for x in required) and len(required)==len(set(required)))
        need(all(type(x) is list and len(x)<=MAX_ITEMS for x in (improvements,regressions,loops,active_intervals)))
        need(type(evidence) is dict and len(evidence)<=MAX_ITEMS)
        stop_reason=policy['stop_reason']
        need(stop_reason is None or (type(stop_reason) is str and stop_reason in ('safety','cost','user')))
        cache={}
        def verified(d):
            if type(d) is not str or HEX.fullmatch(d) is None:return False
            if d not in cache:
                b=evidence.get(d)
                cache[d]=type(b) is bytes and 1<=len(b)<=MAX_EVIDENCE and hashlib.sha256(b).hexdigest()==d
            return cache[d]
        need(verified(policy['focus_evidence_sha256']))
        def collect(rows,adopted=False):
            grouped={}
            for row in rows:
                fields={'id','passed','evidence_sha256','independently_verified'} | ({'adopted'} if adopted else set())
                if exact(row,fields) and text(row['id']):
                    valid=row['passed'] is True and row['independently_verified'] is True and (not adopted or row['adopted'] is True) and verified(row['evidence_sha256'])
                    grouped.setdefault(row['id'],[]).append((valid,row['evidence_sha256']))
            return grouped
        imp=collect(improvements,adopted=True)
        eligible=[]
        for id in sorted(rubric,key=lambda x:(-rubric[x]['points'],x)):
            rows=imp.get(id,[])
            if not rows or not all(x[0] for x in rows):continue
            digests={x[1] for x in rows}
            if len(digests)!=1:continue
            d=next(iter(digests));m=rubric[id]['mechanism']
            eligible.append((rubric[id]['points'],id,m,d))
        for points,id,_,_ in _maximum_credits(eligible):
            result['score']+=points;result['credited'].append(id)
        reg=collect(regressions)
        result['regressions_pass']=all(id in reg and all(v[0] for v in reg[id]) and len({v[1] for v in reg[id]})==1 for id in required)
        if not result['regressions_pass']:result['blockers'].append('Required regression checks have not passed.')
        # Collect all valid authenticated witnesses (both focus and non-focus)
        # before attribution. Each ID and evidence digest must map reciprocally
        # to exactly one identical tuple; contradictory records permanently mark
        # both relevant identity indexes, regardless of arrival order.
        by_id={};by_digest={};id_conflicts=set();digest_conflicts=set()
        for row in loops:
            if not exact(row,{'id','stage','outcome','evidence_sha256','independently_verified'}):continue
            if not (text(row['id']) and text(row['stage']) and row['stage'] in stages
                    and type(row['outcome']) is str and row['outcome'] in ('accepted','rejected')
                    and row['independently_verified'] is True and verified(row['evidence_sha256'])):continue
            identity=row['id'];witness=row['evidence_sha256']
            record=(identity,row['stage'],row['outcome'],witness)
            prior=by_id.setdefault(identity,record)
            if prior!=record:id_conflicts.add(identity)
            prior=by_digest.setdefault(witness,record)
            if prior!=record:digest_conflicts.add(witness)
        result['focus_loops']=sum(record[1]==focus and identity not in id_conflicts
                                  and record[3] not in digest_conflicts
                                  for identity,record in by_id.items())
        # One witness digest represents one measured interval. Duplicate
        # replays are idempotent; a conflicting reuse of the same witness
        # invalidates that digest entirely rather than inflating time.
        witnessed={};conflicts=set()
        for row in active_intervals:
            if not exact(row,{'stage','start','end','evidence_sha256','independently_verified'}):continue
            if not (text(row['stage']) and row['stage'] in stages and number(row['start']) and number(row['end']) and row['start']<row['end'] and row['independently_verified'] is True and verified(row['evidence_sha256'])):continue
            digest=row['evidence_sha256'];interval=(row['stage'],row['start'],row['end'])
            if digest in witnessed and witnessed[digest]!=interval:conflicts.add(digest)
            else:witnessed[digest]=interval
        intervals=[(start,stop) for digest,(stage,start,stop) in witnessed.items()
                   if digest not in conflicts and stage==focus]
        end=0
        for start,stop in sorted(intervals):
            result['focus_seconds']+=max(0,stop-max(end,start));end=max(end,stop)
        if result['focus_loops']<5 and result['focus_seconds']<3600:
            result['blockers'].append('Complete five focus loops or 3600 non-overlapping active seconds.')
        result['status']='STOPPED' if stop_reason is not None else ('BLOCKED' if result['blockers'] else 'PASS')
        if stop_reason is not None:result['blockers'].append('Explicit policy stop recorded.')
        return result
    except Exception:
        result.update(status='BLOCKED',score=0,credited=[],regressions_pass=False,blockers=['Invalid evaluation policy input.'])
        return result
