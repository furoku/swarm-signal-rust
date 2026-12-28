"""Strict preregistration for v11/v12 (design only, no execution/certification).

Covered identities bind exact bytes, not their truth. The same experiment
contract generates all four comparator arms and three independent budget axes.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys

V10_SHA = "eb1508e272a8ef55487caa03ee9dc0ce51de101e5357709e3a1a25f807329eb6"
SCHEMA = 3
MODES = ("single", "independent", "v10", "shared")
AXES = ("fixed_total", "fixed_time", "per_lane")
MAX_TOTAL = 10**15
MAX_LANES = 100
MAX_SEEDS = 1000
MAX_CELLS = 100_000

def require(condition, message):
    if not condition:
        raise ValueError(message)

def _keys(value, expected, path):
    require(type(value) is dict and set(value) == set(expected.split()), f"{path}: missing or unknown fields")
    return value

def _int(value, lower, upper, path):
    require(type(value) is int and lower <= value <= upper, f"{path}: invalid integer")
    return value

def _text(value, path):
    require(type(value) is str and 1 <= len(value) <= 512 and value.strip() == value and value.isprintable(), f"{path}: invalid text")
    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError(f"{path}: invalid UTF-8") from exc
    return value

def _id(value, path):
    require(type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}",value) is not None, f"{path}: invalid identity")
    return value

def _sha(value, path):
    require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None and value != "0"*64, f"{path}: invalid digest")
    return value

def _enum(value, options, path):
    require(type(value) is str and value in options, f"{path}: invalid choice")
    return value

def _bool(value, path):
    require(type(value) is bool, f"{path}: expected boolean")
    return value

def _unique(values, validate, max_len, path, sort=True):
    require(type(values) is list and 1 <= len(values) <= max_len, f"{path}: invalid list")
    out = [validate(v, f"{path}[{i}]") for i,v in enumerate(values)]
    require(len(set(out)) == len(out), f"{path}: duplicates")
    return sorted(out) if sort else out

def _hash_obj(obj, path, fields):
    _keys(obj, fields, path)
    return {k:_sha(obj[k], f"{path}.{k}") for k in fields.split()}

def normalize(plan):
    """Return detached validated JSON manifest. Reject unknown extensions."""
    _keys(plan, "version plan_id kind task evaluation trust common modes capacity lane_counts seeds lane_ids budgets cost metrics execution_order_seed", "plan")
    _int(plan["version"], SCHEMA, SCHEMA, "version")
    p = {"version":SCHEMA,"plan_id":_id(plan["plan_id"],"plan_id"),"kind":_enum(plan["kind"],("real","synthetic"),"kind")}
    task = _keys(plan["task"],"id artifact_sha256 initial_info_sha256 isolated_copy_sha256 holdout_sha256 difficulty","task")
    p["task"] = {"id":_id(task["id"],"task.id"),"difficulty":_enum(task["difficulty"],("easy","medium","hard"),"task.difficulty")}
    for k in ("artifact_sha256","initial_info_sha256","isolated_copy_sha256","holdout_sha256"):
        p["task"][k] = _sha(task[k],f"task.{k}")
    require(p["task"]["holdout_sha256"] not in {p["task"][k] for k in ("artifact_sha256","initial_info_sha256","isolated_copy_sha256")},"holdout cannot be identical to any disclosed task digest")
    ev = _keys(plan["evaluation"],"artifact_sha256 acceptance_sha256 verifier_id blind","evaluation")
    p["evaluation"] = {"artifact_sha256":_sha(ev["artifact_sha256"],"evaluation.artifact_sha256"),
        "acceptance_sha256":_sha(ev["acceptance_sha256"],"evaluation.acceptance_sha256"),
        "verifier_id":_id(ev["verifier_id"],"evaluation.verifier_id"),"blind":_bool(ev["blind"],"evaluation.blind")}
    trust = _keys(plan["trust"], "host_id operator_id approval_sha256 boundary_sha256 isolation_sha256", "trust")
    p["trust"] = {k:_sha(trust[k],f"trust.{k}") for k in ("approval_sha256","boundary_sha256","isolation_sha256")}
    p["trust"].update(host_id=_id(trust["host_id"],"trust.host_id"),operator_id=_id(trust["operator_id"],"trust.operator_id"))
    p["common"] = _hash_obj(plan["common"],"common","model_sha256 tools_sha256 environment_sha256 selection_sha256 stop_sha256 hypotheses_sha256")
    _keys(plan["modes"]," ".join(MODES),"modes")
    p["modes"] = {mode:_hash_obj(plan["modes"][mode],f"modes.{mode}","artifact_sha256 policy_sha256") for mode in MODES}
    require(p["modes"]["v10"]["artifact_sha256"]==V10_SHA,"v10 must pin exact fixed ZIP SHA")
    p["lane_counts"] = _unique(plan["lane_counts"], lambda v,k:_int(v,2,MAX_LANES,k), MAX_LANES-1,"lane_counts")
    cap=_keys(plan["capacity"],"planned_max verified_real_max evidence_sha256","capacity")
    planned=_int(cap["planned_max"],2,MAX_LANES,"capacity.planned_max")
    require(planned==max(p["lane_counts"]),"planned_max must equal maximum requested width")
    verified=cap["verified_real_max"]
    if verified is None:
        require(cap["evidence_sha256"] is None,"unknown verified capacity cannot have evidence digest")
        evidence=None
    else:
        require(p["kind"]=="real","synthetic plan cannot assert real capacity")
        verified=_int(verified,1,MAX_LANES,"capacity.verified_real_max")
        evidence=_sha(cap["evidence_sha256"],"capacity.evidence_sha256")
    p["capacity"]={"planned_max":planned,"verified_real_max":verified,"evidence_sha256":evidence}
    p["seeds"] = _unique(plan["seeds"], lambda v,k:_int(v,0,2**63-1,k),MAX_SEEDS,"seeds")
    p["lane_ids"] = _unique(plan["lane_ids"],_id,MAX_LANES,"lane_ids",sort=False)
    require(len(p["lane_ids"])==max(p["lane_counts"]),"lane_ids: exact maximum lane roster required")
    require(not {p["evaluation"]["verifier_id"],p["trust"]["operator_id"]}.intersection(p["lane_ids"]),"verifier/operator must be separate from exploration actors")
    require(3*len(p["seeds"])*(1+3*len(p["lane_counts"]))<=MAX_CELLS,"plan exceeds bounded matrix size")
    budgets = _keys(plan["budgets"]," ".join(AXES),"budgets")
    p["budgets"]={}
    for axis in AXES:
        b = _keys(budgets[axis],"resource limit"+(" coordination_limit" if axis=="per_lane" else ""),f"budgets.{axis}")
        resource="wall_ms" if axis=="fixed_time" else ("tokens" if p["kind"]=="real" else "evaluations")
        p["budgets"][axis]={"resource":_enum(b["resource"],(resource,),f"budgets.{axis}.resource"),
                            "limit":_int(b["limit"],1,MAX_TOTAL,f"budgets.{axis}.limit")}
        if axis=="per_lane":
            coordination=_int(b["coordination_limit"],0,MAX_TOTAL,"budgets.per_lane.coordination_limit")
            require(b["limit"]*max(p["lane_counts"])+coordination<=MAX_TOTAL,"per_lane: aggregate limit overflow")
            p["budgets"][axis]["coordination_limit"]=coordination
    cost = _keys(plan["cost"],"status currency max_minor_units reason","cost")
    status = _enum(cost["status"],("known","unknown"),"cost.status")
    if status=="unknown":
        require(cost["currency"] is None and cost["max_minor_units"] is None,"unknown cost cannot have a numeric cap or currency")
        p["cost"]={"status":status,"currency":None,"max_minor_units":None,"reason":_text(cost["reason"],"cost.reason")}
    else:
        currency=cost["currency"]
        require(type(currency) is str and re.fullmatch(r"[A-Z]{3}",currency) is not None,"cost.currency: expected 3 uppercase letters (currency identity)")
        require(cost["reason"] is None,"known cost must not have unknown reason")
        p["cost"]={"status":status,"currency":currency,"max_minor_units":_int(cost["max_minor_units"],0,MAX_TOTAL,"cost.max_minor_units"),"reason":None}
    metrics=_keys(plan["metrics"],"primary noninferiority_bp meaningful_improvement_bp failure_policy","metrics")
    p["metrics"]={"primary":_enum(metrics["primary"],("success_rate","normalized_quality"),"metrics.primary"),
        "noninferiority_bp":_int(metrics["noninferiority_bp"],0,10000,"metrics.noninferiority_bp"),
        "meaningful_improvement_bp":_int(metrics["meaningful_improvement_bp"],1,10000,"metrics.meaningful_improvement_bp"),
        "failure_policy":_enum(metrics["failure_policy"],("include_all",),"metrics.failure_policy")}
    p["execution_order_seed"] = _int(plan["execution_order_seed"],0,2**63-1,"execution_order_seed")
    return p

def _wire(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def _digest(value):
    return hashlib.sha256(_wire(value)).hexdigest()

def plan_digest(plan):
    return _digest(normalize(plan))

def load_json(raw):
    """Load strict JSON, including duplicate member and NaN rejection."""
    def pairs(items):
        obj={}
        for k,v in items:
            require(k not in obj,"duplicate member")
            obj[k]=v
        return obj
    def bad_constant(value):
        raise ValueError(f"invalid JSON constant: {value}")
    require(type(raw) in (str,bytes,bytearray) and len(raw)<=2_000_000,"invalid JSON input")
    try:
        return normalize(json.loads(raw,object_pairs_hook=pairs,parse_constant=bad_constant))
    except (TypeError, UnicodeError, RecursionError) as exc:
        raise ValueError("invalid JSON") from exc

def _capacity_status(p):
    if p["kind"]=="synthetic":return "SYNTHETIC_ONLY"
    c=p["capacity"]
    if c["planned_max"]>20 or c["verified_real_max"] is None or c["planned_max"]>c["verified_real_max"]:
        return "CONDITIONAL_CAPACITY"
    return "DECLARED_CAPACITY_NOT_CERTIFIED"

def capacity_status(plan):
    """Declared capacity classification, never host verification or authority."""
    return _capacity_status(normalize(plan))

def trial_matrix(plan):
    """Generate immutable identity-bound cells. Only registration, no execution."""
    p=normalize(plan)
    digest=_digest(p)
    rows=[]
    for axis in AXES:
        b=p["budgets"][axis]
        for seed in p["seeds"]:
            comparison_id=_digest({"plan_sha256":digest,"axis":axis,"seed":seed})
            for mode in MODES:
                for lanes in [1] if mode=="single" else p["lane_counts"]:
                    trial_id=_digest({"comparison_id":comparison_id,"mode":mode,"lanes":lanes})
                    limit=b["limit"]*lanes+b["coordination_limit"] if axis=="per_lane" else b["limit"]
                    rows.append({"trial_id":trial_id,"comparison_id":comparison_id,"plan_sha256":digest,"axis":axis,"seed":seed,
                       "mode":mode,"lanes":lanes,"capacity_status":_capacity_status(p),"resource":b["resource"],"resource_limit":limit,
                       "per_lane_limit":b["limit"] if axis=="per_lane" else None,
                       "coordination_limit":b.get("coordination_limit"),"mode_artifact_sha256":p["modes"][mode]["artifact_sha256"],
                       "mode_policy_sha256":p["modes"][mode]["policy_sha256"],
                       "workers":p["lane_ids"][:lanes],"cost_status":p["cost"]["status"],
                       "cost_currency":p["cost"]["currency"],"max_minor_units":p["cost"]["max_minor_units"]})
    # Explicit seed in plan; version-independent pseudorandom ordering via SHA256.
    rows.sort(key=lambda row:(_digest([p["execution_order_seed"],row["trial_id"]]),row["trial_id"]))
    return rows

def _exact_match(a,b):
    if type(a) is not type(b):
        return False
    if type(b) is dict:
        return a.keys()==b.keys() and all(_exact_match(a[k],v) for k,v in b.items())
    if type(b) is list:
        return len(a)==len(b) and all(_exact_match(x,y) for x,y in zip(a,b))
    return a==b

def validate_matrix(plan, matrix):
    expected=trial_matrix(plan)
    require(_exact_match(matrix,expected),"matrix differs from exact preregistered cells/order")
    return expected

def cohort_status(plan, records):
    """Only structural outcome completeness, never evidence truth or comparison.
    Failed and timed-out outcomes are terminal records, not dropped.
    Missing/pending cells cannot yield a comparative rate. Pending is explicit
    with null terminal evidence; this is a snapshot, not a transition journal.
    """
    expected=trial_matrix(plan)
    require(type(records) is list and len(records)<=len(expected),"invalid or excessive outcome records")
    ids={r["trial_id"] for r in expected}
    digest=plan_digest(plan);seen=set();pending=set()
    for i,r in enumerate(records):
        path=f"records[{i}]"
        _keys(r,"trial_id plan_sha256 outcome evidence_sha256",path)
        ident=_sha(r["trial_id"],f"{path}.trial_id")
        require(ident in ids and ident not in seen,"unknown or duplicate trial identity")
        require(_sha(r["plan_sha256"],f"{path}.plan_sha256")==digest,"outcome plan hash differs")
        outcome=_enum(r["outcome"],("pending","success","failed","timeout","budget-exhausted","cancelled"),f"{path}.outcome")
        if outcome=="pending":
            require(r["evidence_sha256"] is None,"pending record cannot assert terminal evidence")
            pending.add(ident)
        else:
            _sha(r["evidence_sha256"],f"{path}.evidence_sha256")
        seen.add(ident)
    missing=len(ids)-len(seen)
    return {"status":"INCOMPLETE" if missing or pending else "COMPLETE_UNVERIFIED_EVIDENCE",
       "plan_sha256":digest,"expected":len(ids),"recorded":len(seen),"missing":missing,
       "pending":len(pending),"terminal":len(seen)-len(pending),"pending_trial_ids":sorted(pending),
       "missing_trial_ids":sorted(ids-seen),"comparison_certified":False}

def main(argv=None):
    import argparse
    parser=argparse.ArgumentParser(description="Validate a preregistered trial plan; no execution")
    parser.add_argument("manifest")
    parser.add_argument("--matrix",action="store_true")
    args=parser.parse_args(argv)
    try:
        with open(args.manifest,"rb") as stream:
            p=load_json(stream.read(2_000_001))
        status=capacity_status(p)
        result={"status":"PLAN_CONDITIONAL_NOT_EXECUTED" if status=="CONDITIONAL_CAPACITY" else "PLAN_VALIDATED_NOT_EXECUTED","capacity_status":status,"plan_sha256":plan_digest(p),"manifest":p}
        if args.matrix:result["matrix"]=trial_matrix(p)
        print(_wire(result).decode("utf-8"))
    except (ValueError,OSError) as exc:
        print(f"invalid preregistration: {exc}",file=sys.stderr)
        return 2
    return 0

if __name__=="__main__":
    raise SystemExit(main())
