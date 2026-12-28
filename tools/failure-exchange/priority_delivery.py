"""Bounded local priority planning for signed failure routes, not transport or receipts."""
import heapq
from failure import decode_delivery, sha

MAX_ROWS=10_000
MAX_WIRE_BYTES=32*1024*1024
MAX_TICK=1_000_000_000

def integer(value,lo,hi):
    if type(value) is not int or not lo<=value<=hi:
        raise ValueError('invalid planning bound')
    return value

def plan(rows,recipient_advisors,*,capacity,horizon=None,journal=None,strategy="legacy"):
    """Rows (recipient, canonical wire bytes, local arrival tick, inclusive deadline).

    No network operation or mutation; existing authenticated decoder validates
    each route. Ticks are simulated/declared, not evidence of actual receipt.
    Distinct authenticated wire variants are never merged. Bounds reject the
    entire request visibly; callers must retain/retry the original input.
    """
    if type(strategy) is not str or strategy not in ("legacy","deadline_experimental","warning_deadline_fast"):
        raise ValueError("invalid planning strategy")
    integer(capacity,1,MAX_ROWS)
    if horizon is not None: integer(horizon,0,MAX_TICK)
    if type(rows) not in (list,tuple) or len(rows)>MAX_ROWS or type(recipient_advisors) is not dict:
        raise ValueError('invalid planning input or backpressure')
    known={}; duplicates=0; total_input=0; context=None
    for row in rows:
        if type(row) not in (list,tuple) or len(row)!=4:
            raise ValueError('invalid route row')
        lane,wire,arrival,deadline=row
        integer(arrival,0,MAX_TICK);integer(deadline,arrival,MAX_TICK)
        if type(lane) is not str or lane not in recipient_advisors or type(wire) is not bytes or not wire:
            raise ValueError('invalid recipient or wire')
        total_input+=len(wire)
        if total_input>MAX_WIRE_BYTES: raise ValueError('planning backpressure: byte bound')
        digest=sha(wire)
        if digest in known:
            prev=known[digest]
            if (lane,arrival,deadline,wire)!=(prev['recipient'],prev['arrival'],prev['deadline'],prev['wire']):
                raise ValueError('conflicting duplicate route')
            duplicates+=1; continue
        try:
            message,_,_,_=decode_delivery(recipient_advisors[lane],wire,journal=journal)
            warning=message['report']['warning']
            advisor=recipient_advisors[lane]
            if advisor.local_lane!=lane: raise ValueError('recipient mismatch')
            route_context=(advisor.run,advisor.mh,advisor.synthetic)
            if context is not None and route_context!=context: raise ValueError('mixed run or manifest')
            context=route_context
        except (ValueError,TypeError,KeyError,UnicodeError,AttributeError,RecursionError) as exc:
            raise ValueError('invalid authenticated route') from exc
        known[digest]=dict(recipient=lane,wire=wire,wire_sha256=digest,arrival=arrival,deadline=deadline,warning=warning)
    ready=[]; arrivals=sorted(known.values(),key=lambda x:(x['arrival'],x['wire_sha256'])); i=0; tick=0; scheduled=[]
    def output(x,at=None):
        out={k:v for k,v in x.items() if k!='wire'}
        out['tick']=at;out['deadline_met_planned']=at is not None and at<=x['deadline'];out['receipt_state']='UNKNOWN';return out
    def push(x):
        # Mandatory warnings first, then earliest deadline, then age. Stable digest
        # tie-breaking rather than iteration order. Bounded batch means no silent drop.
        heapq.heappush(ready,(not x['warning'],x['deadline'],x['arrival'],x['wire_sha256'],x))
    if strategy!="legacy":
        # Opt-in offline planning only. All authentication and bounds checks
        # above are unchanged. Pass only metadata, never wire bodies or keys.
        if strategy=="warning_deadline_fast":
            from warning_deadline_fast import schedule
        else:
            from deadline_scheduler import schedule
        from deadline_plan_guard import validate_schedule
        public=[{k:x[k] for k in ("wire_sha256","arrival","deadline","warning")}
                for x in known.values()]
        before=[dict(x) for x in public]
        proposed=schedule(public,capacity,horizon)
        if public!=before:
            raise ValueError("candidate mutated planning input")
        pairs=validate_schedule(known,proposed,capacity=capacity,horizon=horizon)
        scheduled=[output(known[h],at) for h,at in pairs]
        selected={h for h,_ in pairs}
        pending=sorted([x for h,x in known.items() if h not in selected],
                       key=lambda x:(not x["warning"],x["deadline"],x["arrival"],x["wire_sha256"]))
        return dict(scheduled=scheduled,pending=[output(x) for x in pending],
                    pending_count=len(pending),exact_duplicates=duplicates,
                    total_wire_bytes=sum(len(x["wire"]) for x in known.values()),
                    unknown_warning_count=sum(x["warning"] for x in known.values()),
                    planned_warning_late_or_pending=sum(x["warning"] and not x["deadline_met_planned"] for x in scheduled)+sum(x["warning"] for x in pending),
                    delivery_verified=False,route_coverage_verified=False,
                    counts_scope="SUPPLIED_AUTHENTICATED_WIRES_ONLY",automatic_stop_allowed=False,
                    measurement_scope="LOCAL_DECLARED_TICK_PLAN_NOT_DELIVERY",
                    experimental_strategy=strategy)
    while i<len(arrivals) or ready:
        if not ready and i<len(arrivals): tick=max(tick,arrivals[i]['arrival'])
        if horizon is not None and tick>horizon: break
        while i<len(arrivals) and arrivals[i]['arrival']<=tick:
            push(arrivals[i]);i+=1
        for _ in range(min(capacity,len(ready))):
            x=heapq.heappop(ready)[-1];scheduled.append(output(x,tick))
        tick+=1
    pending=sorted([v[-1] for v in ready]+arrivals[i:],key=lambda x:(not x['warning'],x['deadline'],x['arrival'],x['wire_sha256']))
    return dict(scheduled=scheduled,pending=[output(x) for x in pending],pending_count=len(pending),exact_duplicates=duplicates,total_wire_bytes=sum(len(x['wire']) for x in known.values()),unknown_warning_count=sum(x['warning'] for x in known.values()),planned_warning_late_or_pending=sum(x['warning'] and not x['deadline_met_planned'] for x in scheduled)+sum(x['warning'] for x in pending),delivery_verified=False,route_coverage_verified=False,counts_scope='SUPPLIED_AUTHENTICATED_WIRES_ONLY',automatic_stop_allowed=False,measurement_scope='LOCAL_DECLARED_TICK_PLAN_NOT_DELIVERY')
