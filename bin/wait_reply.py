#!/usr/bin/env python3
"""Wait for a complete receipt and print it, without consuming the file."""
import argparse
import math
import sys
import time

sys.dont_write_bytecode = True
from bridge_store import receipt_name, receipt_path


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=receipt_name)
    parser.add_argument("--task", required=True, type=receipt_name)
    parser.add_argument("--timeout", type=float, default=3600, help="seconds (default 3600)")
    parser.add_argument("--peek", action="store_true", help="check once")
    args = parser.parse_args(argv)
    if not math.isfinite(args.timeout) or args.timeout < 0:
        parser.error("timeout must be a finite nonnegative number")
    deadline = time.monotonic() + args.timeout
    while True:
        path = receipt_path(args.target, args.task)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            remaining = deadline - time.monotonic()
            if args.peek or remaining <= 0:
                print("未收到回执，可稍后用 --peek 再查", file=sys.stderr)
                return 2
            time.sleep(min(5, remaining))
        else:
            sys.stdout.buffer.write(data)
            return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError) as error:
        sys.exit(f"bridge: {error}")
