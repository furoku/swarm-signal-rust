"""Optional JSONL lossless filter. One process/session; full observer unchanged."""
import argparse
import json
import sys
from delta_codec import Encoder, Decoder

def transform(source, destination, codec):
    count = 0
    for number, line in enumerate(source, 1):
        try:
            record = json.loads(line)
            result = codec.push(record)
            if not isinstance(result, dict):
                raise ValueError("stream record is not an object")
            out = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError) as exc:
            raise ValueError(f"invalid stream record at line {number}: {exc}") from exc
        destination.write(out + "\n")
        destination.flush()
        count += 1
    return count

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["encode", "decode"])
    args = parser.parse_args(argv)
    try:
        transform(sys.stdin, sys.stdout, Encoder() if args.mode == "encode" else Decoder())
    except (ValueError, BrokenPipeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
