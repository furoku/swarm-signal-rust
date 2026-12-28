"""Read local full JSONL observation stream and emit exact warning lifecycle history."""
import argparse
import json
import sys
from warning_audit import audit

def frames(stream):
    for line in stream:
        yield json.loads(line)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",default=None,help="Known source alias only; omit for complete audit.")
    args=p.parse_args(argv)
    try:
        report=audit(frames(sys.stdin),source=args.source)
        print(json.dumps(report,ensure_ascii=False,separators=(",",":"),allow_nan=False))
    except (ValueError,TypeError,KeyError) as e:
        print(f"Invalid observation stream: {e}",file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
