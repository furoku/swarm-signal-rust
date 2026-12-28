#!/bin/sh
# Build local only. No toolchain download/installation, no network, no global path.
set -eu
cd "$(dirname "$0")"
RUSTC=${RUSTC:-rustc}
[ "$(uname -s)" = Linux ] && [ "$(uname -m)" = x86_64 ] || { echo "Only tested Linux x86_64 build supported"; exit 2; }
command -v "$RUSTC" >/dev/null || { echo "Rust compiler not available; retain Python path."; exit 2; }
mkdir -p build
"$RUSTC" --edition=2021 -C opt-level=3 -C overflow-checks=yes -C strip=symbols -o build/route src/route.rs
"$RUSTC" --edition=2021 --crate-type=cdylib -C opt-level=3 -C overflow-checks=yes -C strip=symbols -A dead_code -o build/libroute.so src/route_ffi.rs
"$RUSTC" --edition=2021 --test -C opt-level=3 -C overflow-checks=yes -o build/have-cache-tests src/have_cache.rs
"$RUSTC" --version > build/compiler-version.txt
python - <<'PY'
from pathlib import Path
import hashlib,json
p=Path('build')
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
m={'abi_version':1,'target':'x86_64-unknown-linux-gnu','compiler':(p/'compiler-version.txt').read_text().strip(),'library_sha256':sha(p/'libroute.so'),'binary_sha256':sha(p/'route'),'source_sha256':{x.name:sha(x) for x in Path('src').glob('*.rs')}}
(p/'manifest.json').write_text(json.dumps(m,sort_keys=True,indent=2)+'\n')
print(json.dumps(m,indent=2))
PY
./build/have-cache-tests
printf 'P 0 1 1\nP 1 1 1\nO 0 0 1 1 0\nQ 1 1\n' | ./build/route
