#!/usr/bin/env python3
"""Gemini Web Task handoff guard for Swarm Signal (stdlib-only, UNVERIFIED auxiliary)."""
import hashlib, json, math, pathlib, re, sys
HEX64 = re.compile(r"\A[0-9a-f]{64}\Z")
INVALID_ID = "<invalid>"
ID_SECRET_RE = re.compile(
    r"(?i)(secret|passw(?:ord|d)|passphrase|credential|bearer(?:$|[^a-z0-9])|basic\s+[a-z0-9+/=]{8,}"
    r"|(?:synthetic|secret|api|private|access|auth|client|signing|verifier|actor|operator|master|hmac)[\s_-]?key"
    r"|token(?![\s_-]?(?:count|budget|limit|usage|izer|ized|ize)s?(?:$|[^a-z0-9]))|(?:key|pwd|auth(?:orization)?|cookie|session)\s*[:=]"
    r"|(?-i:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,}|sk-[A-Za-z0-9_-]{16,}|(?:AKIA|ASIA)[0-9A-Z]{16}"
    r"|AIza[0-9A-Za-z_-]{20,}|xox[baprs]-[0-9A-Za-z-]{10,}|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,})"
    r"|begin\s+[a-z0-9\s]*key|://[^/\s:@]+:[^/\s@]+@|秘密鍵|シークレット|パスワード|apiキー)"
)
LEAK_RE = re.compile(
    r"(?i)(api[_-]?key|secret|passw(?:ord|d)|passphrase|credential|token\s*[:=]"
    r"|(?:synthetic|secret|api|auth|access|refresh|bearer|session|id|csrf|oauth|pat|client|private)[\s_-]?token"
    r"|bearer\s+\S+|(?:private|access|auth|signing|verifier|actor|operator|hmac)[\s_-]?key|traceback"
    r"|(?-i:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,}|sk-[A-Za-z0-9_-]{16,}|(?:AKIA|ASIA)[0-9A-Z]{16}"
    r"|AIza[0-9A-Za-z_-]{20,}|xox[baprs]-[0-9A-Za-z-]{10,}|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,})"
    r"|begin\s+[a-z0-9\s]*key|://[^/\s:@]+:[^/\s@]+@|秘密鍵|シークレット|パスワード|apiキー)"
)

def _valid_id(v: object) -> bool:
    return isinstance(v, str) and 1 <= len(v) <= 128 and v == v.strip() and v != INVALID_ID and v.isprintable() and not ID_SECRET_RE.search(v)

def _safe_id(v: object, pool: object = None) -> str:
    return v if (_valid_id(v) and (pool is None or v in pool)) else INVALID_ID

def _parse_json(raw: str) -> object:
    def no_dup(pairs: list[tuple[str, object]]) -> dict[str, object]:
        d: dict[str, object] = {}
        for k, v in pairs:
            if k in d:
                raise ValueError("duplicate_json_key")
            d[k] = v
        return d
    def strict_float(s: str) -> float:
        v = float(s)
        if not math.isfinite(v):
            raise ValueError("nonfinite_json_number")
        return v
    def no_const(_s: str) -> object:
        raise ValueError("nonstandard_json_constant")
    return json.loads(raw, object_pairs_hook=no_dup, parse_float=strict_float, parse_constant=no_const)

def _rows(obj: object, tag: str, errs: list[str]) -> list[dict]:
    ok = isinstance(obj, list) and all(isinstance(x, dict) for x in obj)
    if obj is not None and not ok:
        errs.append(f"invalid_list:{tag}")
    return obj if ok else []

def inspect_bundle(b: object) -> dict:
    if not isinstance(b, dict):
        return {"ok": False, "certification": "UNVERIFIED_AUXILIARY", "errors": ["invalid_root"]}
    errs = []
    h64 = lambda v: isinstance(v, str) and len(v) == 64 and bool(HEX64.fullmatch(v))
    s_ne = lambda v: isinstance(v, str) and bool(v.strip()) and not any(0xD800 <= ord(c) <= 0xDFFF for c in v)
    def req(cond: bool, code: str) -> bool:
        errs.extend(() if cond else (code,))
        return cond
    run_id, goal = b.get("run_id"), b.get("goal_sha256")
    ok_run = req(_valid_id(run_id), "missing_run_id")
    req(h64(goal), "invalid_goal_sha256")
    req(b.get("certified") is not True, "auxiliary_cannot_claim_certified")
    tasks, cps, offers, facts, seen, adopted, evidence = {}, {}, {}, {}, set(), [], set()
    for t in _rows(b.get("tasks"), "tasks", errs):
        tid = t.get("task_id")
        if req(_valid_id(tid) and tid not in tasks and s_ne(t.get("hypothesis")), f"invalid_task:{_safe_id(tid)}"):
            req(ok_run and t.get("run_id") == run_id and h64(t.get("goal_sha256")) and t.get("goal_sha256") == goal, f"goal_mismatch:{tid}")
            tasks[tid] = t
    req(bool(tasks), "missing_tasks")
    for cp in _rows(b.get("checkpoints"), "checkpoints", errs):
        cid, tid, sha, par, ver = cp.get("id"), cp.get("task_id"), cp.get("artifact_sha256"), cp.get("parent_id"), cp.get("verifier")
        if req(_valid_id(cid) and cid not in cps and isinstance(tid, str) and tid in tasks and h64(sha) and (par is None or (isinstance(par, str) and par in cps)), f"invalid_checkpoint:{_safe_id(cid)}"):
            req("run_id" not in cp or (ok_run and cp.get("run_id") == run_id), f"checkpoint_run_mismatch:{cid}")
            req(h64(cp.get("goal_sha256")) and cp.get("goal_sha256") == goal, f"checkpoint_goal_mismatch:{cid}")
            if cp.get("verified") is not True and ver is not None:
                req(_valid_id(ver), f"unindependent_verifier:{cid}")
            ok_v = cp.get("verified") is True and req(_valid_id(ver) and ver != tid, f"unindependent_verifier:{cid}")
            evidence.update((sha,) if ok_v else ())
            cps[cid] = {**cp, "verified": ok_v}
    for of in _rows(b.get("offers"), "offers", errs):
        oid, src, dst, esha = of.get("id"), of.get("from_task"), of.get("to_tasks"), of.get("evidence_sha256")
        if req(_valid_id(oid) and oid not in offers and isinstance(src, str) and src in tasks and h64(esha) and s_ne(of.get("repro")) and isinstance(dst, list) and bool(dst) and all(isinstance(r, str) and r in tasks and r != src for r in dst), f"invalid_offer:{_safe_id(oid)}"):
            offers[oid] = of
            evidence.add(esha)
    for rc in _rows(b.get("receipts"), "receipts", errs):
        oid, by, disp, cid = rc.get("offer_id"), rc.get("by_task"), rc.get("disposition"), rc.get("checkpoint_id")
        if req(isinstance(oid, str) and oid in offers and isinstance(by, str) and by in offers[oid]["to_tasks"] and isinstance(disp, str) and disp in {"adopted", "rejected", "duplicate"} and (cid is None or _valid_id(cid)) and (oid, by) not in seen, f"invalid_receipt:{_safe_id(oid, offers)}:{_safe_id(by, tasks)}"):
            seen.add((oid, by))
            cp = cps.get(cid) if isinstance(cid, str) else None
            if disp == "adopted" and req(bool(cp and cp["task_id"] == by and cp["verified"]), f"unverified_adoption:{oid}:{by}"):
                adopted.append(oid)
    errs.extend(f"unhandled_offer:{oid}:{r}" for oid, of in offers.items() for r in of["to_tasks"] if (oid, r) not in seen)
    for it in _rows(b.get("intelligence"), "intelligence", errs):
        fid, txt, src, sup = it.get("fact_id"), it.get("summary"), it.get("source_sha256"), it.get("supersedes")
        if req(_valid_id(fid) and fid not in facts and h64(src) and src in evidence and (sup is None or (isinstance(sup, str) and sup in facts)), f"invalid_intelligence_lineage:{_safe_id(fid)}") and req(isinstance(txt, str) and 1 <= len(txt.strip()) <= 240 and all(c.isprintable() or c == "\u3000" for c in txt) and not LEAK_RE.search(txt), f"unrefined_or_sensitive_intelligence:{fid}"):
            facts[fid] = it
    rid, rtask = b.get("resume_from"), b.get("resume_task")
    cp = cps.get(rid) if isinstance(rid, str) else None
    rsha = cp["artifact_sha256"] if (rid is not None or rtask is not None) and req(bool(cp and cp["verified"] and isinstance(rtask, str) and rtask in tasks and rtask != cp["task_id"]), f"invalid_resume:{_safe_id(rid, cps)}:{_safe_id(rtask, tasks)}") else None
    superseded = {i["supersedes"] for i in facts.values() if i.get("supersedes")}
    return {"ok": not errs, "certification": "UNVERIFIED_AUXILIARY", "mode": "resume" if (rid is not None or rtask is not None) else "handoff",
            "resume_artifact_sha256": None if errs else rsha, "adopted_offers": [] if errs else sorted(adopted), "active_facts": [] if errs else sorted(set(facts) - superseded), "errors": errs}

def selftest() -> int:
    g, e1, e2, a1, a2 = (hashlib.sha256(s.encode()).hexdigest() for s in ("goal-1", "ev-1", "ev-2", "art-1", "art-2"))
    t = lambda i, hyp, gs=g: {"task_id": i, "run_id": "syn-1", "goal_sha256": gs, "hypothesis": hyp}
    cp1, of1 = {"id": "cp1", "task_id": "t2", "goal_sha256": g, "artifact_sha256": a1, "verified": True, "verifier": "v1"}, {"id": "of1", "from_task": "t1", "to_tasks": ["t2"], "evidence_sha256": e1, "repro": "10k rows -> RSS 540MB"}
    base = {"run_id": "syn-1", "goal_sha256": g, "tasks": [t("t1", "batch"), t("t2", "stream")], "checkpoints": [cp1], "offers": [of1],
            "receipts": [{"offer_id": "of1", "by_task": "t2", "disposition": "adopted", "checkpoint_id": "cp1"}], "intelligence": [{"fact_id": "f1", "summary": "Batch spikes RSS >512MB on 10k rows; stream chunk=256 passes.", "source_sha256": e1}]}
    bad = {**base, "certified": True, "resume_from": "cp1", "resume_task": "t1", "tasks": [t("t1", "batch"), t("t2", "stream", e2)], "checkpoints": [{**cp1, "verifier": "t2"}],
           "offers": [of1, {"id": "of2", "from_task": "t2", "to_tasks": ["t1"], "evidence_sha256": e2, "repro": "lock timeout"}], "intelligence": [{"fact_id": "f9", "summary": "api_key=leak", "source_sha256": e1}]}
    res = {**base, "resume_from": "cp1", "resume_task": "t3", "tasks": [*base["tasks"], t("t3", "stream+idx")], "checkpoints": [cp1, {"id": "cp2", "task_id": "t3", "parent_id": "cp1", "goal_sha256": g, "artifact_sha256": a2, "verified": True, "verifier": "v1"}],
           "intelligence": [*base["intelligence"], {"fact_id": "f2", "summary": "Indexed stream cuts P95 42% on synthetic 10k fixture.", "source_sha256": a2, "supersedes": "f1"}]}
    r1, r2, r3 = map(inspect_bundle, (base, bad, res))
    exp = {"auxiliary_cannot_claim_certified", "goal_mismatch:t2", "unindependent_verifier:cp1", "unverified_adoption:of1:t2", "unhandled_offer:of2:t1", "unrefined_or_sensitive_intelligence:f9", "invalid_resume:cp1:t1"}
    cases = {"normal": r1["ok"] and r1["adopted_offers"] == ["of1"] and r1["active_facts"] == ["f1"], "mismatch": (not r2["ok"]) and exp.issubset(r2["errors"]), "resume": r3["ok"] and r3["mode"] == "resume" and r3["resume_artifact_sha256"] == a1 and r3["active_facts"] == ["f2"]}
    print(json.dumps({"selftest_ok": all(cases.values()), "cases": cases, "certification": "UNVERIFIED_AUXILIARY"}, sort_keys=True))
    return 0 if all(cases.values()) else 1

def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        return selftest()
    if len(argv) != 1 or argv[0] in {"-h", "--help"}:
        sys.stderr.write("usage: task_handoff_guard.py <bundle.json | - | --selftest>\n")
        return 2
    try:
        raw = (sys.stdin.buffer.read() if argv[0] == "-" else pathlib.Path(argv[0]).read_bytes()).decode("utf-8")
        data = _parse_json(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        out = {"ok": False, "certification": "UNVERIFIED_AUXILIARY", "errors": [f"input_error:{type(exc).__name__}"]}
    else:
        out = inspect_bundle(data)
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    return 0 if out["ok"] else 1

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
