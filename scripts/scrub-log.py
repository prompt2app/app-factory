#!/usr/bin/env python3
"""Shrinks a Claude Code stream-json log so it cannot carry image data.

Usage: scrub-log.py <in> [<out>]   (writes to stdout when <out> is omitted)

Every JSON string longer than 1000 characters (base64 image blocks, huge tool results) is replaced by a
short marker; non-JSON lines are cut at 4000 characters. Reference images are private, and the agent log
is attached to the public repository's run.
"""
import json
import sys

LIMIT = 1000


def shrink(value):
    if isinstance(value, str):
        return value if len(value) <= LIMIT else f"<omitted {len(value)} chars>"
    if isinstance(value, list):
        return [shrink(v) for v in value]
    if isinstance(value, dict):
        return {k: shrink(v) for k, v in value.items()}
    return value


def main():
    src = sys.argv[1]
    out = open(sys.argv[2], "w", encoding="utf-8") if len(sys.argv) > 2 else sys.stdout
    with open(src, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            try:
                out.write(json.dumps(shrink(json.loads(line)), ensure_ascii=False) + "\n")
            except ValueError:
                out.write(line[:4000] + "\n")
    if out is not sys.stdout:
        out.close()


if __name__ == "__main__":
    main()
