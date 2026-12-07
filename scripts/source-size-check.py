#!/usr/bin/env python3
"""Warns (never fails) when an app folder about to become the source zip is suspiciously big.

Usage: source-size-check.py <app dir>. Counts what the zip would hold (skips node_modules, target, .DS_Store, like
the zip -x list) and, over SOURCE_WARN_FILES files or SOURCE_WARN_MB megabytes, prints a ::warning:: line plus the
10 folders holding the most files, so stray build output (2026-12-07 dashlink: 8669 CMake/cargo cache files in
src-tauri/projection-engine/build) is easy to spot. Always exits 0.
"""
import os
import sys
from collections import Counter

MAX_FILES = int(os.environ.get("SOURCE_WARN_FILES") or 5000)
MAX_MB = int(os.environ.get("SOURCE_WARN_MB") or 200)
SKIP_DIRS = {"node_modules", "target"}
DEPTH = 5  # folders deeper than this are counted into their ancestor at this depth


def main():
    if len(sys.argv) < 2 or not os.path.isdir(sys.argv[1]):
        return
    root = sys.argv[1]
    files = size = 0
    per_dir = Counter()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        rel = os.path.relpath(dirpath, root).replace(os.sep, "/")
        parts = [] if rel == "." else rel.split("/")
        for n in filenames:
            if n == ".DS_Store":
                continue
            files += 1
            try:
                size += os.lstat(os.path.join(dirpath, n)).st_size
            except OSError:
                pass
            for i in range(1, min(len(parts), DEPTH) + 1):
                per_dir["/".join(parts[:i])] += 1
    mb = size / 1024 / 1024
    if files <= MAX_FILES and mb <= MAX_MB:
        print(f"source zip: {files} files, {mb:.1f} MB")
        return
    print(f"::warning::source zip is large: {files} files, {mb:.1f} MB (warn over {MAX_FILES} files or {MAX_MB} MB)"
          " - build output or caches left in the app folder?")
    print("folders with the most files:")
    for d, n in per_dir.most_common(10):
        print(f"  {n:>7}  {d}/")


if __name__ == "__main__":
    try:
        main()
    except Exception as err:  # a size check must never break packaging
        print(f"source size check failed: {err!r}")
    sys.exit(0)
