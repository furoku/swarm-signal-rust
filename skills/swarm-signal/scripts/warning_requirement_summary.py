"""Optional exact, externally pinned requirement stratification; no action authority."""
import warning_reconciliation as d

def normalize_labels(x):
 d.exact(x,'version plan_sha256 required_stage labels','labels')
 d.need(type(x['version']) is int and x['version']==1,'invalid label version')
 d.hashfield(x['plan_sha256'],'label plan')
 d.need(type(x['required_stage']) is str and x['required_stage'] in ('DELIVERY','RECEIPT','BOTH'),'invalid required stage')
 d.need(type(x['labels']) is list and 1<=len(x['labels'])<=d.MAX_ROWS,'label count')
 seen={}
 for row in x['labels']:
  d.exact(row,'warning_id recipient mandatory','label')
  key=(d.ident(row['warning_id'],'warning'),d.ident(row['recipient'],'recipient'))
  d.need(type(row['mandatory']) is bool and key not in seen,'invalid or duplicate label')
  seen[key]=dict(row)
 return dict(version=1,plan_sha256=x['plan_sha256'],required_stage=x['required_stage'],labels=[seen[k] for k in sorted(seen)])
def label_digest(x):return d.digest(normalize_labels(x))
def summarize(data,keys,*,expected_plan_sha256,labels,expected_label_sha256):
 r=d.audit(data,keys,expected_plan_sha256=expected_plan_sha256)
 norm=normalize_labels(labels);pin=d.digest(norm)
 d.need(d.hashfield(expected_label_sha256,'external label pin')==pin and norm['plan_sha256']==r['plan_sha256'],'label pin/plan mismatch')
 expected={(x['expected']['warning_id'],x['expected']['recipient']):x for x in r['pairs']}
 mapping={(x['warning_id'],x['recipient']):x['mandatory'] for x in norm['labels']}
 d.need(set(expected)==set(mapping),'label set differs from expected pairs')
 counts={kind:{stage:{status:0 for status in d.STATUSES} for stage in ('DELIVERY','RECEIPT')} for kind in ('mandatory','ordinary')}
 unresolved=[]
 for key,row in sorted(expected.items()):
  category='mandatory' if mapping[key] else 'ordinary'
  for stage in ('DELIVERY','RECEIPT'):
   status=row[stage.lower()]['status'];counts[category][stage][status]+=1
   if mapping[key] and norm['required_stage'] in (stage,'BOTH') and status!='TIMELY_DECLARED':unresolved.append(dict(warning_id=key[0],recipient=key[1],stage=stage,status=status))
 out=dict(version=1,plan_sha256=r['plan_sha256'],label_sha256=pin,reconciliation_report_sha256=r['report_sha256'],required_stage=norm['required_stage'],expected_pairs=len(expected),mandatory_pairs=sum(mapping.values()),ordinary_pairs=len(expected)-sum(mapping.values()),strata=counts,mandatory_unresolved=unresolved,mandatory_hold=bool(unresolved),actual_delivery_verified=False,actual_receipt_verified=False,actual_time_attested=False,caller_label_authority_verified=False,comparison_certified=False,automatic_stop_allowed=False,automatic_broadcast_allowed=False)
 out['report_sha256']=d.digest(out);return out
