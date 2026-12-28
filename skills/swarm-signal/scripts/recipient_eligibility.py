"""Trusted-host opt-in composition; no actual delivery/access/identity proof.

Only this recipient's bounded eligibility is returned. Host authenticates the
caller, separately pins scope, and supplies existing operator audit material.
No recipient gets operator blobs, audit records, IDs, or denial details here.
"""
import failure_link_audit as linkage
import failure_card_v2 as cards
import evidence_scope_gate as scope_gate

def _result(eligible=False):
    return dict(version=1,evidence_state="READ_PREFLIGHT_PASSED_UNVERIFIED" if eligible else "UNKNOWN",
                continue_exploration=True,retest_if_authorized=not eligible,
                recipient_read_verified=False,recipient_identity_attested=False,
                automatic_stop_allowed=False,automatic_broadcast_allowed=False,causal_credit=0)

def review_recipient(data,keys,offer_id,recipient,scope,expected_scope_sha256,payload_hex):
    """Bind eligibility to one signed offer recipient and the card evidence.
    Result is advisory only, including if the receipt or verdict is missing.
    Invalid signed input raises rather than becoming positive evidence.
    """
    report=linkage.audit(data,keys)
    matches=[x for x in report['links'] if x['offer_id']==offer_id and x['recipient']==recipient]
    if len(matches)!=1 or type(scope) is not dict:return _result()
    target=matches[0]
    card=next((c for c in data['cards'] if cards.digest(c)==target['card_id']),None)
    if card is None or card['evidence_sha256'] is None:return _result()
    if scope.get('owner')!=target['producer'] or scope.get('evidence_sha256')!=card['evidence_sha256']:return _result()
    request=dict(version=1,manifest=data['manifest'],scope=scope,expected_scope_sha256=expected_scope_sha256,
                 requester=recipient,operation="READ",requested_recipients=[],warning=True,payload_hex=payload_hex)
    preflight=scope_gate.authorize(request)
    return _result(preflight['allowed'] is True)
