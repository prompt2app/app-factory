#!/usr/bin/env python3
"""Keeps a private rules pack (scripts/fetch-pack.py) from being changed between its download and its last use.

Usage:
  pack-guard.py digest <pack-dir>                  prints the pack's digest (record it right after the download,
                                                   before the AI runs, e.g. as a step output)
  pack-guard.py copy <pack-dir> <dest> <digest>    copies the pack's files into a new private directory <dest> and
                                                   checks the copy against <digest>; exit 1 when it differs (the AI,
                                                   which runs as the same user, changed or removed a pack file)

The digest covers every regular file at the top of the pack (name and content; settings.json and canary.txt too),
so editing canary.txt or a rules file cannot blind scripts/leak-check.py or turn verify.py into a printer.
Sub-directories (__pycache__) are ignored. Only file names and the digest are printed, never content.
"""
import hashlib
import os
import shutil
import sys
from pathlib import Path


def files_of(pack):
    return sorted(f for f in pack.iterdir() if f.is_file() and not f.is_symlink())


def digest(pack):
    h = hashlib.sha256()
    for f in files_of(pack):
        h.update(f.name.encode() + b"\0" + hashlib.sha256(f.read_bytes()).hexdigest().encode() + b"\n")
    return h.hexdigest()


def main():
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "digest":
        pack = Path(args[1])
        if not pack.is_dir():
            print("pack guard: no pack", file=sys.stderr)
            return 2
        print(digest(pack))
        return 0
    if len(args) == 4 and args[0] == "copy":
        pack, dest, want = Path(args[1]), Path(args[2]), args[3].strip()
        if not pack.is_dir() or len(want) != 64:
            print("::error::pack guard: no pack or no recorded digest")
            return 1
        os.makedirs(dest, mode=0o700, exist_ok=False)
        for f in files_of(pack):
            shutil.copyfile(f, dest / f.name)
            os.chmod(dest / f.name, 0o600)
        if digest(dest) != want:
            shutil.rmtree(dest, ignore_errors=True)
            print("::error::pack guard: the rules pack was changed during the run; nothing is published")
            return 1
        return 0
    print("usage: pack-guard.py digest <pack> | copy <pack> <dest> <digest>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
