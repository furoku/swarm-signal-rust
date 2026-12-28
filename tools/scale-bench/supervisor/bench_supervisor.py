"""Execute fixed synthetic lifecycle workloads, not LLM agent cancellation."""
import argparse, hashlib, json, os, pathlib, platform, statistics, subprocess, sys, tempfile, time
sys.dont_write_bytecode=True
from worker import payload
HERE=pathlib.Path(__file__).resolve().parent
DEFAULT=HERE.parent.parent/'staging-v17-prerequisite'/'skills'/'swarm-signal'/'scripts'
COUNTS=(4,20,50,100)
MODES=("finished","failed","term","kill")
FIXTURE={"counts":COUNTS,"mode_cycle":MODES,"max_parallel":4,"stop_grace_seconds":0.04,
         "poll_pace_seconds":0.002,"work_sha256_rounds":128,"stdout_bytes_per_worker":65,"stderr_bytes_per_worker":33,
         "batch_wait_limit_seconds":10,"output_cap":256}
def wire(obj):return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def quantile(values,q):
    if not values:return None
    ordered=sorted(values);return ordered[max(0,__import__('math').ceil(len(ordered)*q)-1)]
def summary(values):
    return {"n":len(values),"p50":quantile(values,.5),"p95":quantile(values,.95)}
def sample(source,n,repeat):
    import resource
    sys.path.insert(0,str(source))
    from process_supervisor import ProcessSupervisor
    from competition_run import CompetitionRun
    ids=[f"lane-{i:03d}" for i in range(n)]
    spec={"goal":"synthetic local lifecycle fixture","lanes":ids,"verifiers":["independent-placeholder"],"criteria":["terminal"],"budget":None}
    rss_unit={"Linux":"KiB","Darwin":"bytes"}.get(platform.system())
    child_before=resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu_start=time.process_time_ns();wall_start=time.monotonic_ns()
    rows={};peak_live=0;error=None;cleanup={"temporary_directory_deleted":False,"waitpid_childprocesserror":0,"owned_handles":0}
    with tempfile.TemporaryDirectory(prefix="ss-v18-b-") as tmp:
        root=pathlib.Path(tmp);sup=None
        try:
            with CompetitionRun(root/"run.db",spec) as run:
                with ProcessSupervisor(run,max_parallel=4,max_output_bytes=256,stop_grace_seconds=.04) as sup:
                    for offset in range(0,n,4):
                        batch=ids[offset:offset+4]
                        for lane in batch:
                            i=int(lane.split("-")[1]);mode=MODES[i%4];ready=root/(lane+".ready")
                            pid=sup.spawn(lane,[sys.executable,"-B",str(HERE/"worker.py"),lane,mode,str(ready)])
                            rows[lane]={"lane":lane,"mode":mode,"pid":pid,"stop_requested_ns":None,"reap_observed_upper_ns":None,
                                        "reap_observed_lower_ns":None,"terminal_observed_ns":None}
                        peak_live=max(peak_live,sum(j["state"]=="running" for j in sup.jobs.values()))
                        if peak_live>4:raise RuntimeError("parallel capacity exceeded")
                        deadline=time.monotonic()+10
                        while True:
                            if time.monotonic()>deadline:raise RuntimeError("batch deadline exceeded")
                            for lane in batch:
                                r=rows[lane]
                                if r["mode"] in ("term","kill") and r["stop_requested_ns"] is None and (root/(lane+".ready")).exists():
                                    if not sup.stop(lane):raise RuntimeError("owned stop request not accepted: "+lane)
                                    # Production supervisor timestamp for actual accepted request.
                                    r["stop_requested_ns"]=round(sup.jobs[lane]["requested"]*1e9)
                            start=time.monotonic_ns()
                            snap=sup.poll()
                            end=time.monotonic_ns()
                            for lane in batch:
                                r=rows[lane];job=sup.jobs[lane]
                                if r["reap_observed_upper_ns"] is None and job["process"].returncode is not None:
                                    # No extra poll: Popen.returncode already set by supervisor's actual poll.
                                    r["reap_observed_upper_ns"]=end
                                    # Earliest observation may be during stop() or during this poll.
                                    r["reap_observed_lower_ns"]=min(start,r["stop_requested_ns"] or start)
                                if r["terminal_observed_ns"] is None and snap[lane]["state"]!="running":
                                    r["terminal_observed_ns"]=end
                            if all(snap[lane]["state"]!="running" for lane in batch):break
                            time.sleep(.002)
                        for lane in batch:
                            r=rows[lane];s=snap[lane]
                            r.update(state=s["state"],returncode=s["returncode"],stdout_bytes=len(s["stdout"].encode()),
                                     stderr_bytes=len(s["stderr"].encode()),stdout_truncated=s["stdout_truncated"],stderr_truncated=s["stderr_truncated"])
                            out,err=payload(lane)
                            r["exact_output_match"]=(s["stdout"],s["stderr"])==(out,err)
                            if r["mode"] in ("term","kill"):
                                if r["stop_requested_ns"] is not None and r["reap_observed_upper_ns"] is not None:
                                    r["stop_to_owned_reap_upper_ns"]=r["reap_observed_upper_ns"]-r["stop_requested_ns"]
                                    r["stop_to_owned_reap_lower_ns"]=max(0,r["reap_observed_lower_ns"]-r["stop_requested_ns"])
                                    r["stop_to_terminal_upper_ns"]=r["terminal_observed_ns"]-r["stop_requested_ns"]
                                else:r["stop_to_owned_reap_upper_ns"]=None;r["stop_unknown_reason"]="missing actual accepted request or reap"
                            expected={"finished":("finished",0),"failed":("failed",7),"term":("stopped",-15),"kill":("stopped",-9)}[r["mode"]]
                            r["terminal_match"]=(r["state"],r["returncode"])==expected
                            if not (r["terminal_match"] and r["exact_output_match"] and not r["stdout_truncated"] and not r["stderr_truncated"]):
                                raise RuntimeError("terminal/output mismatch: "+lane)
                    status=run.status()
                    expected_ledger={lane:"finished" if rows[lane]["mode"]=="finished" else "failed" for lane in ids}
                    if status["workers"]!=expected_ledger:raise RuntimeError("ledger terminal mismatch")
                    events=run.observe(0,1000)["events"]
                    if len(events)!=2*n:raise RuntimeError("ledger event count mismatch")
                    ledger={"terminal_counts":{s:list(status["workers"].values()).count(s) for s in ("finished","failed")},
                            "events":len(events),"pending_stop":status["pending_stop"],"exact_terminal_match":True,
                            "serialized_event_json_bytes":len(wire(events))}
            cleanup["owned_handles"]=len(sup.jobs)
            for job in sup.jobs.values():
                p=job["process"]
                if p is None or p.returncode is None:raise RuntimeError("unreaped owned handle")
                try:os.waitpid(p.pid,os.WNOHANG)
                except ChildProcessError:cleanup["waitpid_childprocesserror"]+=1
                else:raise RuntimeError("owned child was not already reaped")
            if cleanup["owned_handles"]!=n or cleanup["waitpid_childprocesserror"]!=n:
                raise RuntimeError("owned child count/reap mismatch")
        except Exception as exc:
            error=f"{type(exc).__name__}: {exc}"
            if sup is not None:
                cleanup["owned_handles"]=len(sup.jobs)
                cleanup["all_owned_returncodes_known"]=all(j["process"] is None or j["process"].returncode is not None for j in sup.jobs.values())
        cleanup["temporary_directory_deleted"]=False
    cleanup["temporary_directory_deleted"]=not root.exists()
    child_after=resource.getrusage(resource.RUSAGE_CHILDREN);self_after=resource.getrusage(resource.RUSAGE_SELF)
    wall=time.monotonic_ns()-wall_start;cpu=time.process_time_ns()-cpu_start
    stops=[r["stop_to_owned_reap_upper_ns"] for r in rows.values() if r.get("stop_to_owned_reap_upper_ns") is not None]
    return {"n":n,"repeat":repeat,"status":"PASS" if error is None else "FAIL","error":error,
      "wall_ns":wall,"parent_process_cpu_ns":cpu,
      "owned_children_cpu_seconds":(child_after.ru_utime+child_after.ru_stime)-(child_before.ru_utime+child_before.ru_stime),
      "peak_rss":{"parent_process":self_after.ru_maxrss if rss_unit else None,"largest_waited_child":child_after.ru_maxrss if rss_unit else None,
                  "unit":rss_unit,"scope":"fresh sample process lifetime and largest waited child, not total concurrent RSS",
                  "unknown_reason":None if rss_unit else "platform ru_maxrss units not known"},
      "peak_supervisor_running_slots":peak_live,"rows":list(rows.values()),"cleanup":cleanup,
      "ledger":ledger if error is None else None,
      "captured_child_stdout_bytes":sum(r["stdout_bytes"] for r in rows.values()) if error is None else None,
      "captured_child_stderr_bytes":sum(r["stderr_bytes"] for r in rows.values()) if error is None else None,
      "stop_to_owned_reap_upper_ns":summary(stops),"stop_unknown_count":sum(i%4 in (2,3) for i in range(n))-len(stops)}
def _unknown_sample(n,repeat,kind,returncode=None):
    """A scheduled sample with no usable measurement; descendant cleanup unknown."""
    return {"n":n,"repeat":repeat,"status":"FAIL","error":kind,"failure_kind":kind,
            "metrics_unknown":True,"outer_returncode":returncode,
            "outer_direct_child_reaped":True if returncode is not None else None,
            "owned_descendants_reaped":None}
def _json_sample(raw):
    if type(raw) is not str or not raw or len(raw)>2*1024*1024:raise ValueError("invalid output size")
    def pairs(items):
        out={}
        for k,v in items:
            if k in out:raise ValueError("duplicate output member")
            out[k]=v
        return out
    def invalid(_):raise ValueError("nonfinite output value")
    def finite_float(text):
        import math
        value=float(text)
        if not math.isfinite(value):raise ValueError("nonfinite output value")
        return value
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=invalid,parse_float=finite_float)
def _valid_measurement(v,integer=True,nullable=False):
    if nullable and v is None:return True
    return (type(v) is int if integer else type(v) in (int,float)) and 0<=v<=2**63-1
def _validate_pass_shape(row,n):
    """Enough strict aggregate-field validation to avoid losing later samples."""
    import math
    if any(not _valid_measurement(row.get(k)) for k in ("wall_ns","parent_process_cpu_ns","captured_child_stdout_bytes","captured_child_stderr_bytes")):return False
    cpu=row.get("owned_children_cpu_seconds")
    if not _valid_measurement(cpu,False) or not math.isfinite(cpu):return False
    rss=row.get("peak_rss");ledger=row.get("ledger");rows=row.get("rows")
    if type(rss) is not dict or any(k not in rss or not _valid_measurement(rss[k],nullable=True) for k in ("parent_process","largest_waited_child")):return False
    if type(ledger) is not dict or not _valid_measurement(ledger.get("serialized_event_json_bytes")):return False
    if type(rows) is not list or len(rows)!=n:return False
    expected={f"lane-{i:03d}":MODES[i%4] for i in range(n)}
    seen=set()
    for item in rows:
        if type(item) is not dict or type(item.get("lane")) is not str:return False
        lane=item["lane"]
        if lane not in expected or lane in seen or item.get("mode")!=expected[lane]:return False
        seen.add(lane)
        if not _valid_measurement(item.get("stop_to_owned_reap_upper_ns"),nullable=True):return False
    return True
def _verified_cleanup(row,n):
    """Owned handles only; exact synthetic worker does not spawn descendants."""
    c=row.get("cleanup")
    if type(c) is not dict or c.get("temporary_directory_deleted") is not True:return False
    owned=c.get("owned_handles");reaped=c.get("waitpid_childprocesserror")
    if type(owned) is not int or type(reaped) is not int or not 0<=owned<=n or reaped!=owned:return False
    if row.get("status")=="PASS":return owned==n
    # A failed sample may have started fewer handles, but must attest all
    # actually owned return codes and explicit waitpid cleanup for each.
    return row.get("status")=="FAIL" and c.get("all_owned_returncodes_known") is True
def _not_run_sample(n,repeat,trigger):
    return {"n":n,"repeat":repeat,"status":"NOT_RUN",
            "error":"previous "+trigger+" cleanup unverified",
            "failure_kind":"previous_cleanup_unverified","metrics_unknown":True,
            "outer_returncode":None,"outer_direct_child_reaped":None,
            "owned_descendants_reaped":None}
def run_outer_sample(source,n,repeat):
    try:
        proc=subprocess.run([sys.executable,"-B",str(__file__),"--source-dir",str(source),"--sample",str(n),str(repeat)],capture_output=True,text=True,timeout=180)
    except subprocess.TimeoutExpired:
        # subprocess.run normally kills/waits its direct child on timeout,
        # but no actual exit or owned descendant cleanup record is returned.
        # Do not infer either from a timeout exception alone.
        return _unknown_sample(n,repeat,"outer_timeout")
    except (OSError,UnicodeError):
        return _unknown_sample(n,repeat,"outer_launch_or_decode_error")
    if proc.returncode:
        # CompletedProcess.returncode documents direct outer child exit only.
        return _unknown_sample(n,repeat,"outer_nonzero_exit",proc.returncode)
    try:
        row=_json_sample(proc.stdout)
        if type(row) is not dict:raise ValueError("invalid result object")
        if type(row.get("n")) is not int or type(row.get("repeat")) is not int or row["n"]!=n or row["repeat"]!=repeat:
            return _unknown_sample(n,repeat,"sample_identity_mismatch",proc.returncode)
        if row.get("status")=="PASS":
            if not _validate_pass_shape(row,n):raise ValueError("invalid pass measurements")
            if not _verified_cleanup(row,n):return _unknown_sample(n,repeat,"cleanup_unverified",proc.returncode)
        elif row.get("status")=="FAIL":
            if type(row.get("error")) is not str:raise ValueError("invalid fail result")
        else:raise ValueError("unknown result status")
        # Preserve valid original worker result byte semantics.
        return row
    except (ValueError,TypeError,KeyError,RecursionError):
        return _unknown_sample(n,repeat,"invalid_sample_output",proc.returncode)
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--source-dir",type=pathlib.Path,default=DEFAULT)
    ap.add_argument("--counts",nargs="+",type=int,default=list(COUNTS));ap.add_argument("--repeats",type=int,default=3)
    ap.add_argument("--sample",nargs=2,type=int,metavar=("N","REPEAT"))
    args=ap.parse_args();source=args.source_dir.resolve()
    if os.name!="posix":raise SystemExit("ProcessSupervisor requires POSIX; unsupported")
    if args.sample:
        n,r=args.sample
        if n not in COUNTS or r<0:raise SystemExit("invalid sample")
        print(wire(sample(source,n,r)).decode());return
    if not args.counts or any(n not in COUNTS for n in args.counts) or len(set(args.counts))!=len(args.counts) or args.repeats<3 or args.repeats>20:
        raise SystemExit("invalid fixed counts/repeats")
    runs=[];halt=None
    for n in args.counts:
        for r in range(args.repeats):
            if halt is not None:
                runs.append(_not_run_sample(n,r,halt));continue
            result=run_outer_sample(source,n,r);runs.append(result)
            if result["status"]!="PASS" and not _verified_cleanup(result,n):
                # Never spawn more owned processes after an unverified cleanup.
                # Retain the complete planned denominator, explicitly NOT_RUN.
                halt="outer timeout" if result.get("failure_kind")=="outer_timeout" else result.get("failure_kind","inner failure").replace("_"," ")
    aggregate=[]
    for n in args.counts:
        group=[r for r in runs if r["n"]==n];ok=[r for r in group if r["status"]=="PASS"]
        metrics={field:summary([r[field] for r in ok]) for field in ("wall_ns","parent_process_cpu_ns","owned_children_cpu_seconds","captured_child_stdout_bytes","captured_child_stderr_bytes")}
        metrics["parent_peak_rss"]=summary([r["peak_rss"]["parent_process"] for r in ok if r["peak_rss"]["parent_process"] is not None])
        metrics["largest_waited_child_peak_rss"]=summary([r["peak_rss"]["largest_waited_child"] for r in ok if r["peak_rss"]["largest_waited_child"] is not None])
        metrics["serialized_event_json_bytes"]=summary([r["ledger"]["serialized_event_json_bytes"] for r in ok])
        metrics["stop_to_owned_reap_upper_ns"]=summary([row["stop_to_owned_reap_upper_ns"] for r in ok for row in r["rows"] if row.get("stop_to_owned_reap_upper_ns") is not None])
        metrics["stop_to_owned_reap_upper_ns_by_mode"]={mode:summary([row["stop_to_owned_reap_upper_ns"] for r in ok for row in r["rows"] if row["mode"]==mode and row.get("stop_to_owned_reap_upper_ns") is not None]) for mode in ("term","kill")}
        failed=sum(r["status"]=="FAIL" for r in group);not_run=sum(r["status"]=="NOT_RUN" for r in group)
        aggregate.append({"n":n,"samples":len(group),"attempted":len(ok)+failed,"pass":len(ok),"failed":failed,"not_run":not_run,"metrics":metrics})
    files={name:sha(source/name) for name in ("process_supervisor.py","competition_run.py","durable_signal.py","signal_demo.py")}
    host={"os":platform.system(),"release":platform.release(),"machine":platform.machine(),"python":platform.python_version(),"sqlite":__import__("sqlite3").sqlite_version}
    print(json.dumps({"scope":"local owned POSIX child processes; synthetic logical lanes; not LLM agents","fixture":FIXTURE,
      "fixture_sha256":hashlib.sha256(wire(FIXTURE)).hexdigest(),"source_sha256":files,"benchmark_sha256":sha(HERE/"bench_supervisor.py"),
      "worker_sha256":sha(HERE/"worker.py"),"host":host,"host_sha256":hashlib.sha256(wire(host)).hexdigest(),
      "measurement_notes":{"stop":"accepted supervisor stop request to observed Popen.returncode after poll, upper bound includes poll and ledger work; not exact kernel exit time or signal delivery",
        "bytes":"captured complete ASCII child stdout/stderr; no IPC/TCP wire estimate; serialized event JSON separately",
        "quantiles":"nearest-rank p50/p95; small sample n reported; failed and NOT_RUN samples retained, excluded from successful quantiles; no new launches after unverified cleanup"},
      "samples":runs,"aggregate":aggregate},sort_keys=True,indent=2))
    if any(r["status"]!="PASS" for r in runs):raise SystemExit(1)
if __name__=="__main__":main()
