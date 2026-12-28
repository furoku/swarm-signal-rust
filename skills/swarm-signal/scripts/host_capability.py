"""Opt-in read-only host classification bound to existing real-trial plan.

Kinds and permission details are operator declarations, never evidence of
service access. Existing plan holds capacity and trust evidence references.
No credential discovery, network, process launch, or remote host access.
"""
import hashlib
from contextlib import closing
import sqlite3
import real_trial_plan as trial

KINDS=("LOCAL","CLOUD","API","UNKNOWN")
AUTH=("UNKNOWN","DECLARED_APPROVED","DECLARED_DENIED")

def classify(plan,declaration):
    p=trial.normalize(plan)
    d=trial._keys(declaration,"version plan_sha256 host_id host_kind authorization_status authorization_evidence_sha256","host declaration")
    trial._int(d["version"],1,1,"host.version")
    ph=trial.plan_digest(p)
    trial.require(d["plan_sha256"]==ph,"host declaration plan mismatch")
    trial.require(d["host_id"]==p["trust"]["host_id"],"host declaration identity mismatch")
    kind=trial._enum(d["host_kind"],KINDS,"host.kind")
    authorization=trial._enum(d["authorization_status"],AUTH,"host.authorization")
    evidence=d["authorization_evidence_sha256"]
    if authorization=="UNKNOWN":
        trial.require(evidence is None,"unknown authorization must not acquire proof")
    else:
        trial.require(evidence==p["trust"]["approval_sha256"],"authorization declaration approval mismatch")
    out=dict(version=1,status="DECLARED_HOST_CLASSIFICATION_ONLY",plan_sha256=ph,
             declaration_sha256=trial._digest(d),host_id=p["trust"]["host_id"],declared_host_kind=kind,
             declared_authorization=authorization,authorization_evidence_sha256=evidence,
             planned_concurrency_max=p["capacity"]["planned_max"],
             declared_real_concurrency_max=p["capacity"]["verified_real_max"],
             concurrency_evidence_sha256=p["capacity"]["evidence_sha256"],
             actual_authorization="UNKNOWN",actual_concurrency_max=None,host_kind_attested=False,
             authorization_evidence_verified=False,concurrency_evidence_verified=False,
             execution_authorized=False,automatic_launch_allowed=False,
             limitation="Plan and declaration binding only. LOCAL/CLOUD/API describes declared execution boundary, not identity, entitlement, concurrency, cost, or successful access.")
    out["report_sha256"]=trial._digest(out)
    return out

def observe_current_runtime():
    # Explicit independent invocation: check only harmless operations in this
    # process, never identify its hosting provider or match a declared host ID.
    try:
        calculation=hashlib.sha256(b"abc").hexdigest()=="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    except Exception:
        calculation=False
    sql=False
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("PRAGMA query_only=ON")
            sql=db.execute("SELECT 1+1").fetchone()==(2,)
    except sqlite3.Error:
        pass
    out=dict(version=1,status="CURRENT_PROCESS_ONLY",local_python_calculation="OBSERVED" if calculation else "UNKNOWN",
             local_in_memory_sqlite_read="OBSERVED" if sql else "UNKNOWN",host_binding_verified=False,
             actual_authorization="UNKNOWN",actual_concurrency_max=None,execution_authorized=False,
             automatic_launch_allowed=False,limitation="No provider identity, remote operation or service entitlement tested.")
    out["report_sha256"]=trial._digest(out)
    return out
