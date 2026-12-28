"""Live mandatory warning EDF, expired mandatory still ahead of ordinary.
Independent pragmatic control, NOT a matched LLM candidate or global objective optimizer.
"""
import heapq
def schedule(rows,capacity,horizon=None):
 arrivals=sorted(rows,key=lambda x:(x['arrival'],x['wire_sha256']))
 live=[]; overdue=[]; normal=[]; i=0;tick=0;result=[]
 while i<len(arrivals) or live or overdue or normal:
  if not (live or overdue or normal):
   tick=max(tick,arrivals[i]['arrival'])
  if horizon is not None and tick>horizon: break
  while i<len(arrivals) and arrivals[i]['arrival']<=tick:
   r=arrivals[i];i+=1
   heapq.heappush(live if r['warning'] else normal,(r['deadline'],r['arrival'],r['wire_sha256']))
  while live and live[0][0]<tick:
   heapq.heappush(overdue,heapq.heappop(live))
  at=[]
  for _ in range(capacity):
   q=live or overdue or normal
   if not q:break
   at.append(heapq.heappop(q)[2])
  result.extend((h,tick) for h in sorted(at))
  tick+=1
 return result
