#!/usr/bin/env python3
"""Prints the callback body of a failed 打包 platform build, with the compiler's errors in it.

Usage:  build-error.py <platform> <build-log>
Prints: {"status":"building","platform":<p>,"platform_status":"failed","build_error":"<excerpt>"}

The Worker keeps build_error with the job and hands it to the AI with the user's next 修改 (it cannot see the
build otherwise: 2026-12-07 a user asked "why does packing fail" and the AI found nothing). The excerpt is the
error lines with a little context (Rust, TypeScript / Vite, Gradle, NSIS, generic), at most ~6000 characters;
when nothing looks like an error, the end of the log.
"""
import json
import re
import sys

MAX = 6000
ANSI = re.compile(r"(\x1b|\^\[)\[[0-9;]*[A-Za-z]")  # real escapes, and "^[[" as GitHub's log download writes them
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+Z ")
START = re.compile(
    r"^(error(\[E\d+\])?:|error TS\d+|\S+\.(ts|tsx|vue|js|rs):\d+:\d+.*error|ERROR|Error:|FAILURE:|\* What went wrong:|"
    r"e: |Error [A-Z]|failed to bundle|failed to build|Command failed|npm ERR!|ERR_PNPM)"
)
NOISE = re.compile(r"^\s*(Compiling|Checking|Downloaded|Downloading|Updating|Locking|Adding|Fresh|Running) ")
# Lines that only repeat that something failed: kept out of the excerpt unless nothing better is found.
GENERIC = re.compile(r"^(error: could not compile|failed to build app|\s*Error failed to build app| ELIFECYCLE|For more information about this error)")


def excerpt(lines):
    picked, seen, i = [], set(), 0
    while i < len(lines):
        line = lines[i]
        if START.search(line) and not GENERIC.search(line):
            block = [line]
            j = i + 1
            while j < len(lines) and len(block) < 18 and not START.search(lines[j]):
                if lines[j].strip() and not NOISE.search(lines[j]):
                    block.append(lines[j])
                j += 1
            key = "\n".join(block)
            if key not in seen:
                seen.add(key)
                picked.append(key)
            i = j
            continue
        i += 1
    text = "\n\n".join(picked).strip()
    if not text:
        text = "\n".join(l for l in lines[-60:] if l.strip() and not NOISE.search(l)).strip()
    if len(text) > MAX:
        text = text[:MAX] + "\n...(truncated)"
    return text


def main():
    if len(sys.argv) != 3:
        print("usage: build-error.py <platform> <build-log>", file=sys.stderr)
        return 2
    platform, path = sys.argv[1], sys.argv[2]
    try:
        raw = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        raw = ""
    lines = [STAMP.sub("", ANSI.sub("", l)).rstrip() for l in raw.splitlines()]
    body = {"status": "building", "platform": platform, "platform_status": "failed"}
    err = excerpt(lines)
    if err:
        body["build_error"] = err
    print(json.dumps(body, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
