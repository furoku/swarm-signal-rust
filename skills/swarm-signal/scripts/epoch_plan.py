"""Host-local preflight for independent run epochs; never generates or exports keys.

Caller must keep historical keys in a distinct verification-only custody scope
and disable old accepting endpoints independently. Static Journal keys neither
enforce revocation nor prove custody. This pure validator does not activate,
archive, delete, revoke or transmit anything. Inputs belong to trusted host.
"""
import json
from hashlib import sha256
from auth_gate import _canonical,_manifest_roles,_key,_effective_key
from completion_gate import Manifest

def validate_epoch_transition(old_manifest,old_keys,new_manifest,new_keys):
    """Return key-free plan metadata or raise ValueError; no state changes."""
    def snapshot(manifest,keys):
        raw=_canonical(manifest)
        detached=json.loads(raw)
        roles=_manifest_roles(detached)
        Manifest.parse(detached)
        if type(keys) is not dict:
            raise ValueError('Invalid epoch key configuration.')
        detached_keys=keys.copy()
        if set(detached_keys)!=set(roles) or not all(type(k) is str and _key(v) for k,v in detached_keys.items()):
            raise ValueError('Invalid epoch key configuration.')
        effective={_effective_key(v) for v in detached_keys.values()}
        if len(effective)!=len(roles):
            raise ValueError('Epoch actors require independent HMAC keys.')
        return detached['run_id'],sha256(raw).hexdigest(),effective
    old_run,old_hash,old_effective=snapshot(old_manifest,old_keys)
    new_run,new_hash,new_effective=snapshot(new_manifest,new_keys)
    if old_run==new_run or old_hash==new_hash:
        raise ValueError('New epoch requires distinct run and manifest identities.')
    if old_effective & new_effective:
        raise ValueError('New epoch requires independent HMAC keys across all actors and prior epoch.')
    return dict(status='ISOLATED_EPOCH_PLAN_VALIDATED',version=1,
                old_run_id=old_run,old_manifest_sha256=old_hash,
                new_run_id=new_run,new_manifest_sha256=new_hash,
                old_acceptance_changed=False,new_epoch_activated=False,
                revocation_proven=False,historical_verify_only_enforced=False,
                requires_host_actions=['ISOLATE_NEW_JOURNAL','DISABLE_OLD_ACCEPTING_ENDPOINTS',
                                       'PROTECT_HISTORICAL_VERIFICATION_KEYS'])
