"""Static independent-exploration floor planner. No execution, ranking or stop."""
import argparse,hashlib,heapq,json,re,sys
MAX_BYTES=2*1024*1024
MAX_VALUE=2**63-1
MAX_LANES=1000
MAX_FLOOR_UNITS=100000
SHA=re.compile(r'[0-9a-f]{64}\Z')
ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z')
CURRENCY=re.compile(r'[A-Z]{3}\Z')
def need(ok,msg):
    if not ok:raise ValueError(msg)
def exact(v,fields):need(type(v) is dict and set(v)==set(fields.split()),'invalid exact fields')
def integer(v,lo=0,hi=MAX_VALUE):
    need(type(v) is int and lo<=v<=hi,'invalid bounded integer');return v
def text(v):
    need(type(v) is str and 0<len(v)<=512 and bool(v.strip()) and v.isprintable(),'invalid bounded reason')
    try:v.encode('utf-8')
    except UnicodeError as e:raise ValueError('invalid Unicode') from e
    return v
def sha(v):need(type(v) is str and SHA.fullmatch(v) is not None and v!='0'*64,'invalid SHA');return v
def wire(v):
    try:return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
    except (TypeError,ValueError,UnicodeError,OverflowError,RecursionError) as e:raise ValueError('invalid canonical input') from e
def digest(v):return hashlib.sha256(wire(v)).hexdigest()
def _pairs(items):
    out={}
    for k,v in items:
        need(k not in out,'duplicate JSON member');out[k]=v
    return out
def _number(raw):
    need(len(raw)<=20,'integer overflow');return integer(int(raw),-MAX_VALUE)
def _bad(_):raise ValueError('noninteger or nonfinite JSON')
def _bound(v):
    stack=[(v,0)];nodes=0
    while stack:
        x,d=stack.pop();nodes+=1;need(nodes<=100000 and d<=16,'JSON structure bound')
        if type(x) is dict:
            for k,y in x.items():need(type(k) is str and len(k)<=512,'invalid JSON key');stack.append((y,d+1))
        elif type(x) is list:stack.extend((y,d+1) for y in x)
        elif type(x) is int:integer(x,-MAX_VALUE)
        elif type(x) is str:need(len(x)<=MAX_BYTES,'string bound')
        else:need(x is None or type(x) is bool,'invalid JSON value')
def parse_json(raw):
    try:
        if type(raw) is bytes:raw=raw.decode('utf-8')
        need(type(raw) is str and len(raw.encode('utf-8'))<=MAX_BYTES,'invalid input size')
        v=json.loads(raw,object_pairs_hook=_pairs,parse_int=_number,parse_float=_bad,parse_constant=_bad);_bound(v);return v
    except (UnicodeError,TypeError,OverflowError,RecursionError) as e:raise ValueError('invalid JSON') from e
def _cost(value,reason):
    if value is None:text(reason)
    else:integer(value);need(reason is None,'known cost cannot include unknown reason')
def _schedule(lanes,cap,unit_wall):
    """Equal-duration units; each lane runs at most one unit per slot.

    Greedy greatest remaining work (stable ID ties), reinsert after each slot.
    This is a constructive uniform-slot schedule, not arbitrary heterogeneous
    task duration scheduling or measured time.
    """
    heap=[(-r['minimum_units'],r['lane_id']) for r in lanes];heapq.heapify(heap)
    held={r['lane_id'] for r in lanes if r['hold'] is not None}
    schedule=[];tick=0
    while heap:
        selected=[heapq.heappop(heap) for _ in range(min(cap,len(heap)))]
        schedule.append(dict(slot=tick,start_ms=tick*unit_wall,end_ms=(tick+1)*unit_wall,
                             lanes=[a for _,a in selected],held_lanes=[a for _,a in selected if a in held]))
        for remaining,a in selected:
            if remaining<-1:heapq.heappush(heap,(remaining+1,a))
        tick+=1
    return schedule
def plan(data):
    _bound(data);need(len(wire(data))<=MAX_BYTES,'input exceeds bound')
    exact(data,'version budget unit_wall_ms max_parallel lanes');need(type(data['version']) is int and data['version']==1,'invalid version')
    unit_wall=integer(data['unit_wall_ms'],1);cap=integer(data['max_parallel'],1,MAX_LANES)
    b=data['budget'];exact(b,'total_units wall_ms cost_minor_units currency cost_unknown_reason')
    total_budget=integer(b['total_units']);wall_budget=integer(b['wall_ms']);_cost(b['cost_minor_units'],b['cost_unknown_reason'])
    currency=b['currency']
    need(currency is None or type(currency) is str and CURRENCY.fullmatch(currency) is not None,'invalid currency identity')
    if b['cost_minor_units'] is not None:need(currency is not None,'known cap requires currency')
    lanes=data['lanes'];need(type(lanes) is list and 1<=len(lanes)<=MAX_LANES,'invalid lane count')
    normalized=[];seen=set();required=0;known_cost=0;unknown_cost_lanes=[];held_units=0
    for r in lanes:
        exact(r,'lane_id hypothesis_sha256 minimum_units score cost_per_unit_minor cost_unknown_reason hold')
        a=r['lane_id'];need(type(a) is str and ID.fullmatch(a) is not None and a not in seen,'invalid or duplicate lane identity');seen.add(a)
        sha(r['hypothesis_sha256']);n=integer(r['minimum_units'],1,MAX_FLOOR_UNITS)
        required=integer(required+n,1,MAX_FLOOR_UNITS)
        if r['score'] is not None:integer(r['score'],-MAX_VALUE)
        _cost(r['cost_per_unit_minor'],r['cost_unknown_reason'])
        if r['cost_per_unit_minor'] is None:unknown_cost_lanes.append(a)
        else:known_cost=integer(known_cost+integer(r['cost_per_unit_minor']*n))
        if r['hold'] is not None:
            hold=r['hold'];exact(hold,'kind evidence_sha256 reason')
            need(type(hold['kind']) is str and hold['kind'] in ('SAFETY','EXPLICIT_DEADLINE'),'only explicit safety/deadline hold allowed')
            sha(hold['evidence_sha256']);text(hold['reason']);held_units+=n
        normalized.append(json.loads(wire(r)))
    # Equal-duration units with a lane's units sequential: two necessary
    # bounds are also sufficient (max lane and aggregate capacity).
    min_ticks=max(max(r['minimum_units'] for r in normalized),(required+cap-1)//cap)
    min_wall=integer(min_ticks*unit_wall)
    cost_basis_known=currency is not None
    cost_complete=cost_basis_known and not unknown_cost_lanes
    known_lower=known_cost if cost_basis_known else None
    required_cost=known_cost if cost_complete else None
    cap_cost=b['cost_minor_units']
    if cap_cost is None or known_lower is None:cost_deficit=None
    elif known_lower>cap_cost:cost_deficit=known_lower-cap_cost # definite lower-bound infeasibility
    elif cost_complete:cost_deficit=0
    else:cost_deficit=None
    deficits=dict(units=max(0,required-total_budget),wall_ms=max(0,min_wall-wall_budget),cost_minor_units=cost_deficit)
    infeasible=any(v is not None and v>0 for v in deficits.values())
    cost_unknown=cap_cost is None or not cost_complete
    if infeasible:
        schedule=[];status='INFEASIBLE_DECLARED_BUDGET'
    else:
        schedule=_schedule(normalized,cap,unit_wall)
        need(len(schedule)==min_ticks,'internal floor schedule mismatch')
        status='CONDITIONAL_UNKNOWN_COST' if cost_unknown else 'HOLD_PENDING' if held_units else 'FEASIBLE_DECLARED_PLAN'
    scheduled=sum(len(x['lanes']) for x in schedule)
    held_scheduled=sum(len(x['held_lanes']) for x in schedule)
    if schedule:need(scheduled==required and schedule[-1]['end_ms']<=wall_budget,'internal floor schedule mismatch')
    lanes_out=[dict(r,floor_reserved_units=r['minimum_units'] if schedule else 0,hold_reservation=r['hold'] is not None,
                    proposal_state='HELD_RESERVATION' if r['hold'] is not None and schedule else 'FLOOR_RESERVED' if schedule else 'UNSCHEDULED_INFEASIBLE') for r in normalized]
    report=dict(version=1,plan_sha256=digest(data),status=status,required_lanes=len(normalized),required_units=required,required_cost_minor_units=required_cost,
                known_cost_lower_bound_minor_units=known_lower,cost_currency=currency,cost_unknown_lanes=sorted(unknown_cost_lanes),
                cost_budget_unknown=cap_cost is None,cost_feasibility_unknown=cost_unknown,minimum_wall_ms=min_wall,minimum_slots=min_ticks,
                deficits=deficits,held_floor_units=held_units,held_reserved_units=held_scheduled,scheduled_floor_units=scheduled,
                unscheduled_floor_units=required-scheduled,executable_proposal_units=scheduled-held_scheduled,lanes=lanes_out,schedule=schedule,
                remaining_units=total_budget-required if schedule else None,remaining_wall_ms=wall_budget-min_wall if schedule else None,
                remaining_cost_minor_units=cap_cost-required_cost if schedule and cap_cost is not None and required_cost is not None else None,
                score_used_for_floor=False,optional_work_allocated=False,automatic_stop_allowed=False,execution_verified=False,execution_authorized=False,
                independent_hypotheses_verified=False,actual_budget_compliance_verified=False,method='DECLARED_EQUAL_DURATION_UNIT_STATIC_PLAN',
                limitations=['All lane floors reserved before any optional work; no score-based elimination or stop.',
                             'Safety/deadline hold is an asserted reservation, not execution, removal or authority.',
                             'Cost/time are declared planning quantities, not actual provider measurements. Conditional cost never implies feasibility or authorization.'])
    report['report_sha256']=digest(report);return report
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input');args=ap.parse_args(argv)
    try:
        with open(args.input,'rb') as f:raw=f.read(MAX_BYTES+1)
        need(len(raw)<=MAX_BYTES,'input exceeds bound');print(wire(plan(parse_json(raw))).decode())
    except (ValueError,OSError,TypeError,UnicodeError,OverflowError,RecursionError) as e:
        print('invalid exploration floor: '+str(e),file=sys.stderr);return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
