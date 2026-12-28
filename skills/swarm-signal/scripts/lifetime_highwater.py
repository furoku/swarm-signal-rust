"""Optional trusted-caller declared clock high-water policy.

The prior pin must be preserved by the trusted caller outside this pure
wrapper. No wall-time attestation, anti-rollback storage, or stop authority.
The existing lifetime audit remains unchanged; its nested report is intact.
"""
import argparse,sys
import failure_card_lifetime as lifetime
import failure_card_v2 as v2
MAX_BYTES=32*1024*1024
def need(ok,msg):
    if not ok:raise ValueError(msg)
def exact(v,fields,label):
    need(type(v) is dict and set(v)==set(fields.split()),'invalid '+label+' fields')
def digest(v):return v2.digest(v)
def _pin(p):
    exact(p,'version run_sha256 clock_id high_water_ms observation_evidence_sha256','pin')
    need(type(p['version']) is int and p['version']==1,'invalid pin version')
    v2.sha(p['run_sha256'],'pin run');v2.ident(p['clock_id'],'pin clock')
    need(type(p['high_water_ms']) is int and 0<=p['high_water_ms']<=2**63-1,'invalid pin high water')
    v2.sha(p['observation_evidence_sha256'],'pin evidence')
    return dict(p)
def _candidate_pin(run,clock):
    return dict(version=1,run_sha256=run,clock_id=clock['clock_id'],high_water_ms=clock['now_ms'],observation_evidence_sha256=clock['evidence_sha256'])
def audit(data):
    v2._bound(data);need(len(v2.canonical(data))<=MAX_BYTES,'input exceeds bound')
    exact(data,'version run_sha256 prior_pin lifetime','input')
    need(type(data['version']) is int and data['version']==1,'invalid version');run=v2.sha(data['run_sha256'],'run')
    prior=None if data['prior_pin'] is None else _pin(data['prior_pin'])
    base=lifetime.audit(data['lifetime']);clock=base['clock']
    current_known=clock['now_ms'] is not None
    same=prior is not None and prior['run_sha256']==run and current_known and prior['clock_id']==clock['clock_id']
    safe=False;next_pin=None
    if prior is not None and prior['run_sha256']!=run:
        state='PIN_RUN_MISMATCH'
    elif not current_known:
        state='CLOCK_UNKNOWN'
        # Preserve only a pin already scoped to the requested run, never
        # overwrite trustworthy prior history with an unknown clock.
        next_pin=prior
    elif prior is None:
        state='INITIAL_DECLARED_PIN_REQUIRED'
        next_pin=_candidate_pin(run,clock)
    elif not same:
        state='PIN_CLOCK_MISMATCH'
    elif clock['now_ms']<prior['high_water_ms']:
        state='DECLARED_CLOCK_ROLLBACK';next_pin=prior
    else:
        state='DECLARED_NONDECREASING';safe=True
        next_pin=prior if clock['now_ms']==prior['high_water_ms'] else _candidate_pin(run,clock)
    advice=base['advice']
    # Preserve conflict/no-target semantics, but no exact-repeat advisory
    # without a same-scope comparable high-water pin.
    if not safe and advice=='AVOID_EXACT_REPEAT_ADVISORY':advice='RETEST'
    report=dict(version=1,status=state,run_sha256=run,current_clock=clock,prior_pin=prior,
                proposed_next_pin=next_pin,proposed_next_pin_sha256=digest(next_pin) if next_pin is not None else None,
                base_lifetime_report=base,base_lifetime_report_sha256=base['report_sha256'],
                advice=advice,exact_repeat_advisory_allowed=safe and advice=='AVOID_EXACT_REPEAT_ADVISORY',
                trusted_pin_storage_verified=False,wall_time_authenticity_verified=False,
                clock_provenance_verified=False,comparison_certified=False,automatic_stop_allowed=False,
                deletion_allowed=False,identity_attested=False,
                limitations=['Caller must retain the prior high-water pin in trusted storage and supply it on each evaluation. Pure wrapper does not authenticate storage, clocks, elapsed time or actual execution.',
                             'Unknown/initial/mismatched/backward clock cannot re-enable exact-repeat advice. Proposed pins are declarations, not storage writes.'])
    report['report_sha256']=digest(report);return report
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input');args=ap.parse_args(argv)
    try:
        with open(args.input,'rb') as f:data=lifetime.load_json(f.read(MAX_BYTES+1))
        print(v2.canonical(audit(data)).decode('utf-8'))
    except (ValueError,OSError,TypeError,UnicodeError,RecursionError):
        print('invalid high-water lifetime policy',file=sys.stderr);return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
