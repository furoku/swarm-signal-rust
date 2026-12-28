"""Read-only conjunction of structural completion and a pinned warning plan.

A positive result asserts only a local, authenticated committed prefix and
separately declared timing. It neither attests actual delivery nor authorizes
stopping or release. Expected plan and label pins are trusted caller inputs.
"""
import json
from collections import defaultdict
from hashlib import sha256

from auth_gate import _canonical
from certificate_gate import verify_certificate
from journal_gate import Journal
import warning_reconciliation as reconciliation
from warning_requirement_summary import normalize_labels, summarize


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _clone_json(obj):
    # Bounds before serialization; the detached bytes are what is later audited.
    reconciliation.bounds(obj)
    return reconciliation.parse_json(reconciliation.canonical(obj))


def _digest(obj):
    return sha256(_canonical(obj)).hexdigest()


def _layout(events, expected, labels):
    """Index only the authenticated committed snapshot; never observation claims."""
    offers = {}
    receipts = defaultdict(list)
    for env in events:
        e = env['event']
        if e['kind'] == 'offer':
            _require(e['id'] not in offers, 'duplicate offer')
            offers[e['id']] = e
        elif e['kind'] == 'receipt':
            receipts[(e['offer'], e['actor'])].append(e['id'])

    group = defaultdict(list)
    for row in expected:
        group[row['warning_id']].append(row)
    mandatory = {(r['warning_id'], r['recipient']): r['mandatory'] for r in labels}
    rows = []
    blockers = []
    for warning_id in sorted(group):
        plan_rows = group[warning_id]
        recipients = {p['recipient'] for p in plan_rows}
        hashes = {p['evidence_sha256'] for p in plan_rows}
        offer = offers.get(warning_id)
        if offer is None:
            offer_status = 'MISSING'
        elif len(hashes) != 1 or offer['evidence_sha256'] not in hashes:
            offer_status = 'EVIDENCE_MISMATCH'
        elif set(offer['recipients']) != recipients or len(offer['recipients']) != len(recipients):
            offer_status = 'RECIPIENT_SET_MISMATCH'
        else:
            offer_status = 'SIGNED_COMMITTED_MATCH'
        for p in sorted(plan_rows, key=lambda x: x['recipient']):
            recipient = p['recipient']
            required = mandatory[(warning_id, recipient)]
            rs = receipts.get((warning_id, recipient), [])
            if len(rs) > 1:
                receipt_status = 'CONFLICT'
            elif not rs:
                receipt_status = 'MISSING'
            elif offer_status != 'SIGNED_COMMITTED_MATCH':
                receipt_status = 'OFFER_MISMATCH'
            else:
                receipt_status = 'SIGNED_COMMITTED_MATCH'
            matched = offer_status == receipt_status == 'SIGNED_COMMITTED_MATCH'
            rows.append(dict(warning_id=warning_id, recipient=recipient, mandatory=required,
                             offer_status=offer_status, receipt_status=receipt_status,
                             receipt_ids=sorted(rs), signed_committed_match=matched))
            if required and not matched:
                blockers.append(dict(reason='MANDATORY_LEDGER_MISMATCH', warning_id=warning_id,
                                     recipient=recipient, offer_status=offer_status,
                                     receipt_status=receipt_status))
    return rows, blockers


def review(certificate, journal, artifact, evidence, verifier_key, expected_run_id,
           data, observation_keys, *, expected_plan_sha256, labels, expected_label_sha256):
    result = dict(status='HOLD', blockers=[], verified_layout=None,
                  declared_summary=None, automatic_stop_allowed=False,
                  release_certified=False, actual_delivery_verified=False,
                  actual_receipt_verified=False, actual_time_attested=False)
    stage = 'INVALID_INPUT'
    try:
        _require(isinstance(journal, Journal), 'not journal')
        _require(type(certificate) is dict and len(certificate) == 8, 'certificate shape')
        c = json.loads(_canonical(certificate))
        _require(type(evidence) is dict and len(evidence) <= 10000, 'evidence map')
        ev = dict(evidence)  # legacy verifies exact digest set and immutable bytes
        _require(type(observation_keys) is dict and len(observation_keys) <= 10000,
                 'observation keys')
        keys = dict(observation_keys)
        q = _clone_json(data)
        l = _clone_json(labels)

        stage = 'CERTIFICATE_VERIFICATION_FAILED'
        version_before = journal._version()
        report = verify_certificate(c, journal, artifact, ev, verifier_key, expected_run_id)
        _require(report['status'] == 'PASS', 'certificate verification')

        # The legacy verifier does not expose its captured bytes. Obtain an
        # authenticated snapshot, detach it, and insist that it is exactly the
        # prefix verified by the certificate. Track concurrent change even if
        # a writer restores previous content before the next check.
        stage = 'VERIFIED_PREFIX_MISMATCH_OR_GAP'
        with journal._txn():
            _require(journal._version() == version_before, 'journal changed')
            captured, pending = journal._snapshot()
            manifest_bytes = _canonical(journal._manifest)
            prefix_bytes = _canonical(captured)
            _require(not pending, 'pending gap')
            _require(len(captured) == c['event_count'], 'event count mismatch')
            _require(sha256(prefix_bytes).hexdigest() == c['journal_sha256'], 'prefix mismatch')
            _require(sha256(manifest_bytes).hexdigest() == c['manifest_sha256'], 'manifest mismatch')
            _require(journal._version() == version_before, 'journal changed')
        _require(journal._version() == version_before, 'journal changed')
        # Parse detached immutable bytes, not any journal-owned mutable object.
        events = json.loads(prefix_bytes)
        manifest = json.loads(manifest_bytes)
        _require(manifest['run_id'] == expected_run_id == c['run_id'], 'run mismatch')

        stage = 'EXPECTED_PLAN_OR_LABEL_INVALID'
        _require(q['plan']['run_sha256'] == c['manifest_sha256'], 'plan run mismatch')
        summary = summarize(q, keys, expected_plan_sha256=expected_plan_sha256,
                            labels=l, expected_label_sha256=expected_label_sha256)
        normalized = normalize_labels(l)
        result['declared_summary'] = summary

        stage = 'LEDGER_LAYOUT_INVALID'
        rows, blockers = _layout(events, q['plan']['expected'], normalized['labels'])
        result['verified_layout'] = dict(manifest_sha256=_digest(manifest),
                                         journal_sha256=sha256(prefix_bytes).hexdigest(),
                                         event_count=len(events), pairs=rows,
                                         mandatory_pairs=sum(r['mandatory'] for r in rows),
                                         mandatory_matched=sum(r['mandatory'] and r['signed_committed_match'] for r in rows),
                                         ordinary_pairs=sum(not r['mandatory'] for r in rows),
                                         ordinary_matched=sum(not r['mandatory'] and r['signed_committed_match'] for r in rows))
        result['blockers'].extend(blockers)
        if summary['mandatory_hold']:
            result['blockers'].append(dict(reason='MANDATORY_DECLARED_STAGE_UNRESOLVED',
                                           required_stage=summary['required_stage'],
                                           unresolved=summary['mandatory_unresolved']))
        stage = 'VERIFIED_PREFIX_MISMATCH_OR_GAP'
        # The result is for an exact historical prefix, but concurrent writes
        # observed while reviewing it conservatively invalidate this call.
        _require(journal._version() == version_before, 'journal changed')
        if not result['blockers']:
            result['status'] = 'LOCAL_SCOPE_PASS'
    except Exception:
        result['blockers'].append(dict(reason=stage))
    return result
