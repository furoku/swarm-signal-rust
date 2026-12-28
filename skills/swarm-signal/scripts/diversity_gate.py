"""Declared point-screen for diversity comparison; never independently certifies a release."""
from fractions import Fraction
import re
MAX=10000
SHA=re.compile('[0-9a-f]{64}\\Z')
def exact(x,s):
 if type(x) is not dict or set(x)!=set(s.split()):raise ValueError('invalid fields')
def registry(x):
 if type(x) is not list or len(x)>MAX or any(type(i) is not str or not i.strip() or len(i)>200 for i in x) or len(set(x))!=len(x):raise ValueError('invalid expected registry')
 return set(x)
def cost(x):
 if x is not None and (type(x) is not int or not 0<=x<=10**15):raise ValueError('invalid declared cost')
 return x
def assess(p,rows,lineages):
 exact(p,'version pairs protected_lineages quality_loss_tolerance_pp source')
 if type(p['version']) is not int or p['version']!=1 or p['source'] not in ('SYNTHETIC','DECLARED_REAL') or type(p['quality_loss_tolerance_pp']) is not int or not 0<=p['quality_loss_tolerance_pp']<=100:raise ValueError('invalid plan')
 ids=registry(p['pairs']);protected=registry(p['protected_lineages'])
 if not ids or type(rows) is not list or len(rows)>MAX or type(lineages) is not dict or set(lineages)-protected or any(v not in ('RETAINED','LOST','UNKNOWN') for v in lineages.values()):raise ValueError('invalid observations')
 seen={};evidence=set();bs=cs=bu=cu=0;bc=cc=0;cost_unknown=False
 for row in rows:
  exact(row,'id baseline candidate baseline_cost candidate_cost evidence_sha256');i=row['id'];h=row['evidence_sha256'];b=row['baseline'];c=row['candidate'];cb=cost(row['baseline_cost']);cv=cost(row['candidate_cost'])
  if type(i) is not str or i not in ids or i in seen or type(h) is not str or not SHA.fullmatch(h) or h=='0'*64 or h in evidence or b not in ('SUCCESS','FAIL','UNKNOWN') or c not in ('SUCCESS','FAIL','UNKNOWN'):raise ValueError('invalid or duplicate pair observation')
  seen[i]=row;evidence.add(h);bs+=b=='SUCCESS';cs+=c=='SUCCESS';bu+=b=='UNKNOWN';cu+=c=='UNKNOWN';cost_unknown|=cb is None or cv is None
  bc+=cb or 0;cc+=cv or 0
 n=len(ids);missing=n-len(seen);bu+=missing;cu+=missing
 lower=Fraction(cs-bs-bu,n);upper=Fraction(cs+cu-bs,n)
 saving=None if cost_unknown or missing or bc==0 else Fraction(bc-cc,bc)
 noninferior=lower>=-Fraction(p['quality_loss_tolerance_pp'],100)
 quality_point=lower>=Fraction(1,10) or (lower>=0 and saving is not None and saving>=Fraction(1,5))
 lost=sum(lineages.get(i)=='LOST' for i in protected);unknown=sum(lineages.get(i,'UNKNOWN')=='UNKNOWN' for i in protected)
 holds=['REAL_COMPARISON_AND_INDEPENDENT_VERIFICATION_REQUIRED']
 if missing or bu or cu:holds.append('MISSING_OUTCOME')
 if lost:holds.append('PROTECTED_LINEAGE_LOST')
 if unknown or not protected:holds.append('PROTECTED_LINEAGE_TRUTH_UNVERIFIED')
 if not quality_point:holds.append('NUMERICAL_SCREEN_UNMET')
 return dict(planned_pairs=n,missing_pairs=missing,baseline_success=bs,candidate_success=cs,baseline_unknown=bu,candidate_unknown=cu,success_difference_bounds=[float(lower),float(upper)],cost_savings_fraction=None if saving is None else float(saving),quality_point_screen=quality_point,declared_noninferiority_point=noninferior,cost_unit_match_verified=False,protected_lost=lost,protected_unknown=unknown,holds=holds,real_v20_gate_verified=False,real_v30_gate_verified=False,release_certified=False,model_match_verified=False,confidence_verified=False,causal_effect_verified=False,automatic_stop_allowed=False,scope='DECLARED_POINT_SCREEN_NOT_RELEASE')
