# Invoked by the Rust wrapper with isolated interpreter and sanitized environment.
# This is a local diagnosis; no native library is loaded by this bridge.
import hashlib,json,pathlib,platform,re,sys,sqlite3,ssl,tempfile,subprocess
root=pathlib.Path(sys.argv[1]); manifest=sys.argv[2]; mode=sys.argv[3]; native_manifest=sys.argv[4]
if sys.version_info < (3,10):sys.exit(10)

def sha(data):return hashlib.sha256(data).hexdigest()
def parse_manifest(text,allowed_names=None):
    out={}
    for line in text.splitlines():
        m=re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9._/-]+)',line)
        if m is None:raise ValueError('invalid manifest')
        d,n=m.groups()
        if n.startswith('/') or any(p in ('','.','..') for p in n.split('/')) or n in out:raise ValueError('invalid name')
        if allowed_names is not None and n not in allowed_names:raise ValueError('unexpected source')
        out[n]=d
    if not out or allowed_names is not None and set(out)!=set(allowed_names):raise ValueError('incomplete manifest')
    return out
def read_file(parent,name,limit):
    # No symlink at any path segment; exact hash checked by caller.
    p=parent
    if p.is_symlink() or not p.is_dir():raise ValueError('missing directory')
    parts=name.split('/')
    for part in parts[:-1]:
        p=p/part
        if p.is_symlink() or not p.is_dir():raise ValueError('missing directory')
    p=p/parts[-1]
    if p.is_symlink() or not p.is_file() or p.stat().st_size>limit:raise ValueError('invalid bounded file')
    data=p.read_bytes()
    if len(data)>limit:raise ValueError('file exceeded bound')
    return data

def native_status(original):
    if sys.platform!='linux' or platform.machine() not in ('x86_64','amd64'):return 'unsupported_platform'
    try:
        if original.name!='scripts' or original.parent.name!='swarm-signal' or original.parent.parent.name!='skills':return 'source_missing_or_mismatch'
        base=original.parents[2];native=base/'tools'/'native-route'
        if (base/'tools').is_symlink() or native.is_symlink() or not native.is_dir():return 'source_missing_or_mismatch'
        expected=parse_manifest(native_manifest,{'build.sh','src/have_cache.rs','src/route.rs','src/route_ffi.rs'})
        if any(sha(read_file(native,name,2*1024*1024))!=digest for name,digest in expected.items()):return 'source_missing_or_mismatch'
    except Exception:return 'source_missing_or_mismatch'
    try:
        if not (native/'build').exists():return 'not_built'
        if (native/'build').is_symlink():return 'manifest_or_artifact_mismatch'
        raw=read_file(native,'build/manifest.json',64*1024)
        def pairs(xs):
            d={}
            for k,v in xs:
                if k in d:raise ValueError('duplicate key')
                d[k]=v
            return d
        m=json.loads(raw,object_pairs_hook=pairs)
        if type(m) is not dict or type(m.get('abi_version')) is not int or m['abi_version']!=1 or m.get('target')!='x86_64-unknown-linux-gnu':return 'manifest_or_artifact_mismatch'
        if m.get('source_sha256')!={pathlib.Path(k).name:v for k,v in expected.items() if k.endswith('.rs')}:return 'manifest_or_artifact_mismatch'
        for key,name in [('library_sha256','build/libroute.so'),('binary_sha256','build/route')]:
            if type(m.get(key)) is not str or re.fullmatch('[0-9a-f]{64}',m[key]) is None:return 'manifest_or_artifact_mismatch'
            if sha(read_file(native,name,32*1024*1024))!=m[key]:return 'manifest_or_artifact_mismatch'
        return 'local_hashes_match_unloaded'
    except Exception:return 'manifest_or_artifact_mismatch'

try:
    expected=parse_manifest(manifest)
    if any('/' in n or not n.endswith('.py') for n in expected):sys.exit(11)
    actual={p.name for p in root.iterdir() if p.suffix=='.py'}
    if actual!=expected.keys():sys.exit(11)
    payloads={};total=0
    for name,d in expected.items():
        payload=read_file(root,name,2*1024*1024);total+=len(payload)
        if total>32*1024*1024 or sha(payload)!=d:sys.exit(11)
        payloads[name]=payload
except Exception:sys.exit(11)
if mode=='check':
    print(f'{native_status(root)} {sha(manifest.encode())} {len(expected)}');sys.exit(0)
try:
    snapshot=tempfile.TemporaryDirectory(prefix='swarm-preflight-')
    for name,payload in payloads.items():(pathlib.Path(snapshot.name)/name).write_bytes(payload)
    root=pathlib.Path(snapshot.name)
except Exception:sys.exit(14)
sys.path.insert(0,str(root))
if mode=='selftest':
    tests=['test_auth_gate','test_certificate_gate','test_ready_probe_v093','test_route_ledger_v092','test_receipt_ledger','test_transport_gate','test_recipient_feed']
    try:
        # Exact verified snapshot; environment sanitized by Rust. Native opt-in
        # is not forwarded, and this test does not claim a native runtime pass.
        proc=subprocess.run([sys.executable,'-B','-m','unittest',*tests],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=75)
        if proc.returncode:sys.exit(12)
        match=re.search(rb'Ran (\d+) tests? in ',proc.stderr)
        if match is None:sys.exit(12)
        print(int(match.group(1)))
    except Exception:sys.exit(12)
elif mode=='route':
    try:
        from ready_probe import ReadyProbe
        path=pathlib.Path(sys.argv[5]); before=path.stat()
        with ReadyProbe(path) as p:
            for _ in range(3):
                v=p._source._db.execute("PRAGMA data_version").fetchone()[0]
                state=p.probe(sys.argv[6]); report=p._source.report()
                if v==p._source._db.execute("PRAGMA data_version").fetchone()[0]:break
            else:sys.exit(13)
        after=path.stat()
        if (before.st_dev,before.st_ino)!=(after.st_dev,after.st_ino):sys.exit(13)
        print(f"{state['cursor']} {int(state['ready'])} {int(state['warning'])} {report['unreceived']} {report['receipts']}")
    except Exception:sys.exit(13)
else:sys.exit(11)

