"""Lossless JSON delta stream: fixed source positions and exact lexical timestamps.

Wire: the initial record has k (aliases), s (scope), d (full states)
and t (timestamp vector). Subsequent records have t, optional s and
optional d (index->recursive patch). A numeric first timestamp is the
difference from previous first timestamp plus previous interval; later
positions are microsecond differences from this frame's first timestamp.
Literal timestamps are always permitted and preserve alternate spellings.

Patch codes: [0, value] replacement, [1, changes, removals] object patch,
[2, retained-prefix-length, appended-values] array-splice patch.
Source patches additionally permit [3, remainder] for a transition that
stores the previous exact current+timestamp as last_known, and [4, remainder]
for a transition restoring current from previous last_known.data.
No future prediction or sample loss is involved; every difference is exact.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import math


def _bad(message):
    raise ValueError(message)


def _json(x):
    """Reject non-JSON values rather than permit silent type conversions."""
    t = type(x)
    if t is dict:
        for key, value in x.items():
            if type(key) is not str:
                _bad("non-string JSON key")
            _json(value)
    elif t is list:
        for value in x:
            _json(value)
    elif t is float:
        if not math.isfinite(x):
            _bad("non-finite JSON number")
    elif t not in (int, bool, str, type(None)):
        _bad("non-JSON value")


def _same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, float):
        return repr(a) == repr(b)
    return a == b


def _size(x):
    return len(json.dumps(x, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def _patch(old, new):
    replacement = [0, new]
    if isinstance(old, dict) and isinstance(new, dict):
        changes = {k: _patch(old[k], v) if k in old else [0, v]
                   for k, v in new.items() if k not in old or not _same(old[k], v)}
        removes = [k for k in old if k not in new]
        candidate = [1, changes, removes]
    elif isinstance(old, list) and isinstance(new, list):
        prefix = 0
        for a, b in zip(old, new):
            if not _same(a, b):
                break
            prefix += 1
        candidate = [2, prefix, new[prefix:]]
    else:
        return replacement
    return candidate if _size(candidate) < _size(replacement) else replacement


def _apply(old, patch, exists=True):
    if (type(patch) is not list or not patch or type(patch[0]) is not int):
        _bad("invalid patch")
    op = patch[0]
    if op == 0 and len(patch) == 2:
        return patch[1]
    if op == 1 and len(patch) == 3 and exists and type(old) is dict:
        changes, removes = patch[1:]
        if type(changes) is not dict or type(removes) is not list:
            _bad("invalid object patch")
        if (any(type(k) is not str or k not in old or k in changes for k in removes)
                or len(set(removes)) != len(removes)):
            _bad("invalid object removals")
        new = old.copy()
        for k in removes:
            del new[k]
        for k, value in changes.items():
            new[k] = _apply(old.get(k), value, k in old)
        return new
    if op == 2 and len(patch) == 3 and exists and type(old) is list:
        n, tail = patch[1:]
        if type(n) is not int or not 0 <= n <= len(old) or type(tail) is not list:
            _bad("invalid list splice")
        return old[:n] + tail
    _bad("invalid patch operation")


def _source_patch(old, new, old_time):
    ordinary = _patch(old,new)
    last = new.get('last_known')
    if (old['status'] == 'observed' and new['status'] == 'unavailable' and
            type(last) is dict and set(last) == {'data','observed_at'} and
            _same(last['data'],old['current']) and last['observed_at'] == old_time):
        candidate = [3,{k:v for k,v in new.items() if k != 'last_known'}]
    elif (old['status'] == 'unavailable' and new['status'] == 'observed' and
            type(old.get('last_known')) is dict and 'data' in old['last_known'] and
            _same(new['current'],old['last_known']['data'])):
        candidate = [4,{k:v for k,v in new.items() if k != 'current'}]
    else:
        return ordinary
    return candidate if _size(candidate) < _size(ordinary) else ordinary


def _apply_source(old, patch, old_time):
    if type(patch) is list and patch and type(patch[0]) is int and patch[0] in (3,4):
        if len(patch) != 2 or type(patch[1]) is not dict:
            _bad("invalid source transition")
        state = patch[1].copy()
        if patch[0] == 3:
            if (old['status'] != 'observed' or state.get('status') != 'unavailable'
                    or 'last_known' in state):
                _bad("invalid last_known transition")
            state['last_known'] = {'data':old['current'],'observed_at':old_time}
        else:
            last = old.get('last_known')
            if (old['status'] != 'unavailable' or state.get('status') != 'observed'
                    or 'current' in state or type(last) is not dict or 'data' not in last):
                _bad("invalid current restore")
            state['current'] = last['data']
        return state
    return _apply(old,patch)


def _time(txt):
    """Canonical UTC producer spelling only, other strings stay literal."""
    if type(txt) is not str:
        _bad("timestamp must be a string")
    try:
        dt = datetime.fromisoformat(txt)
        if dt.utcoffset() == timedelta(0) and dt.isoformat() == txt:
            return dt
    except (ValueError, OverflowError):
        pass
    return None


def _micros(dt):
    return (dt.days * 86400 + dt.seconds) * 1000000 + dt.microseconds


def _diff(now, before, prediction=0):
    return _micros(now - before) - prediction


def _predict(value, base, prediction=0):
    if type(value) is str:
        return value, _time(value)
    if type(value) is not int or base is None:
        _bad("timestamp delta without valid base")
    try:
        now = base + timedelta(microseconds=value + prediction)
        return now.isoformat(), now
    except (ValueError, OverflowError):
        _bad("timestamp delta outside range")


def _enc_times(times, before, period):
    dts = [_time(t) for t in times]
    if not times:
        return [], None, 0
    first = times[0]
    if dts[0] is not None and before is not None:
        first = _diff(dts[0], before, period)
    vector = [first]
    for t, dt in zip(times[1:], dts[1:]):
        vector.append(_diff(dt, dts[0]) if dt is not None and dts[0] is not None else t)
    return vector, dts[0], _diff(dts[0], before) if dts[0] is not None and before is not None else 0


def _dec_times(vector, n, before, period):
    if type(vector) is not list or len(vector) != n:
        _bad("incorrect timestamp vector length")
    if not vector:
        return [], None, 0
    first, dt = _predict(vector[0], before, period)
    times = [first]
    for v in vector[1:]:
        times.append(_predict(v, dt)[0])
    return times, dt, _diff(dt, before) if dt is not None and before is not None else 0


def _state(x):
    if (type(x) is not dict or 'observed_at' in x or
            x.get('status') not in ('observed', 'unavailable') or 'current' not in x):
        _bad("invalid source state")
    return x


class Encoder:
    def __init__(self):
        self.keys = None
        self.states = self.scope = self.first = None
        self.period = 0
        self.times = []

    def push(self, frame):
        _json(frame)
        if type(frame) is not dict or set(frame) != {'scope', 'sources'}:
            _bad("invalid full frame")
        if type(frame['scope']) is not str or type(frame['sources']) is not dict:
            _bad("invalid scope or sources")
        sources = frame['sources']
        keys = list(sources) if self.keys is None else self.keys
        if set(keys) != sources.keys():
            _bad("alias set changed")
        states, times = [], []
        for key in keys:
            source = sources[key]
            if type(source) is not dict or 'observed_at' not in source:
                _bad("missing timestamp")
            times.append(source['observed_at'])
            states.append(_state({k:v for k,v in source.items() if k != 'observed_at'}))
        vector, first, period = _enc_times(times, self.first, self.period)
        scope = frame['scope']
        out = {'t': vector}
        if self.keys is None:
            out.update(k=keys, s=scope, d=states)
            states = deepcopy(states)
        else:
            changes = {}
            for i,(old,new) in enumerate(zip(self.states,states)):
                if _same(old,new):
                    # Reuse private detached snapshot unchanged across frames.
                    states[i] = old
                else:
                    changes[str(i)] = _source_patch(old,new,self.times[i])
                    states[i] = deepcopy(new)
            if changes:
                out['d'] = changes
            if scope != self.scope:
                out['s'] = scope
        self.keys, self.states, self.scope = list(keys), states, scope
        self.first, self.period = first, period
        self.times = times
        return deepcopy(out)


class Decoder:
    def __init__(self):
        self.keys = None
        self.states = self.scope = self.first = None
        self.period = 0
        self.times = []

    def push(self, record):
        _json(record)
        if type(record) is not dict or 't' not in record:
            _bad("invalid wire record")
        r = deepcopy(record)
        if self.keys is None:
            if set(r) != {'k','s','d','t'}:
                _bad("initial record required")
            keys, states, scope = r['k'], r['d'], r['s']
            if (type(keys) is not list or any(type(k) is not str for k in keys)
                    or len(set(keys)) != len(keys) or type(states) is not list
                    or len(states) != len(keys)):
                _bad("invalid initial source vectors")
        else:
            if set(r) - {'s','d','t'}:
                _bad("unexpected wire fields")
            keys, states, scope = self.keys, self.states.copy(), r.get('s',self.scope)
            changes = r.get('d', {})
            if type(changes) is not dict:
                _bad("invalid source patches")
            for index, patch in changes.items():
                if (not index.isascii() or not index.isdigit() or len(index) > len(str(len(keys)))
                        or str(int(index)) != index or int(index) >= len(keys)):
                    _bad("invalid source position")
                i = int(index)
                states[i] = _apply_source(states[i],patch,self.times[i])
        if type(scope) is not str:
            _bad("invalid scope")
        for state in states:
            _state(state)
        times, first, period = _dec_times(r['t'],len(keys),self.first,self.period)
        frame = {'scope':scope,'sources':{k:dict(s,observed_at=t) for k,s,t in zip(keys,states,times)}}
        out = deepcopy(frame)
        self.keys, self.states, self.scope = keys, states, scope
        self.first, self.period = first, period
        self.times = times
        return out
