"""Local pinned Rust C ABI; trusted Python compatibility adapter and benchmarks."""
import ctypes as C
import hashlib,json,sys,platform
from pathlib import Path
HERE=Path(__file__).resolve().parent
BUILD=HERE.parents[2]/'tools'/'native-route'/'build'
class Query(C.Structure):
    _fields_=[('status',C.c_int32),('count',C.c_uint32),
              ('pending_warning',C.c_uint64),('pending_relevant',C.c_uint64),('selected',C.c_uint64*50)]
def load():
    if sys.platform!='linux' or platform.machine() not in ('x86_64','amd64') or C.sizeof(C.c_void_p)!=8:raise ValueError('unsupported native target')
    build=BUILD;p=build/'libroute.so'
    manifest=json.loads((build/'manifest.json').read_text())
    if manifest.get('abi_version')!=1 or manifest.get('target')!='x86_64-unknown-linux-gnu':raise ValueError('invalid build manifest')
    if hashlib.sha256(p.read_bytes()).hexdigest()!=manifest.get('library_sha256'):raise ValueError('library digest mismatch')
    lib=C.CDLL(str(p))
    for name,n,result in [('abi_version',0,C.c_uint32),('new',0,C.c_uint64),('drop',1,C.c_int32),('profile',4,C.c_int32),('offer',6,C.c_int32),('receipt',3,C.c_int32),('stop',1,C.c_int32),('query',3,Query)]:
        f=getattr(lib,'ss_'+name);f.argtypes=[C.c_uint64]*n;f.restype=result
    if lib.ss_abi_version()!=1:raise ValueError('ABI mismatch')
    return lib
LIB=load()
def number(x):
    if type(x)!=int or not 0<=x<2**64:raise ValueError('numeric ABI input')
    return x
class Adapter:
    def __init__(self):
        self.h=LIB.ss_new()
        if not self.h:raise ValueError('session capacity')
    def _op(self,name,*args):
        if not self.h:raise ValueError('closed')
        code=getattr(LIB,'ss_'+name)(self.h,*map(number,args))
        if code not in (0,1):raise ValueError(f'Rust rank projection rejected {name}')
        return code
    def profile(self,*a):return self._op('profile',*a)
    def offer(self,*a):return self._op('offer',*a)
    def receive(self,*a):return self._op('receipt',*a)
    def stop(self):return self._op('stop')
    def query(self,w,k):
        if not self.h:raise ValueError('closed')
        q=LIB.ss_query(self.h,number(w),number(k))
        if q.status or q.count>50 or q.count>k:raise ValueError('invalid Rust rank output')
        return list(q.selected[:q.count]),q.pending_warning,q.pending_relevant
    def close(self):
        if self.h:
            code=LIB.ss_drop(self.h);self.h=0
            if code:raise ValueError('drop')
    def __enter__(self):return self
    def __exit__(self,*_):self.close()
