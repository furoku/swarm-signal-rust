"""Reproduce synthetic routing priority and actual local ingest, no external I/O."""
import json,time,statistics
from test_priority_delivery import PriorityDeliveryTests
from priority_delivery import plan

def main():
    out=[]
    for n in (4,20,50,100):
        d,rows=PriorityDeliveryTests().routes(n);times=[]
        for _ in range(8):
            t=time.perf_counter_ns();res=plan(rows,d,capacity=20);times.append((time.perf_counter_ns()-t)/1e6)
        warn=[r for r in res['scheduled'] if r['warning']]
        fifo_last=(len(rows)-1)//20
        fifo_ontime=sum(1 for i in range(len(rows)-len(warn),len(rows)) if i//20<=5)
        for lane,wire,_,_ in rows:d[lane].ingest_delivery(wire)
        out.append(dict(lanes=n,wire_count=len(rows),wire_bytes=res['total_wire_bytes'],warnings=len(warn),fifo_warning_ontime=fifo_ontime,priority_warning_ontime=sum(x['deadline_met_planned'] for x in warn),fifo_last_tick=fifo_last,priority_last_tick=max(x['tick'] for x in res['scheduled']),planned_warning_last_tick=max(x['tick'] for x in warn),planning_median_ms=statistics.median(times),actual_local_ingest_calls=len(rows),scope='local synthetic signed wires and synthetic ticks; not real delivery latency'))
    print(json.dumps(out,indent=2))
if __name__=='__main__': main()
