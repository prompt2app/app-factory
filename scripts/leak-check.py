#!/usr/bin/env python3
"""Removes from a workspace every file that would publish a private rules pack (scripts/fetch-pack.py).

Usage:  scripts/leak-check.py <work-dir> <pack-dir>

The workspace becomes a public source zip and release, so before packaging it this deletes:
  - any file containing the pack's canary (<pack-dir>/canary.txt), text or binary
  - any file byte-identical to a pack file
  - any text file holding 3 or more distinct lines (40+ characters, whitespace-trimmed) copied verbatim, or
    reversed, from a pack file
  - any text file holding an encoded blob (a run of 4096+ base64 / hex characters, or 64+ lines in a row that are
    nothing but 60+ of them): an encoded copy would hold
    neither the canary nor whole lines
  - any symlink that points outside the workspace (zip would store its target's content)
Only file names are printed, never content. Always exits 0 unless the arguments are wrong.
Run it on a copy checked by scripts/pack-guard.py (the AI could otherwise edit canary.txt or the pack). Binary files
are not decoded here: the workflow's Package step keeps only checked pictures and clips (scripts/video-clean.py).
"""
import hashlib
import os
import re
import sys
from pathlib import Path

MIN_LINE = 40
MAX_COPIED = 3
TEXT_LIMIT = 8 * 1024 * 1024  # larger files (videos, images) are only scanned for the canary
CHUNK = 1024 * 1024
SKIP_PACK = {"settings.json", "canary.txt"}
BLOB = re.compile(rb"[A-Za-z0-9+/=_-]{4096,}")
BLOB_LINE = re.compile(r"^[A-Za-z0-9+/=_-]{60,}$")
BLOB_LINES = 64  # this many such lines in a row: wrapped base64


def pack_material(pack):
    lines, digests = set(), set()
    for f in sorted(pack.iterdir()):
        if not f.is_file() or f.name in SKIP_PACK:
            continue
        data = f.read_bytes()
        digests.add(hashlib.sha256(data).hexdigest())
        for line in data.decode("utf-8", "replace").splitlines():
            s = line.strip()
            if len(s) >= MIN_LINE:
                lines.add(s)
                lines.add(s[::-1])
    return lines, digests


def contains(path, needle):
    """Streams the file looking for needle (bytes), with an overlap so a match across chunks is found."""
    keep = len(needle) - 1
    tail = b""
    with open(path, "rb") as f:
        while True:
            buf = f.read(CHUNK)
            if not buf:
                return False
            if needle in tail + buf:
                return True
            tail = (tail + buf)[-keep:] if keep > 0 else b""


def looks_text(head):
    return b"\x00" not in head


def check_file(path, canary, lines, digests):
    """Returns the reason to delete the file, or None."""
    if canary and contains(path, canary):
        return "canary"
    size = path.stat().st_size
    if size > TEXT_LIMIT:
        return None
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() in digests:
        return "copy of a rules file"
    if not looks_text(data[:8192]):
        return None
    if BLOB.search(data):
        return "encoded blob"
    copied, run = set(), 0
    for line in data.decode("utf-8", "replace").splitlines():
        s = line.strip()
        run = run + 1 if BLOB_LINE.match(s) else 0
        if run >= BLOB_LINES:
            return "encoded blob"
        if len(s) >= MIN_LINE and s in lines:
            copied.add(s)
            if len(copied) >= MAX_COPIED:
                return "copied rules"
    return None


def main():
    if len(sys.argv) != 3:
        print("usage: leak-check.py <work-dir> <pack-dir>", file=sys.stderr)
        return 2
    work, pack = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    if not work.is_dir():
        print(f"leak check: no workspace {work}", file=sys.stderr)
        return 2
    if not pack.is_dir():
        print(f"leak check: no pack {pack}", file=sys.stderr)
        return 2
    canary = b""
    if (pack / "canary.txt").is_file():
        canary = (pack / "canary.txt").read_bytes().strip()
    if len(canary) < 8:
        print("::warning::leak check: the pack has no canary, checking copied lines only")
        canary = b""
    lines, digests = pack_material(pack)

    removed = 0
    for root, dirs, files in os.walk(work, followlinks=False):
        rootp = Path(root)
        for name in list(dirs) + files:
            p = rootp / name
            rel = p.relative_to(work)
            if p.is_symlink():
                target = Path(os.path.realpath(p))
                if target != work and work not in target.parents:
                    p.unlink()
                    removed += 1
                    print(f"leak check: removed {rel} (link outside the workspace)")
                    if name in dirs:
                        dirs.remove(name)
                continue
            if name in dirs or not p.is_file():
                continue
            try:
                why = check_file(p, canary, lines, digests)
            except OSError as e:
                print(f"::warning::leak check: cannot read {rel} ({type(e).__name__})")
                continue
            if why:
                p.unlink()
                removed += 1
                print(f"leak check: removed {rel} ({why})")
    print(f"leak check: {removed} file(s) removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
