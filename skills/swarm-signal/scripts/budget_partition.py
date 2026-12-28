"""Declared additive role budgets and receipt partition; never launch or attest spend.

Retry is a disjoint resource bucket overriding original phase; original
phase remains available in the unchanged usage report. Coordination may be
explicitly labeled synthesis or other, not inferred. Wall time isn't additive.
"""
import real_trial_plan as plan
import usage_receipts as usage

ROLES=("exploration","verification","synthesis","retry","coordination_other")

def audit(manifest,receipts,declaration):
 p=plan.normalize(manifest);ph=plan.plan_digest(p)
 d=plan._keys(declaration,"version plan_sha256 trial_id run_sha256 role_caps attempt_roles","role budget")
 plan._int(d["version"],1,1,"role budget.version")
 plan.require(d["plan_sha256"]==ph,"foreign plan")
 tid=plan._sha(d["trial_id"],"role budget.trial")
 row=next((r for r in plan.trial_matrix(p) if r["trial_id"]==tid),None)
 plan.require(row is not None,"unknown trial")
 plan.require(row["axis"]!="fixed_time","wall-clock caps are not additive role budgets")
 n,expected,observations=usage._normalize(receipts)
 plan.require(n["plan_sha256"]==ph and n["kind"]==p["kind"] and n["run_sha256"]==d["run_sha256"],"foreign receipt plan/kind/run")
 caps=plan._keys(d["role_caps"]," ".join(ROLES),"role caps")
 caps={k:plan._int(caps[k],0,plan.MAX_TOTAL,"role cap."+k) for k in ROLES}
 plan.require(sum(caps.values())<=row["resource_limit"],"role allocation exceeds additive trial cap")
 mapping=d["attempt_roles"]
 plan.require(type(mapping) is dict and set(mapping)==set(expected),"exact expected attempt role mapping required")
 buckets={role:[] for role in ROLES}
 for aid,a in expected.items():
  role=mapping[aid]
  permitted=("retry",) if a["retry"] else (("synthesis","coordination_other") if a["phase"]=="coordination" else (a["phase"],))
  plan.require(type(role) is str and role in permitted,"role incompatible with receipt phase/retry")
  if a["phase"]=="exploration":plan.require(a["lane"] in row["workers"],"foreign exploration lane")
  buckets[role].append(aid)
 contributions=usage._contributions(expected,observations)
 summary={}
 for role,ids in buckets.items():
  s=usage._summary(ids,contributions) if ids else None
  if not ids:status="NO_DECLARED_ATTEMPTS"
  elif row["resource"]!="tokens":status="NOT_COMPARABLE_UNIT"
  else:
   t=s["tokens"]["total_tokens"]
   if t["known_subtotal_lower_bound"]>caps[role]:status="DECLARED_LOWER_BOUND_EXCEEDS_CAP"
   elif t["actual_total"] is None:status="UNKNOWN"
   else:status="DECLARED_WITHIN_CAP_UNVERIFIED"
  summary[role]=dict(declared_cap=caps[role],declared_attempt_count=len(ids),receipt_summary=s,cap_state=status)
 out=dict(version=1,kind=p["kind"],plan_sha256=ph,trial_id=tid,run_sha256=n["run_sha256"],
          declaration_sha256=plan._digest(d),usage_input_sha256=usage.digest(n),axis=row["axis"],plan_resource=row["resource"],
          additive_trial_cap=row["resource_limit"],per_lane_limit=row["per_lane_limit"],coordination_limit=row["coordination_limit"],
          unallocated_role_budget=row["resource_limit"]-sum(caps.values()),roles=summary,
          overall_receipt_summary=usage._summary(list(expected),contributions),
          spend_verified=False,provider_telemetry_complete_verified=False,allocation_preregistered_verified=False,
          per_lane_compliance_verified=False,execution_authorized=False,automatic_stop_allowed=False,comparison_certified=False,
          limitation="Caller-declared allocation and receipt accounting only; not verified provider spend, per-lane cap compliance, or actual synthesis identity. Synthetic evaluation caps are not token caps.")
 out["report_sha256"]=plan._digest(out);return out
