"""Optional append outcome observation over the unchanged local transport wire.

LOCAL_NOT_SENT means this invocation did not attempt the request frame, not
that the envelope was never stored. UNKNOWN means transmission was attempted
without an authenticated valid result. Signed rejection is the remote status,
not independent proof of absence. Do not infer adoption or verification.
"""
import hmac
import json
import math
import time

import transport_gate as wire

_REMOTE = frozenset(("ACCEPTED", "DUPLICATE", "GAP", "REJECTED"))

def _result(status, authenticated=False):
    return {"status": status, "authenticated_response": authenticated}

def append_observed(client, envelope):
    """Return a bounded status only; no detailed authentication oracle or retry.

    After UNKNOWN, reconcile against independently observed journal or retry
    the exact same signed envelope (never invent a new identity).
    """
    attempted = False
    try:
        wire._need(type(client) is wire.Client and client.mh is not None)
        timeout = client.timeout
        wire._need(type(timeout) in (int,float) and math.isfinite(timeout) and 0 < timeout <= 60)
        deadline = time.monotonic() + timeout
        def remaining():
            budget = deadline - time.monotonic()
            wire._need(budget > 0)
            return budget
        address, actor, key, mh = client.address, client.actor, client.key, client.mh
        wire._need(type(address) is tuple and len(address) == 2
                   and address[0] == '127.0.0.1' and type(address[0]) is str
                   and type(address[1]) is int and 1 <= address[1] <= 65535
                   and type(actor) is str and wire._key(key) and wire._hex(mh))
        request = {"op":"append","envelope":envelope}
        wire._request_shape(request)
        # Snapshot canonical exact request, and bound full frame prior to connecting.
        request = json.loads(wire._canonical(request))
        def frame(ch):
            return wire._frame(dict(actor=actor, challenge=ch, request=request,
                                    mac=wire._mac(key,mh,actor,ch,'request',request)))
        frame('0'*64)
        with wire.socket.create_connection(address,timeout=remaining()) as sock:
            challenge = wire._recv(sock,remaining())
            wire._need(wire._exact(challenge,{'challenge'}) and wire._hex(challenge['challenge']))
            ch = challenge['challenge']
            data = frame(ch)
            sock.settimeout(remaining())
            # Set before sendall: a partial write followed by an error is uncertain.
            attempted = True
            sock.sendall(data)
            result = wire._recv(sock,remaining())
            wire._need(wire._exact(result,{'response','mac'}) and type(result['response']) is dict and wire._hex(result['mac']))
            response = result['response']
            expected = wire._mac(key,mh,actor,ch,'response',response)
            wire._need(hmac.compare_digest(expected,result['mac']))
            wire._need(wire._exact(response,{'status'}) and type(response['status']) is str and response['status'] in _REMOTE)
            remaining()
            return _result(response['status'],True)
    except Exception:
        return _result('UNKNOWN' if attempted else 'LOCAL_NOT_SENT')
