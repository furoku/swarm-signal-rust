"""Fixed synthetic owned process: repeatable work, bounded ASCII, no network."""
import hashlib, pathlib, signal, sys, time
def payload(lane):
    data=lane.encode("ascii")
    for _ in range(128):data=hashlib.sha256(data).digest()
    return data.hex()+"\n", data[:16].hex()+"\n"
def main():
    lane,mode,ready=sys.argv[1:]
    if mode=="kill":signal.signal(signal.SIGTERM,signal.SIG_IGN)
    out,err=payload(lane)
    sys.stdout.write(out);sys.stdout.flush()
    sys.stderr.write(err);sys.stderr.flush()
    if mode=="finished":return 0
    if mode=="failed":return 7
    pathlib.Path(ready).touch()
    time.sleep(20)
    return 8
if __name__=="__main__":raise SystemExit(main())
