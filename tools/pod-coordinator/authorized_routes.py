"""Topology adapter for an EXISTING authenticated exact-recipient decision.

No ACL, authentication, recipient selection, notification, receipt authentication
or certification occurs here. Provide exact recipients from the existing SS
routing authority; pod labels are routing hints, not principals or receipts.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class PodRoute:
    pod: int
    actor_ids: tuple[str,...]

def group_authorized_recipients(actor_pods, authorized_actor_ids):
    """Return immutable groups; never add a pod peer to the authorized set.

    Validate inputs fail-closed (duplicates, unknown actors, nonnumeric pods).
    Exact actor IDs within each group preserve incoming order.
    """
    ordered=tuple(authorized_actor_ids)
    if any(not isinstance(a,str) or not a for a in ordered):
        raise ValueError("actor id must be a nonempty string")
    if len(set(ordered))!=len(ordered):
        raise ValueError("duplicate actor")
    groups={}
    for actor in ordered:
        pod=actor_pods.get(actor)
        if type(pod) is not int or pod<0:
            raise ValueError("unknown actor or bad pod")
        groups.setdefault(pod,[]).append(actor)
    return tuple(PodRoute(pod,tuple(actors)) for pod,actors in sorted(groups.items()))

def flatten_plan(plan):
    return tuple(a for route in plan for a in route.actor_ids)

def verify_plan_membership(actor_pods, authorized_actor_ids, plan):
    """Check an untrusted topology plan against the original authority."""
    expected=group_authorized_recipients(actor_pods,authorized_actor_ids)
    return tuple(plan)==expected

def compare_coverage(authorized_actor_ids, validated_receipt_actor_ids):
    """Coverage arithmetic only, AFTER existing SS authenticated receipt checks.
    A pod ack is never expanded to individual receipts.
    """
    expected=tuple(authorized_actor_ids)
    received=tuple(validated_receipt_actor_ids)
    if any(not isinstance(x,str) or not x for x in expected+received):
        raise ValueError("invalid actor id")
    if len(set(expected))!=len(expected) or len(set(received))!=len(received):
        raise ValueError("duplicates must be resolved by journal, not counted")
    return {"missing":tuple(sorted(set(expected)-set(received))),
            "unexpected":tuple(sorted(set(received)-set(expected))),
            "complete":set(expected)==set(received)}
