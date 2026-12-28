"""Loopback-only NDJSON transport using one authenticated operation/connection.
A fixed-size pool reserves an admission slot before submitting work. Per-connection
challenge prevents replay; response MAC binds request actor/challenge. This is
local authenticated communication, not TLS/confidentiality or host identity.
"""
import socket
import os
import threading
import secrets
import hmac
import json
import math
import time
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from auth_gate import _canonical,_manifest_roles,_key,_effective_key,_hex,_ZERO,envelope_digest
from journal_gate import Journal

_MAX=1024*1024
_WORKERS=8
_TIMEOUT=2.0

def _need(ok):
    if not ok:raise ValueError('Invalid transport frame or request.')

def _exact(v,keys):
    return type(v) is dict and set(v)==keys and all(type(k) is str for k in v)

def _pairs(pairs):
    obj={}
    for k,v in pairs:
        _need(k not in obj)
        obj[k]=v
    return obj

def _constant(_):
    raise ValueError('Invalid JSON constant.')

def _recv(sock,timeout):
    # Absolute deadline, not just inactivity: slow trickles cannot reserve slots.
    deadline=time.monotonic()+timeout
    data=bytearray()
    while True:
        remain=deadline-time.monotonic()
        _need(remain>0 and len(data)<=_MAX)
        sock.settimeout(remain)
        chunk=sock.recv(min(65536,_MAX+1-len(data)))
        _need(bool(chunk))
        data.extend(chunk)
        pos=data.find(b'\n',max(0,len(data)-len(chunk)))
        if pos>=0:
            _need(pos==len(data)-1 and len(data)<=_MAX)
            break
    sock.settimeout(timeout)
    obj=json.loads(data.decode('utf-8'),object_pairs_hook=_pairs,parse_constant=_constant)
    _canonical(obj)  # finite bounded JSON; rejects overflow and invalid UTF8
    _need(type(obj) is dict)
    return obj

def _frame(obj):
    data=_canonical(obj)+b'\n'
    _need(len(data)<=_MAX)
    return data

def _mac(key,mh,actor,challenge,kind,body):
    return hmac.new(key,_canonical(dict(domain='swarm-signal/transport/'+kind+'/v1',
                                      manifest_sha256=mh,actor=actor,challenge=challenge,
                                      **{kind:body})),sha256).hexdigest()

def _reject():
    return {'status':'REJECTED'}

def _request_shape(r):
    _need(type(r) is dict)
    if r.get('op')=='append':
        _need(_exact(r,{'op','envelope'}) and type(r['envelope']) is dict)
    elif r.get('op')=='events':
        _need(_exact(r,{'op','cursor','limit'}) and type(r['cursor']) is int and r['cursor']>=0
              and type(r['limit']) is int and 1<=r['limit']<=100)
    elif r.get('op')=='feed':
        _need(_exact(r,{'op','cursor','limit'}) and (r['cursor'] is None or type(r['cursor']) is str and len(r['cursor'])<=135)
              and type(r['limit']) is int and 1<=r['limit']<=100)
    else:raise ValueError('Unknown operation.')

def _feed_scope(mh,actor):
    return sha256(_canonical({'domain':'swarm-signal/recipient-feed/v1','manifest_sha256':mh,'actor':actor})).hexdigest()

def _feed_offset(mh,actor,cursor):
    if cursor is None:return 0,_ZERO
    scope=_feed_scope(mh,actor);prefix=scope+':'
    _need(type(cursor) is str and cursor.startswith(prefix))
    rest=cursor[len(prefix):].split(':')
    _need(len(rest)==2)
    off,anchor=rest
    _need(off.isascii() and off.isdigit() and len(off)<=5 and str(int(off))==off and int(off)<=10000 and _hex(anchor))
    _need(int(off)!=0 or anchor==_ZERO)
    return int(off),anchor

def _feed_cursor(mh,actor,offset,anchor):
    return _feed_scope(mh,actor)+':'+str(offset)+':'+anchor

def _advance_feed_anchor(anchor,events):
    state=bytes.fromhex(anchor)
    for env in events:state=sha256(state+bytes.fromhex(envelope_digest(env))).digest()
    return state.hex()


class Server:
    def __init__(self,path,manifest,keys):
        roles=_manifest_roles(manifest)
        _need(type(keys) is dict and set(keys)==set(roles) and all(_key(k) for k in keys.values())
              and len({_effective_key(k) for k in keys.values()})==len(keys))
        self.path=path
        self.manifest=json.loads(_canonical(manifest))
        self.keys=dict(keys);self.mh=sha256(_canonical(self.manifest)).hexdigest()
        j=Journal(path,self.manifest,self.keys)
        self._db_path=j._path;self._db_identity=j._identity;j.close()
        self._stopping=threading.Event()
        self._active=set();self._lock=threading.Lock()
        self._slots=threading.BoundedSemaphore(_WORKERS)
        self._pool=None;self._socket=None;self._thread=None;self._address=None
        # Pool threads use their own persistent readers; a 2 MiB per-reader cap
        # bounds total retained bodies at 16 MiB. Cross-thread close only after
        # pool shutdown, never concurrent use of an individual SQLite handle.
        self._reader_local=threading.local();self._readers=[]

    def start(self):
        if self._thread is not None:return self._address
        _need(not self._stopping.is_set())
        sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        try:
            sock.bind(('127.0.0.1',0));sock.listen(_WORKERS);sock.settimeout(.1)
            self._socket=sock;self._address=sock.getsockname()
            self._pool=ThreadPoolExecutor(max_workers=_WORKERS,thread_name_prefix='swarm-transport')
            self._thread=threading.Thread(target=self._accept,name='swarm-listen',daemon=True)
            self._thread.start()
            return self._address
        except Exception:
            sock.close();raise

    def _accept(self):
        while not self._stopping.is_set():
            try:sock,_=self._socket.accept()
            except socket.timeout:continue
            except OSError:return
            if not self._slots.acquire(blocking=False):
                sock.close();continue
            with self._lock:self._active.add(sock)
            try:
                sock.settimeout(_TIMEOUT)
                self._pool.submit(self._handle,sock)
            except Exception:
                self._release(sock)

    def _release(self,sock):
        try:sock.close()
        finally:
            with self._lock:self._active.discard(sock)
            self._slots.release()

    def _signed(self,actor,ch,response):
        return dict(response=response,mac=_mac(self.keys[actor],self.mh,actor,ch,'response',response))

    def _select_page(self,actor,ch,events,cursor,limit):
        """Largest fitting ordered prefix. Full-page fast path, then binary search.

        Canonical signed response byte size is strictly increasing with prefix
        length: append an encoded event, comma and possibly cursor digits.
        MAC is always 64 lowercase hex chars. The exact signed frame is also
        checked by the sender. A canonical-size bound failure is non-fitting.
        """
        return self._select_candidates(actor,ch,events[cursor:cursor+limit],cursor)

    def _select_candidates(self,actor,ch,candidates,cursor,scoped=False,anchor=None):
        anchors=None
        if scoped:
            anchors=[anchor]
            for env in candidates:anchors.append(_advance_feed_anchor(anchors[-1],[env]))
        def fit(n):
            response={'status':'OK','events':candidates[:n],'cursor':(_feed_cursor(self.mh,actor,cursor+n,anchors[n]) if scoped else cursor+n)}
            try:
                if len(_canonical(self._signed(actor,ch,response)))+1<=_MAX:
                    return response
            except ValueError:
                pass
            return None
        full=fit(len(candidates))
        if full is not None:return full
        # The empty page itself failed or the first entry may be too large.
        lo,hi=1,len(candidates)-1;best=None
        while lo<=hi:
            middle=(lo+hi)//2
            trial=fit(middle)
            if trial is None:hi=middle-1
            else:best=trial;lo=middle+1
        return best if best is not None else _reject()

    def _reader(self):
        j=getattr(self._reader_local,'journal',None)
        if j is None:
            j=Journal(self._db_path or self.path,self.manifest,self.keys,_cross_thread=True,_cache_limit=2*1024*1024)
            self._reader_local.journal=j
            with self._lock:self._readers.append(j)
        return j

    def _operate(self,actor,ch,request):
        _request_shape(request)
        if self._db_path is not None:
            st=os.stat(self._db_path);_need((st.st_dev,st.st_ino)==self._db_identity)
        if request['op']=='append':
            j=Journal(self._db_path or self.path,self.manifest,self.keys)
            try:
                envelope=request['envelope']
                _need(type(envelope.get('event')) is dict and envelope['event'].get('actor')==actor)
                return j.append(envelope)
            finally:j.close()
        cursor=request['cursor'];limit=request['limit']
        if request['op']=='feed':
            offset,anchor=_feed_offset(self.mh,actor,cursor)
            total,candidates=self._reader().feed(actor,offset,limit,anchor)
            _need(offset<=total)
            return self._select_candidates(actor,ch,candidates,offset,True,anchor)
        total,candidates=self._reader().page(cursor,limit)
        _need(cursor<=total)
        return self._select_candidates(actor,ch,candidates,cursor)

    def _handle(self,sock):
        try:
            ch=secrets.token_hex(32)
            sock.sendall(_frame({'challenge':ch}))
            req=_recv(sock,_TIMEOUT)
            _need(_exact(req,{'actor','challenge','request','mac'}))
            actor=req['actor']
            _need(type(actor) is str and actor in self.keys and req['challenge']==ch and _hex(req['mac']))
            expected=_mac(self.keys[actor],self.mh,actor,ch,'request',req['request'])
            _need(hmac.compare_digest(req['mac'],expected))
            try:response=self._operate(actor,ch,req['request'])
            except Exception:response=_reject()
            sock.sendall(_frame(self._signed(actor,ch,response)))
        except Exception:pass
        finally:self._release(sock)

    def stop(self):
        self._stopping.set()
        if self._socket is not None:self._socket.close()
        if self._thread is not None:self._thread.join(timeout=.5)
        with self._lock:
            for sock in list(self._active):
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass
        if self._pool is not None:self._pool.shutdown(wait=True)
        with self._lock:
            for reader in self._readers:reader.close()
            self._readers.clear()


class Client:
    def __init__(self,address,manifest,actor,key,timeout=2.0):
        self.address=address;self.actor=actor;self.key=key;self.timeout=timeout
        self.mh=None
        try:
            roles=_manifest_roles(manifest)
            _need(type(address) in (tuple,list) and len(address)==2 and address[0]=='127.0.0.1'
                  and type(address[1]) is int and 1<=address[1]<=65535 and type(actor) is str
                  and actor in roles and _key(key) and type(timeout) in (int,float)
                  and math.isfinite(timeout) and 0<timeout<=60)
            self.address=tuple(address)
            self.mh=sha256(_canonical(manifest)).hexdigest()
        except Exception:pass

    def _call(self,request):
        try:
            _need(self.mh is not None)
            _need(type(self.timeout) in (int,float) and math.isfinite(self.timeout) and 0<self.timeout<=60)
            deadline=time.monotonic()+self.timeout
            def remaining():
                budget=deadline-time.monotonic()
                _need(budget>0)
                return budget
            address=self.address
            _need(type(address) is tuple and len(address)==2 and type(address[0]) is str
                  and address[0]=='127.0.0.1' and type(address[1]) is int and 1<=address[1]<=65535)
            _request_shape(request)
            with socket.create_connection(address,timeout=remaining()) as sock:
                challenge=_recv(sock,remaining())
                _need(_exact(challenge,{'challenge'}) and _hex(challenge['challenge']))
                ch=challenge['challenge']
                req=dict(actor=self.actor,challenge=ch,request=request,
                         mac=_mac(self.key,self.mh,self.actor,ch,'request',request))
                frame=_frame(req)
                sock.settimeout(remaining())
                sock.sendall(frame)
                result=_recv(sock,remaining())
                _need(_exact(result,{'response','mac'}) and type(result['response']) is dict and _hex(result['mac']))
                response=result['response']
                expected=_mac(self.key,self.mh,self.actor,ch,'response',response)
                _need(hmac.compare_digest(expected,result['mac']))
                if response.get('status')=='REJECTED':return _reject()
                if request['op']=='append':
                    _need(_exact(response,{'status'}) and response['status'] in ('ACCEPTED','DUPLICATE','GAP'))
                else:
                    _need(_exact(response,{'status','events','cursor'}) and response['status']=='OK'
                          and type(response['events']) is list and len(response['events'])<=request['limit'])
                    if request['op']=='feed':
                        offset,anchor=_feed_offset(self.mh,self.actor,request['cursor'])
                        end=_advance_feed_anchor(anchor,response['events'])
                        _need(response['cursor']==_feed_cursor(self.mh,self.actor,offset+len(response['events']),end))
                    else:
                        _need(type(response['cursor']) is int and response['cursor']==request['cursor']+len(response['events']))
                remaining()
                return response
        except Exception:return _reject()

    def append(self,envelope):
        return self._call({'op':'append','envelope':envelope})

    def events(self,cursor=0,limit=100):
        return self._call({'op':'events','cursor':cursor,'limit':limit})

    def feed(self,cursor=None,limit=100):
        return self._call({'op':'feed','cursor':cursor,'limit':limit})
