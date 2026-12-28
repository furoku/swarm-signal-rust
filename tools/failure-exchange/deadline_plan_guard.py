"""Fail-closed validation for pure experimental local deadline plans."""
def validate_schedule(known, proposed, *, capacity, horizon):
    """Return normalized independent route/tick pairs; never imply transport evidence.

    Uses independently computed work-conserving slot multiset from arrival
    order, rather than trusting candidate's output or its time complexity.
    """
    if type(proposed) is not list:
        raise ValueError('candidate plan must return list')
    if len(proposed)>len(known):
        raise ValueError('candidate plan oversize')
    scheduled=[];seen=set()
    for pair in proposed:
        if type(pair) is not tuple or len(pair)!=2:
            raise ValueError('invalid candidate route pair')
        ident,tick=pair
        if type(ident) is not str or ident not in known or ident in seen or type(tick) is not int:
            raise ValueError('unrecognized, repeated or invalid candidate route')
        if tick<known[ident]['arrival'] or (horizon is not None and tick>horizon):
            raise ValueError('candidate planned beyond arrival/horizon')
        seen.add(ident);scheduled.append((ident,tick))
    if scheduled!=sorted(scheduled,key=lambda x:(x[1],x[0])):
        raise ValueError('candidate not canonically ordered')
    # A work-conserving unit-task schedule has a unique occupied tick multiset.
    expected=[];tick=0;at_tick=0
    for arr in sorted(x['arrival'] for x in known.values()):
        if arr>tick:
            tick=arr;at_tick=0
        if at_tick==capacity:
            tick+=1;at_tick=0
        if horizon is not None and tick>horizon:
            break
        expected.append(tick);at_tick+=1
    if [t for _,t in scheduled]!=expected:
        raise ValueError('candidate omitted feasible slot, idled or exceeded capacity')
    return scheduled
