"""Optional local batch for a caller-provided immutable signed snapshot."""
import failure_link_audit as linkage
import failure_card_v2 as cards
import evidence_scope_gate as scope_gate
from recipient_eligibility import _result


def review_batch(data, keys, queries):
    """Audit once, index exact signed obligations, preserve query semantics."""
    if type(queries) is not list or len(queries)>1000:
        raise ValueError("invalid bounded batch")
    for q in queries:
        if type(q) not in (tuple,list) or len(q)!=5:
            raise ValueError("invalid batch query arity")
    report=linkage.audit(data,keys)
    if not queries:
        return []
    links=report['links']
    # The audited identities are plain strings. Store lists to preserve
    # the baseline's cardinality check, even if invariant changes later.
    by_pair={}
    for link in links:
        by_pair.setdefault((link['offer_id'],link['recipient']),[]).append(link)
    by_card=None
    results=[]
    for offer_id,recipient,scope,pin,payload in queries:
        if type(offer_id) is str and type(recipient) is str:
            matches=by_pair.get((offer_id,recipient),())
        else:
            # Preserve exact baseline Python equality for non-string inputs,
            # including unhashable objects, not merely a broad denial.
            matches=[x for x in links if x['offer_id']==offer_id and x['recipient']==recipient]
        if len(matches)!=1 or type(scope) is not dict:
            results.append(_result());continue
        target=matches[0]
        if by_card is None:
            by_card={}
            for card in data['cards']:
                by_card.setdefault(cards.digest(card),card)
        card=by_card.get(target['card_id'])
        if card is None or card['evidence_sha256'] is None:
            results.append(_result());continue
        if scope.get('owner')!=target['producer'] or scope.get('evidence_sha256')!=card['evidence_sha256']:
            results.append(_result());continue
        request=dict(version=1,manifest=data['manifest'],scope=scope,expected_scope_sha256=pin,
                     requester=recipient,operation='READ',requested_recipients=[],warning=True,payload_hex=payload)
        preflight=scope_gate.authorize(request)
        results.append(_result(preflight['allowed'] is True))
    return results
